from datetime import UTC, date, datetime
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.urls import reverse

from diary.models import HealthEntry, Medication, MedicationIntake

from .base import FormDataTestCase


class DashboardCalendarTests(FormDataTestCase):
    def test_calendar_marks_own_entries_and_taken_intakes_in_displayed_month(self):
        other = get_user_model().objects.create_user(username='other_calendar_owner')
        other_medication = Medication.objects.create(
            owner=other, name='Другой препарат', dosage='1 таблетка', as_needed=True
        )
        extra_medication = Medication.objects.create(
            owner=self.user, name='По необходимости', dosage='1 таблетка', as_needed=True
        )
        self.med_data.update(start_date='2024-01-31', end_date='2024-02-29')
        medication = self.med()
        for owner, day in [(self.user, 1), (self.user, 3), (other, 5)]:
            HealthEntry.objects.create(
                owner=owner,
                date=date(2024, 2, day),
                mood='Хорошее',
                condition='Нормальное',
                pain_intensity=0,
            )
        MedicationIntake.objects.bulk_create(
            [
                MedicationIntake(medication=medication, date=date(2024, 2, 2), taken=True),
                MedicationIntake(medication=medication, date=date(2024, 2, 3), taken=True),
                MedicationIntake(medication=medication, date=date(2024, 2, 6)),
                MedicationIntake(
                    medication=extra_medication, date=date(2024, 2, 29), taken=True, is_extra=True
                ),
                MedicationIntake(medication=medication, date=date(2024, 1, 31), taken=True),
                MedicationIntake(medication=other_medication, date=date(2024, 2, 4), taken=True),
            ]
        )

        response = self.client.get(reverse('dashboard'), {'month': '2024-02'})

        self.assertEqual(
            response.context['calendar']['active_dates'],
            {date(2024, 2, day) for day in [1, 2, 3, 29]},
        )
        self.assertContains(response, 'class="calendar-indicator">', count=4)
        self.assertContains(response, 'class="calendar-indicator" hidden>', count=25)
        self.assertContains(response, 'href="?month=2024-01"')
        self.assertContains(response, 'href="?month=2024-03"')

    @patch('diary.views.timezone.now', return_value=datetime(2024, 2, 29, 20, tzinfo=UTC))
    def test_invalid_month_falls_back_to_current_month_in_app_timezone(self, _now):
        response = self.client.get(reverse('dashboard'), {'month': '2024-13'})

        self.assertEqual(response.context['calendar']['month'], date(2024, 3, 1))
        self.assertContains(response, 'datetime="2024-03-01" aria-current="date"')
        self.assertContains(response, 'href="?month=2024-02"')

    @patch('diary.views.timezone.now', return_value=datetime(2026, 10, 1, 12, tzinfo=UTC))
    def test_calendar_updates_after_regular_form_submissions(self, _now):
        day = date(2026, 10, 1)
        intake = MedicationIntake.objects.create(medication=self.med(), date=day)
        toggle = reverse('toggle_intake', args=[intake.pk])
        dashboard = reverse('dashboard')

        self.assertEqual(self.client.get(dashboard).context['calendar']['active_dates'], set())
        marked = self.client.post(toggle, follow=True)
        self.assertEqual(marked.context['calendar']['active_dates'], {day})
        entry = self.entry()
        unmarked = self.client.post(toggle, follow=True)
        self.assertEqual(unmarked.context['calendar']['active_dates'], {day})
        deleted = self.client.post(reverse('diary_delete', args=[entry.pk]), follow=True)
        self.assertEqual(deleted.context['calendar']['active_dates'], set())
