from datetime import timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from diary.models import Medication

from .base import OwnedTestCase


class RepeatCourseTests(OwnedTestCase):
    def test_repeat_prefills_a_new_course_and_keeps_the_original(self):
        today = timezone.localdate()
        old_day = today - timedelta(days=7)
        original = Medication.objects.create(
            owner=self.user,
            name='Препарат',
            dosage='1 таблетка',
            purpose='Назначение',
            start_date=old_day,
            end_date=old_day,
            daily_doses=1,
            scheduled_times=['08:00'],
        )
        original.intakes.create(date=old_day, taken=True)
        url = reverse('medication_repeat', args=[original.pk])
        self.assertContains(self.client.get(reverse('medication_detail', args=[original.pk])), url)
        form = self.client.get(url).context['form']
        self.assertEqual(form['dose_time_1'].value(), '08:00')
        self.assertIsNone(form['end_date'].value())
        self.assertRedirects(
            self.client.post(
                url,
                {
                    'name': original.name,
                    'dosage': original.dosage,
                    'daily_doses': 1,
                    'start_date': today,
                    'end_date': today,
                    'dose_time_1': '08:00',
                },
            ),
            reverse('medication_list'),
        )
        copy = self.user.medications.exclude(pk=original.pk).get()
        self.assertFalse(copy.intakes.get().taken)
        self.assertTrue(original.intakes.get().taken)
        self.client.force_login(get_user_model().objects.create_user(username='other_course_owner'))
        self.assertEqual(self.client.get(url).status_code, 404)
