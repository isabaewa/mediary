from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from diary.models import BodyMeasurement, HealthEntry, Medication, MedicationIntake

from .base import OwnedTestCase


class ActivityTests(OwnedTestCase):
    def test_activity_merges_days_and_ignores_schedule_and_foreign_data(self):
        today = timezone.localdate()
        yesterday = today - timedelta(days=1)
        other = get_user_model().objects.create_user(username='other')
        medication = Medication.objects.create(
            owner=self.user, name='Тест', dosage='1', as_needed=True
        )
        HealthEntry.objects.create(owner=self.user, date=today, pain_intensity=0)
        BodyMeasurement.objects.create(owner=self.user, date=today, weight_kg='75')
        MedicationIntake.objects.create(
            medication=medication, date=yesterday, is_extra=True, taken=True
        )
        MedicationIntake.objects.create(medication=medication, date=today - timedelta(days=2))
        HealthEntry.objects.create(owner=other, date=yesterday, pain_intensity=0)
        response = self.client.get(reverse('activity'))
        self.assertEqual(response.context['active_days'], 2)
        self.assertEqual(response.context['activity_records'], 3)
        self.assertEqual(list(response.context['page_obj']), [(today, 2), (yesterday, 1)])

    def test_streak_uses_action_timestamp_and_ignores_extra_intakes_and_logins(self):
        now = timezone.now()
        today = timezone.localdate(now)
        yesterday = today - timedelta(days=1)
        old_day = today - timedelta(days=2)
        url = reverse('activity')
        self.assertEqual(self.client.get(url).context['streak']['current'], 0)
        extra = Medication.objects.create(owner=self.user, name='Тест', dosage='1', as_needed=True)
        MedicationIntake.objects.create(
            medication=extra,
            date=yesterday,
            taken=True,
            is_extra=True,
            taken_at=now - timedelta(days=1),
            marked_at=now - timedelta(days=1),
        )
        for offset in (2, 3):
            BodyMeasurement.objects.create(
                owner=self.user,
                date=today - timedelta(days=offset),
                weight_kg='75',
                recorded_at=now - timedelta(days=offset),
            )
        HealthEntry.objects.create(owner=self.user, date=yesterday, pain_intensity=0)
        self.assertEqual(self.client.get(url).context['streak']['current'], 0)
        result = self.client.post(
            reverse('diary_create'),
            {
                'date': old_day,
                'mood': 'Хорошее',
                'condition': 'Нормальное',
                'symptoms': 'Контроль',
                'has_pain': 'no',
            },
        )
        self.assertRedirects(result, reverse('dashboard'))
        self.assertRedirects(
            self.client.post(
                reverse('measurements'),
                {
                    'date': today,
                    'height_cm': '171',
                },
            ),
            reverse('measurements'),
        )
        self.assertEqual(
            self.client.get(url).context['streak'],
            {
                'current': 1,
                'longest': 2,
                'last_day': today,
            },
        )

    def test_marking_and_undoing_a_scheduled_intake_changes_streak(self):
        today = timezone.localdate()
        medication = Medication.objects.create(
            owner=self.user, name='Тест', dosage='1', start_date=today, end_date=today
        )
        intake = MedicationIntake.objects.create(medication=medication, date=today)
        toggle = reverse('toggle_intake', args=[intake.pk])
        self.client.post(toggle, {'taken': 'true'})
        self.assertEqual(self.client.get(reverse('activity')).context['streak']['current'], 1)
        self.client.post(toggle, {'taken': 'false'})
        self.assertEqual(self.client.get(reverse('activity')).context['streak']['current'], 0)

    def test_activity_calendar_uses_the_requested_month_and_counts_only_own_records(self):
        current_month = timezone.localdate().replace(day=1)
        day = current_month - timedelta(days=1)
        measurement = BodyMeasurement.objects.create(owner=self.user, date=day, weight_kg='70')
        other = get_user_model().objects.create_user(username='other_calendar')
        BodyMeasurement.objects.create(owner=other, date=day, weight_kg='90')
        response = self.client.get(reverse('activity'), {'month': day.strftime('%Y-%m')})
        marked = {
            cell[0]: cell[1]
            for week in response.context['activity_weeks']
            for cell in week
            if cell and cell[1]
        }
        self.assertEqual(marked, {measurement.date: 1})
        self.assertEqual(response.context['next_month'], current_month)

    def test_schedule_stats_exclude_extra_future_and_undue_intakes(self):
        today = date(2026, 10, 15)
        yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
        other = get_user_model().objects.create_user(username='other_schedule')
        course = Medication.objects.create(
            owner=self.user, name='Курс', dosage='1', start_date=yesterday, end_date=tomorrow
        )
        foreign = Medication.objects.create(
            owner=other, name='Чужой курс', dosage='1', start_date=yesterday, end_date=tomorrow
        )
        course.intakes.create(date=yesterday, slot=1, taken=True)
        course.intakes.create(date=yesterday, slot=2)
        course.intakes.create(date=today, slot=1, scheduled_time=time(9))
        course.intakes.create(date=today, slot=2, scheduled_time=time(20))
        course.intakes.create(date=today, slot=3, taken=True, is_extra=True)
        course.intakes.create(date=tomorrow)
        foreign.intakes.create(date=yesterday)
        noon = timezone.make_aware(datetime.combine(today, time(12)))
        with patch('django.utils.timezone.now', return_value=noon):
            response = self.client.get(reverse('activity'))
        self.assertEqual(
            response.context['scheduled_stats'],
            {
                'completed': 1,
                'missed': 2,
                'pending': 1,
                'total': 3,
                'percent': 33,
            },
        )
