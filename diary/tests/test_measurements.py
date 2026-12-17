from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse

from diary.models import BodyMeasurement

from .base import OwnedTestCase


class MeasurementTests(OwnedTestCase):
    def test_history_and_latest_values_are_independent_and_private(self):
        other = get_user_model().objects.create_user(username='other')
        BodyMeasurement.objects.create(owner=other, date='2026-10-07', weight_kg='100')
        url = reverse('measurements')
        for values in (
            {'date': '2026-10-01', 'weight_kg': '68.25'},
            {'date': '2026-10-03', 'height_cm': '171'},
            {'date': '2026-10-02', 'weight_kg': '69'},
        ):
            self.assertRedirects(self.client.post(url, values), url)
        self.assertEqual(len(self.client.get(url).context['page_obj']), 3)
        summary = self.client.get(reverse('profile')).context
        self.assertEqual(summary['latest_weight'].weight_kg, Decimal('69'))
        self.assertEqual(summary['latest_height'].height_cm, Decimal('171'))
        self.assertEqual(self.user.body_measurements.count(), 3)

    def test_requires_a_positive_value_and_rejects_future_dates(self):
        url = reverse('measurements')
        for data in (
            {'date': '2026-10-01'},
            {'date': '2026-10-01', 'weight_kg': '0'},
            {'date': '9999-01-01', 'height_cm': '171'},
        ):
            self.assertTrue(self.client.post(url, data).context['form'].errors)
        self.assertFalse(self.user.body_measurements.exists())
