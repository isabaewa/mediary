"""RU по умолчанию, явный выбор EN и сохранность данных при переводе."""

from urllib.parse import unquote

from django.conf import settings
from django.test import Client
from django.urls import reverse
from django.utils import translation

from .base import FormDataTestCase


class LanguageTests(FormDataTestCase):
    def tearDown(self):
        translation.activate(settings.LANGUAGE_CODE)
        super().tearDown()

    def english(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = 'en'

    def test_russian_is_default_even_for_english_browser(self):
        response = self.client.get(reverse('dashboard'), HTTP_ACCEPT_LANGUAGE='en-US,en;q=0.9')
        self.assertEqual(response['Content-Language'], 'ru')
        self.assertContains(response, '<html lang="ru">')
        self.assertContains(response, 'Главная')
        self.assertContains(response, 'class="language-switch"')
        self.assertIn('Cookie', response['Vary'])
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = 'unsupported'
        self.assertEqual(self.client.get(reverse('dashboard'))['Content-Language'], 'ru')

    def test_language_choice_works_before_login_and_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        response = client.get(reverse('login'))
        self.assertContains(response, 'value="en"')
        self.assertEqual(client.post(reverse('set_language'), {'language': 'en'}).status_code, 403)
        response = client.post(
            reverse('set_language'),
            {
                'language': 'en',
                'next': reverse('login'),
                'csrfmiddlewaretoken': client.cookies['csrftoken'].value,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, 'en')
        self.assertTrue(response.cookies[settings.LANGUAGE_COOKIE_NAME]['httponly'])
        self.assertContains(client.get(reverse('login')), 'Sign in to Mediary')

    def test_switch_keeps_local_url_but_rejects_external_redirect(self):
        target = reverse('history') + '?kind=entries&q=test'
        response = self.client.post(reverse('set_language'), {'language': 'en', 'next': target})
        self.assertEqual(response.url, target)
        self.assertEqual(self.client.get(target)['Content-Language'], 'en')
        response = self.client.post(
            reverse('set_language'),
            {
                'language': 'ru',
                'next': 'https://example.invalid/',
            },
        )
        self.assertEqual(response.url, '/')
        self.assertEqual(self.client.get(reverse('dashboard'))['Content-Language'], 'ru')

    def test_english_forms_keep_stored_choice_values_and_translate_errors(self):
        self.english()
        response = self.client.get(reverse('diary_create'))
        self.assertContains(response, 'New health entry')
        self.assertContains(response, 'value="Хорошее"')
        self.assertContains(response, '>Good</option>')
        self.assertContains(response, 'No symptoms')
        response = self.client.post(
            reverse('diary_create'),
            {
                **self.entry_data,
                'has_pain': 'yes',
                'pain_intensity': '',
            },
        )
        self.assertContains(response, 'If you are in pain, choose a level from 1 to 10.')
        response = self.client.post(reverse('diary_create'), self.entry_data)
        self.assertEqual(response.status_code, 302)
        entry = self.user.health_entries.get()
        self.assertEqual(entry.mood, 'Хорошее')
        self.assertEqual(entry.symptoms, self.entry_data['symptoms'])

    def test_all_main_pages_translate_and_user_content_stays_unchanged(self):
        medication = self.med()
        entry = self.entry()
        self.english()
        for name, args, expected in [
            ('dashboard', [], 'Home'),
            ('profile', [], 'My account'),
            ('password_change', [], 'Change password'),
            ('medication_list', [], 'My medications'),
            ('medication_create', [], 'Add medication'),
            ('medication_detail', [medication.pk], 'Dose history'),
            ('medication_update', [medication.pk], 'Edit medication'),
            ('medication_delete', [medication.pk], 'Delete this medication?'),
            ('diary_list', [], 'Health diary'),
            ('diary_detail', [entry.pk], 'Mood'),
            ('diary_update', [entry.pk], 'Edit entry'),
            ('diary_delete', [entry.pk], 'Delete this diary entry?'),
            ('history', [], 'Entry and dose history'),
            ('quick_intake', [], 'Record dose'),
        ]:
            with self.subTest(name=name):
                response = self.client.get(reverse(name, args=args))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, expected)
                self.assertContains(response, '<html lang="en">')
        self.assertContains(self.client.get(reverse('medication_list')), medication.name)
        medication.refresh_from_db()
        entry.refresh_from_db()
        self.assertEqual(medication.name, 'Тестовый препарат')
        self.assertEqual(entry.mood, 'Хорошее')

    def test_english_course_controls_fetch_and_javascript_catalog(self):
        from django.utils import timezone

        medication = self.med()
        medication.start_date = timezone.localdate()
        medication.end_date = timezone.localdate()
        medication.save()
        self.english()
        response = self.client.get(reverse('medication_list'))
        self.assertContains(response, 'End course')
        response = self.client.get(
            reverse('history'), {'kind': 'entries'}, headers={'X-History-Fragment': '1'}
        )
        self.assertContains(response, 'Download PDF')
        self.assertNotContains(response, 'Скачать PDF')
        response = self.client.get(reverse('javascript-catalog'))
        self.assertContains(response, 'Loading records')
        self.assertIn('no-store', response['Cache-Control'])

    def test_management_and_pdf_translate(self):
        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save(update_fields=['is_staff', 'is_superuser'])
        self.entry()
        self.english()
        self.assertContains(self.client.get(reverse('management:index')), 'Site management')
        self.assertContains(
            self.client.get(reverse('management:list', args=['entries'])),
            'Okay',
        )
        self.assertContains(
            self.client.get(reverse('management:add', args=['users'])),
            'Role',
        )
        response = self.client.get(reverse('history_pdf'), {'kind': 'entries'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'%PDF-'))
        self.assertIn('health diary.pdf', unquote(response['Content-Disposition']))
