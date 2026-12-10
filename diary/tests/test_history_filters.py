"""Период, страницы, безопасность истории и сохранение настроек списка."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from diary.models import HealthEntry, Medication, MedicationIntake

from .base import OwnedTestCase


class HistoryFilterTests(OwnedTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.med = Medication.objects.create(
            owner=self.user, name='Курс Альфа', dosage='1', as_needed=True
        )
        for offset in range(25):
            day = self.today - timedelta(days=offset)
            MedicationIntake.objects.create(
                medication=self.med, date=day, reason='Архивная отметка'
            )
            HealthEntry.objects.create(
                owner=self.user,
                date=day,
                mood='Хорошее',
                condition='Нормальное',
                symptoms='Контроль',
                pain_intensity=0,
            )

    def get(self, **params):
        return self.client.get(reverse('history'), params)

    def test_inclusive_period_search_and_owner_isolation(self):
        other = get_user_model().objects.create_user(username='other_history_owner')
        foreign = Medication.objects.create(
            owner=other, name='Курс Альфа', dosage='1', as_needed=True
        )
        MedicationIntake.objects.create(medication=foreign, date=self.today)
        MedicationIntake.objects.create(medication=self.med, date=self.today + timedelta(days=1))
        self.assertEqual(self.get().context['page_obj'].paginator.count, 25)
        response = self.get(
            q='АЛЬФА',
            date_from=self.today - timedelta(days=10),
            date_to=self.today - timedelta(days=5),
        )
        self.assertEqual(response.context['page_obj'].paginator.count, 6)
        self.assertTrue(
            all(r.medication.owner_id == self.user.pk for r in response.context['all_intakes'])
        )
        entries = self.get(kind='entries', q='контроль', date_from=self.today, date_to=self.today)
        self.assertEqual(entries.context['page_obj'].paginator.count, 1)
        self.assertContains(entries, self.today.strftime('%d.%m.%Y'))
        self.assertEqual(self.get(q="' OR 1=1 --").context['page_obj'].paginator.count, 0)

    def test_stable_pages_keep_filters_for_both_sections(self):
        for kind, query in [('intakes', 'альфа'), ('entries', 'контроль')]:
            with self.subTest(kind=kind):
                params = {'kind': kind, 'q': query, 'date_to': self.today.isoformat()}
                first = self.get(**params)
                second = self.get(**params, page=2)
                a = list(first.context['page_obj'])
                b = list(second.context['page_obj'])
                self.assertEqual((len(a), len(b)), (20, 5))
                self.assertFalse({r.pk for r in a} & {r.pk for r in b})
                self.assertContains(first, f'kind={kind}')
                self.assertContains(first, f'date_to={self.today.isoformat()}')
        self.assertEqual(self.get(page='wrong').status_code, 200)

    def test_invalid_filters_do_not_expand_results(self):
        for params in [
            {'date_from': 'invalid'},
            {'kind': 'other'},
            {'q': 'x' * 201},
            {'date_from': self.today, 'date_to': self.today - timedelta(days=1)},
        ]:
            response = self.get(**params)
            self.assertTrue(response.context['filter_form'].errors)
            self.assertEqual(response.context['page_obj'].paginator.count, 0)
            self.assertContains(response, 'role="alert"')

    def test_fragment_escapes_text_and_private_responses_are_not_cached(self):
        payload = '<img src=x onerror=alert(1)>'
        HealthEntry.objects.filter(owner=self.user, date=self.today).update(note=payload)
        response = self.client.get(
            reverse('history'), {'kind': 'entries', 'q': 'img'}, headers={'X-History-Fragment': '1'}
        )
        self.assertTemplateUsed(response, 'history/list_fragment.html')
        self.assertNotContains(response, '<!DOCTYPE html>')
        self.assertContains(response, escape(payload))
        self.assertNotContains(response, payload)
        for result in [response, self.get()]:
            self.assertIn('no-store', result.headers['Cache-Control'])
            self.assertIn('X-History-Fragment', result.headers['Vary'])

    def test_history_requires_login_and_only_read_methods(self):
        self.assertEqual(Client().get(reverse('history')).status_code, 302)
        self.assertEqual(self.client.post(reverse('history')).status_code, 405)


class SavedMedicationFiltersTests(OwnedTestCase):
    def test_valid_filter_and_sort_are_restored_without_saving_search_or_page(self):
        url = reverse('medication_list')
        self.client.get(url, {'scope': 'active', 'sort': 'name_desc', 'q': 'личное', 'page': 2})
        self.client.get(reverse('diary_list'))
        response = self.client.get(url)
        self.assertEqual(response.context['filter_form']['scope'].value(), 'active')
        self.assertEqual(response.context['filter_form']['sort'].value(), 'name_desc')
        self.assertEqual(response.context['filter_form']['q'].value(), None)
        self.assertEqual(response.context['page_obj'].number, 1)

    def test_invalid_filter_does_not_replace_saved_and_reset_is_persistent(self):
        url = reverse('medication_list')
        self.client.get(url, {'scope': 'finished', 'sort': 'name_asc'})
        self.client.get(url, {'scope': 'invalid', 'sort': 'name_asc'})
        self.assertEqual(self.client.session['medication_filters']['scope'], 'finished')
        self.client.get(url, {'scope': 'all', 'sort': 'status_first'})
        self.assertEqual(
            self.client.session['medication_filters'], {'scope': 'all', 'sort': 'status_first'}
        )

    def test_preferences_belong_to_session_and_legacy_switch_still_works(self):
        url = reverse('medication_list')
        self.client.get(url, {'scope': 'active', 'sort': 'name_desc'})
        self.client.post(reverse('medication_section'), {'section': 'occasional'})
        self.assertEqual(self.client.get(url).context['filter_form']['scope'].value(), 'occasional')
        self.client.post(reverse('logout'))
        self.assertNotIn('medication_filters', self.client.session)


class RoleAccessTests(OwnedTestCase):
    def test_normal_user_has_no_admin_access_and_superuser_does(self):
        self.assertEqual(self.client.get(reverse('management:index')).status_code, 403)
        admin = get_user_model().objects.create_superuser(
            username='admin_role_test', email='admin@example.test', password='Role-test-439!'
        )
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse('management:index')).status_code, 200)
