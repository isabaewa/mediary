from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from diary.models import HealthEntry, Medication, MedicationIntake

from .base import OwnedTestCase


class DashboardCalendarTests(OwnedTestCase):
    def test_only_own_entries_and_taken_intakes_mark_days(self):
        other = get_user_model().objects.create_user(username='other')
        medication = Medication.objects.create(
            owner=self.user, name='Мой', dosage='1', as_needed=True
        )
        other_medication = Medication.objects.create(
            owner=other, name='Чужой', dosage='1', as_needed=True
        )
        HealthEntry.objects.create(owner=self.user, date=date(2026, 10, 1), pain_intensity=0)
        HealthEntry.objects.create(owner=other, date=date(2026, 10, 2), pain_intensity=0)
        MedicationIntake.objects.create(medication=medication, date=date(2026, 10, 3))
        MedicationIntake.objects.create(medication=medication, date=date(2026, 10, 4), taken=True)
        MedicationIntake.objects.create(
            medication=other_medication, date=date(2026, 10, 5), taken=True
        )

        response = self.client.get(reverse('dashboard'), {'month': '2026-10'})
        marked = {
            cell[0].day
            for week in response.context['calendar']['weeks']
            for cell in week
            if cell and cell[1]
        }
        self.assertEqual(marked, {1, 4})

    def test_selected_day_shows_only_its_entry_and_prefills_new_entry_date(self):
        HealthEntry.objects.create(
            owner=self.user, date=date(2026, 10, 1), pain_intensity=0, symptoms='Тестовая запись'
        )
        dashboard = reverse('dashboard')
        response = self.client.get(dashboard, {'date': '2026-10-01'})
        self.assertContains(response, 'Тестовая запись')
        response = self.client.get(dashboard, {'date': '2026-10-02'})
        self.assertNotContains(response, 'Тестовая запись')
        url = reverse('diary_create', query={'date': '2026-10-02'})
        self.assertContains(response, url)
        self.assertEqual(self.client.get(url).context['form'].initial['date'], date(2026, 10, 2))

    def test_week_crosses_month_boundary_and_can_be_expanded(self):
        response = self.client.get(reverse('dashboard'), {'date': '2026-10-01'})
        calendar = response.context['calendar']
        self.assertEqual(len(calendar['weeks']), 1)
        self.assertEqual(calendar['first_day'], date(2026, 9, 28))
        self.assertEqual(calendar['last_day'], date(2026, 10, 4))
        response = self.client.get(reverse('dashboard'), {'date': '2026-10-01', 'view': 'month'})
        self.assertGreater(len(response.context['calendar']['weeks']), 1)
        self.assertEqual(response.context['selected_date'], date(2026, 10, 1))
        self.assertContains(response, '?date=2026-10-01&amp;view=week')
        self.assertTrue(self.client.get(reverse('dashboard')).context['calendar']['expanded'])

        self.client.get(reverse('dashboard'), {'view': 'week'})
        self.assertFalse(self.client.get(reverse('dashboard')).context['calendar']['expanded'])

    def test_calendar_uses_the_selected_schedule_and_refuses_future_marks(self):
        today = timezone.localdate()
        yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
        course = Medication.objects.create(
            owner=self.user,
            name='Курс календаря',
            dosage='1',
            start_date=yesterday,
            end_date=tomorrow,
        )
        past = course.intakes.create(date=yesterday)
        future = course.intakes.create(date=tomorrow)
        past_url = reverse('toggle_intake', args=[past.pk])
        future_url = reverse('toggle_intake', args=[future.pk])
        response = self.client.get(reverse('dashboard'), {'date': tomorrow.isoformat()})
        self.assertContains(response, course.name)
        self.assertContains(response, 'Запланировано')
        self.assertNotContains(response, future_url)
        self.assertEqual(self.client.post(future_url, {'taken': 'true'}).status_code, 409)
        future.refresh_from_db()
        self.assertFalse(future.taken)

        response = self.client.get(reverse('dashboard'), {'date': yesterday.isoformat()})
        self.assertContains(response, past_url)
        self.assertNotContains(response, future_url)
        self.assertRedirects(
            self.client.post(
                past_url, {'calendar_date': yesterday.isoformat(), 'calendar_view': 'month'}
            ),
            reverse('dashboard', query={'date': yesterday.isoformat(), 'view': 'month'}),
        )
        past.refresh_from_db()
        self.assertEqual(past.date, yesterday)
        self.assertEqual(timezone.localdate(past.marked_at), today)
