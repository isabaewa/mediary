import json
from unittest.mock import patch
from urllib.parse import urlsplit

from django.core import mail
from django.test import override_settings
from django.urls import reverse

from diary.models import EmailVerification

from .base import OwnedTestCase


@override_settings(
    MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}}
)
class PasswordResetTests(OwnedTestCase):
    def setUp(self):
        super().setUp()
        self.user.email = 'reset@example.test'
        self.user.save(update_fields=['email'])
        EmailVerification.objects.create(owner=self.user, confirmed_email=self.user.email)
        self.client.logout()

    def test_reset_link_sets_password_once(self):
        url = reverse('password_reset')
        self.assertContains(self.client.get(reverse('login')), url)
        self.assertRedirects(
            self.client.post(url, {'email': self.user.email}), reverse('password_reset_done')
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        link = next(line for line in mail.outbox[0].body.splitlines() if line.startswith('http'))
        path = urlsplit(link).path
        redirect = self.client.get(path)
        self.assertTrue(redirect.url.endswith('/set-password/'))
        password = 'Replacement!Pass-694'
        self.assertRedirects(
            self.client.post(
                redirect.url,
                {'new_password1': password, 'new_password2': password},
            ),
            reverse('password_reset_complete'),
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(password))
        self.assertFalse(self.client.get(path).context['validlink'])

    def test_unknown_address_gets_same_confirmation_without_mail(self):
        self.assertRedirects(
            self.client.post(reverse('password_reset'), {'email': 'unknown@example.test'}),
            reverse('password_reset_done'),
        )
        self.assertEqual(len(mail.outbox), 0)

    @override_settings(ACCOUNT_EMAIL_ENABLED=False)
    def test_unconfigured_email_service_is_unavailable(self):
        response = self.client.post(reverse('password_reset'), {'email': self.user.email})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(len(mail.outbox), 0)

    @override_settings(
        DEFAULT_FROM_EMAIL='Mediary <sender@example.test>',
        MAILERS={
            'default': {
                'BACKEND': 'diary.mail_backends.ResendEmailBackend',
                'OPTIONS': {'api_key': 'test-api-key'},
            },
        },
    )
    def test_reset_hands_message_to_https_mailer(self):
        with patch('diary.mail_backends.HTTPSConnection') as transport:
            connection = transport.return_value
            connection.getresponse.return_value.status = 200
            self.assertRedirects(
                self.client.post(
                    reverse('password_reset'), {'email': self.user.email}, secure=True
                ),
                reverse('password_reset_done'),
            )
        transport.assert_called_once_with('api.resend.com', timeout=10)
        method, path, payload, headers = connection.request.call_args.args
        self.assertEqual((method, path), ('POST', '/emails'))
        self.assertEqual(headers['Authorization'], 'Bearer test-api-key')
        message = json.loads(payload)
        self.assertEqual(message['from'], 'Mediary <sender@example.test>')
        self.assertEqual(message['to'], [self.user.email])
        self.assertIn('https://testserver/accounts/password/reset/confirm/', message['text'])
