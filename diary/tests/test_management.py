"""Права, CSRF и CRUD собственного раздела управления на отдельной тестовой БД."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from diary.models import Medication, MedicationIntake

from .base import FormDataTestCase


class ManagementTests(FormDataTestCase):
    def setUp(self):
        super().setUp()
        self.admin = get_user_model().objects.create_superuser(
            username='site_admin',
            password='Strong-Admin-Pass-928!',
        )
        self.medication = self.med()
        self.entry_record = self.entry()
        self.entry_record.refresh_from_db()
        self.client.force_login(self.admin)

    def url(self, name, section=None, pk=None):
        args = [section] if section else []
        if pk:
            args.append(pk)
        return reverse(f'management:{name}', args=args)

    def test_regular_user_and_anonymous_cannot_manage_any_section(self):
        urls = [self.url('index')]
        for section, pk in [
            ('users', self.user.pk),
            ('medications', self.medication.pk),
            ('entries', self.entry_record.pk),
        ]:
            urls += [
                self.url('list', section),
                self.url('add', section),
                self.url('edit', section, pk),
                self.url('delete', section, pk),
            ]
        urls += [self.url('list', 'intakes'), self.url('add', 'intakes')]
        self.client.force_login(self.user)
        for url in urls:
            for method in ('get', 'post'):
                self.assertEqual(getattr(self.client, method)(url).status_code, 403)
        self.client.logout()
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 302)
        self.assertTrue(Medication.objects.filter(pk=self.medication.pk).exists())

    def test_dashboard_and_navigation_do_not_link_to_django_admin(self):
        response = self.client.get(self.url('index'))
        for label in ('Обзор', 'Пользователи', 'Препараты', 'Приёмы', 'Дневник'):
            self.assertContains(response, label)
        self.assertNotContains(response, 'href="/admin/')
        self.assertEqual(self.client.get('/admin/').status_code, 404)
        for section in ('users', 'medications', 'intakes', 'entries'):
            self.assertEqual(self.client.get(self.url('list', section)).status_code, 200)
            self.assertEqual(self.client.get(self.url('add', section)).status_code, 200)

    def test_staff_permissions_are_checked_for_each_action(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.user.user_permissions.add(Permission.objects.get(codename='view_medication'))
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url('list', 'medications')).status_code, 200)
        for url in [
            self.url('list', 'users'),
            self.url('list', 'entries'),
            self.url('add', 'medications'),
            self.url('edit', 'medications', self.medication.pk),
            self.url('delete', 'medications', self.medication.pk),
        ]:
            self.assertEqual(self.client.get(url).status_code, 403)
            expected = 405 if url.endswith('/users/') or url.endswith('/entries/') else 403
            self.assertEqual(self.client.post(url).status_code, expected)

    def test_user_creation_hashes_password_and_role_is_explicit(self):
        response = self.client.post(
            self.url('add', 'users'),
            {
                'username': 'created_user',
                'role': 'user',
                'is_active': 'on',
                'password1': 'Strong-New-Pass-729!',
                'password2': 'Strong-New-Pass-729!',
                'is_superuser': 'on',
                'is_staff': 'on',
            },
        )
        self.assertEqual(response.status_code, 302)
        user = get_user_model().objects.get(username='created_user')
        self.assertTrue(user.check_password('Strong-New-Pass-729!'))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        response = self.client.post(
            self.url('edit', 'users', user.pk),
            {
                'username': user.username,
                'role': 'admin',
                'is_active': 'on',
            },
        )
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.check_password('Strong-New-Pass-729!'))

    def test_weak_password_and_self_lockout_are_rejected(self):
        response = self.client.post(
            self.url('add', 'users'),
            {
                'username': 'weak_user',
                'role': 'user',
                'is_active': 'on',
                'password1': '123',
                'password2': '123',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('password1', response.context['form'].errors)
        response = self.client.post(
            self.url('edit', 'users', self.admin.pk),
            {
                'username': self.admin.username,
                'role': 'user',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('role', response.context['form'].errors)
        self.assertIn('is_active', response.context['form'].errors)
        self.client.post(self.url('delete', 'users', self.admin.pk))
        self.assertTrue(get_user_model().objects.filter(pk=self.admin.pk, is_active=True).exists())

    def test_medication_create_edit_sync_and_preserve_owner(self):
        data = {**self.med_data, 'owner': self.user.pk, 'name': 'Новый курс'}
        response = self.client.post(self.url('add', 'medications'), data)
        self.assertEqual(response.status_code, 302)
        medication = Medication.objects.get(name='Новый курс')
        self.assertEqual(medication.owner, self.user)
        self.assertEqual(medication.intakes.count(), 3)
        data.update({'owner': self.admin.pk, 'daily_doses': 2, 'dose_time_2': '20:00'})
        response = self.client.post(self.url('edit', 'medications', medication.pk), data)
        self.assertEqual(response.status_code, 302)
        medication.refresh_from_db()
        self.assertEqual(medication.owner, self.user)
        self.assertEqual(medication.intakes.count(), 6)

    def test_health_entry_keeps_validation_and_owner(self):
        data = {**self.entry_data, 'owner': self.user.pk}
        response = self.client.post(self.url('add', 'entries'), data)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        data['date'] = (timezone.localdate() + timedelta(days=1)).isoformat()
        response = self.client.post(self.url('add', 'entries'), data)
        self.assertIn('date', response.context['form'].errors)
        data['date'] = self.entry_record.date.isoformat()
        data['owner'] = self.admin.pk
        data['note'] = 'Изменено администратором'
        response = self.client.post(self.url('edit', 'entries', self.entry_record.pk), data)
        self.assertEqual(response.status_code, 302)
        self.entry_record.refresh_from_db()
        self.assertEqual(self.entry_record.owner, self.user)
        self.assertEqual(self.entry_record.note, data['note'])

    def test_delete_requires_csrf_confirmation_does_not_delete_and_cascade_is_explained(self):
        intake = MedicationIntake.objects.create(
            medication=self.medication,
            date=self.medication.start_date,
            taken=True,
        )
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        url = self.url('delete', 'medications', self.medication.pk)
        confirmation = client.get(url)
        self.assertContains(confirmation, 'Приёмы: 1')
        self.assertTrue(Medication.objects.filter(pk=self.medication.pk).exists())
        self.assertEqual(client.post(url).status_code, 403)
        self.assertEqual(
            client.delete(url, HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value).status_code, 405
        )
        response = client.post(url, HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Medication.objects.filter(pk=self.medication.pk).exists())
        self.assertFalse(MedicationIntake.objects.filter(pk=intake.pk).exists())

    def test_intake_validation_and_edit(self):
        data = {
            'medication': self.medication.pk,
            'date': self.medication.start_date,
            'slot': 1,
            'taken': 'on',
        }
        response = self.client.post(self.url('add', 'intakes'), data)
        self.assertEqual(response.status_code, 302)
        intake = MedicationIntake.objects.get(medication=self.medication)
        data['taken_at'] = (timezone.localtime() + timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')
        response = self.client.post(self.url('edit', 'intakes', intake.pk), data)
        self.assertIn('taken_at', response.context['form'].errors)
        data.pop('taken_at')
        data.pop('taken')
        response = self.client.post(self.url('edit', 'intakes', intake.pk), data)
        self.assertEqual(response.status_code, 302)
        intake.refresh_from_db()
        self.assertFalse(intake.taken)

    def test_search_pagination_and_escaped_user_input(self):
        for index in range(23):
            Medication.objects.create(
                owner=self.user,
                name=f'Поиск <script> {index}',
                dosage='1',
                as_needed=True,
            )
        first = self.client.get(self.url('list', 'medications'), {'q': '<script>'})
        second = self.client.get(self.url('list', 'medications'), {'q': '<script>', 'page': 2})
        self.assertEqual(first.context['page_obj'].paginator.count, 23)
        upper = self.client.get(self.url('list', 'medications'), {'q': 'ПОИСК'})
        self.assertEqual(upper.context['page_obj'].paginator.count, 23)
        self.assertEqual(len(second.context['rows']), 3)
        self.assertContains(first, '&lt;script&gt;')
        self.assertNotContains(first, 'Поиск <script>')
        self.assertContains(first, 'q=%3Cscript%3E&amp;page=2')
        self.assertEqual(self.client.get(self.url('list', 'unknown')).status_code, 404)
