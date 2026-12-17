from datetime import timedelta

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
