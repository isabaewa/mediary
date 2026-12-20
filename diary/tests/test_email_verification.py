from datetime import timedelta
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from diary.models import EmailVerification

from .base import OwnedTestCase


@override_settings(
    MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}}
)
class EmailVerificationTests(OwnedTestCase):
    def change_email(self, address):
        return self.client.post(
            reverse('profile'), {'username': self.user.username, 'email': address}
        )

    def link(self, message=None):
        message = message or mail.outbox[-1]
        url = next(line for line in message.body.splitlines() if line.startswith('http'))
        return urlsplit(url).path

    def test_new_email_requires_post_confirmation_and_link_is_single_use(self):
        address = 'new@example.test'
        self.assertRedirects(self.change_email(address), reverse('profile'))
        verification = EmailVerification.objects.get(owner=self.user)
        self.assertEqual(mail.outbox[0].to, [address])
        self.assertEqual(verification.pending_email, address)
        link = self.link()
        self.assertNotIn(link.rstrip('/').rsplit('/', 1)[-1], verification.token_digest)
        guest = Client(enforce_csrf_checks=True)
        self.assertRedirects(guest.get(link), reverse('login', query={'next': link}))
        guest.force_login(get_user_model().objects.create_user(username='other_account'))
        self.assertFalse(guest.get(link).context['validlink'])
        guest.force_login(self.user)
        response = guest.get(link)
        submit = reverse('email_confirm_submit')
        self.assertRedirects(response, submit)
        self.assertEqual(response.headers['Referrer-Policy'], 'no-referrer')
        self.assertContains(guest.get(submit), 'Подтвердить адрес')
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, '')
        self.assertEqual(guest.post(submit).status_code, 403)
        self.assertRedirects(
            guest.post(submit, {'csrfmiddlewaretoken': guest.cookies['csrftoken'].value}),
            reverse('profile'),
        )
        self.user.refresh_from_db()
        verification.refresh_from_db()
        self.assertEqual(self.user.email, address)
        self.assertEqual(verification.confirmed_email, address)
        self.assertEqual(verification.pending_email, '')
        self.assertFalse(guest.get(link).context['validlink'])

    def test_recovery_uses_old_email_until_new_email_is_confirmed(self):
        old, new = 'old@example.test', 'new@example.test'
        self.user.email = old
        self.user.save(update_fields=['email'])
        EmailVerification.objects.create(owner=self.user, confirmed_email=old)
        self.assertRedirects(self.change_email(new), reverse('profile'))
        confirmation = self.link()
        guest = Client()
        reset = reverse('password_reset')
        guest.post(reset, {'email': new})
        self.assertEqual(len(mail.outbox), 1)
        guest.post(reset, {'email': old})
        self.assertEqual(mail.outbox[-1].to, [old])
        old_reset = self.link()
        submit = reverse('email_confirm_submit')
        self.assertRedirects(self.client.get(confirmation), submit)
        self.assertRedirects(self.client.post(submit), reverse('profile'))
        self.assertFalse(guest.get(old_reset).context['validlink'])
        guest.post(reset, {'email': old})
        self.assertEqual(len(mail.outbox), 2)
        guest.post(reset, {'email': new})
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(mail.outbox[-1].to, [new])

    def test_legacy_email_needs_confirmation_and_resend_replaces_expired_link(self):
        address = 'legacy@example.test'
        self.user.email = address
        self.user.save(update_fields=['email'])
        response = self.client.get(reverse('profile'))
        self.assertContains(response, 'Ожидает подтверждения')
        guest = Client()
        guest.post(reverse('password_reset'), {'email': address})
        self.assertEqual(len(mail.outbox), 0)

        send = reverse('email_verification_send')
        self.assertRedirects(self.client.post(send), reverse('profile'))
        first = self.link()
        EmailVerification.objects.filter(owner=self.user).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertFalse(self.client.get(first).context['validlink'])
        self.assertRedirects(self.client.post(send), reverse('profile'))
        second = self.link()
        self.assertNotEqual(first, second)
        self.assertFalse(self.client.get(first).context['validlink'])
        self.assertTrue(self.client.get(second, follow=True).context['validlink'])
        self.assertRedirects(self.client.post(send), reverse('profile'))
        self.assertFalse(self.client.get(second, follow=True).context['validlink'])
        self.assertTrue(self.client.get(self.link(), follow=True).context['validlink'])

    def test_clearing_email_cancels_pending_request_and_recovery(self):
        old = 'old@example.test'
        self.user.email = old
        self.user.save(update_fields=['email'])
        EmailVerification.objects.create(owner=self.user, confirmed_email=old)
        self.change_email('pending@example.test')
        pending_link = self.link()
        self.assertRedirects(self.change_email(''), reverse('profile'))
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, '')
        self.assertEqual(self.user.email_verification.confirmed_email, '')
        self.assertFalse(self.client.get(pending_link).context['validlink'])

    @override_settings(ACCOUNT_EMAIL_ENABLED=False)
    def test_can_save_pending_address_while_delivery_is_unavailable(self):
        response = self.change_email('pending@example.test')
        self.assertRedirects(response, reverse('profile'))
        self.assertContains(
            self.client.get(reverse('profile')), 'Отправка писем для подтверждения пока недоступна.'
        )
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(
            EmailVerification.objects.get(owner=self.user).pending_email, 'pending@example.test'
        )
