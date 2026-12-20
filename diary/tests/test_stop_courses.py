"""Досрочное завершение курсов: история, выборка, доступ и повтор запроса."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from diary.models import Medication
from diary.services import sync_intakes

from .base import FormDataTestCase


class StopCourseTests(FormDataTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.url = reverse('medication_stop')
        self.first = self.course('Первый', self.today - timedelta(days=1))
        self.second = self.course('Второй', self.today)
        self.other = self.course('Оставить активным', self.today)
        self.taken = self.first.intakes.get(date=self.today, slot=1)
        self.taken.taken = True
        self.taken.taken_at = timezone.now()
        self.taken.save()

    def course(self, name, start):
        medication = Medication.objects.create(
            owner=self.user,
            name=name,
            dosage='1',
            daily_doses=2,
            start_date=start,
            end_date=self.today + timedelta(days=1),
        )
        sync_intakes(medication)
        return medication

    def test_bulk_stop_preserves_history_and_updates_all_active_views(self):
        response = self.client.post(
            self.url + '?scope=active&sort=name_desc',
            {'medications': [self.first.pk, self.second.pk]},
        )
        self.assertRedirects(response, reverse('medication_list') + '?scope=active&sort=name_desc')
        for med in [self.first, self.second]:
            med.refresh_from_db()
            self.assertEqual(med.stopped_on, self.today)
            self.assertFalse(med.is_active_course)
            self.assertEqual(med.course_status, 'Курс завершён досрочно')
            self.assertFalse(med.intakes.filter(date__gte=self.today, taken=False).exists())
        self.taken.refresh_from_db()
        self.assertTrue(self.taken.taken)
        self.assertIsNotNone(self.taken.taken_at)
        self.assertTrue(self.first.intakes.filter(date__lt=self.today).exists())
        self.assertTrue(self.other.intakes.exists())

        active = self.client.get(reverse('medication_list'), {'scope': 'active'})
        self.assertEqual([med.pk for med in active.context['medications']], [self.other.pk])
        finished = self.client.get(reverse('medication_list'), {'scope': 'finished'})
        self.assertEqual(
            set(m.pk for m in finished.context['medications']),
            {
                self.first.pk,
                self.second.pk,
            },
        )
        dashboard = self.client.get(reverse('dashboard'))
        self.assertEqual(dashboard.context['total_intakes'], 2)
        self.assertTrue(
            all(i.medication_id == self.other.pk for i in dashboard.context['planned_intakes'])
        )
        profile = self.client.get(reverse('profile'))
        self.assertEqual(profile.context['summary']['active_course_count'], 1)

    def test_repeated_stop_and_edit_do_not_restore_cancelled_plan(self):
        selection = {'medications': [self.first.pk]}
        self.client.post(self.url, selection)
        before = list(self.first.intakes.values_list('pk', 'taken', 'taken_at'))
        self.assertEqual(self.client.post(self.url, selection).status_code, 302)
        data = {
            **self.med_data,
            'start_date': self.today.isoformat(),
            'end_date': (self.today + timedelta(days=2)).isoformat(),
        }
        self.assertEqual(
            self.client.post(
                reverse('medication_update', args=[self.first.pk]),
                data,
            ).status_code,
            302,
        )
        self.first.refresh_from_db()
        self.assertEqual(self.first.stopped_on, self.today)
        self.assertEqual(list(self.first.intakes.values_list('pk', 'taken', 'taken_at')), before)

    def test_foreign_selection_rejects_whole_request(self):
        other_user = get_user_model().objects.create_user(username='foreign_course_owner')
        self.second.owner = other_user
        self.second.save()
        response = self.client.post(self.url, {'medications': [self.first.pk, self.second.pk]})
        self.assertEqual(response.status_code, 400)
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertIsNone(self.first.stopped_on)
        self.assertIsNone(self.second.stopped_on)

    def test_post_csrf_and_invalid_selection(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        for values in [[], ['invalid'], ['99999999']]:
            self.assertEqual(self.client.post(self.url, {'medications': values}).status_code, 400)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.url, {'medications': [self.first.pk]}).status_code, 403)
        client.get(reverse('medication_list'))
        token = client.cookies['csrftoken'].value
        self.assertEqual(
            client.post(
                self.url,
                {'medications': [self.first.pk]},
                headers={'X-CSRFToken': token},
            ).status_code,
            302,
        )

    def test_extra_intakes_are_preserved(self):
        extra = self.first.intakes.create(
            date=self.today,
            slot=3,
            is_extra=True,
            taken=True,
            taken_at=timezone.now(),
        )
        self.client.post(self.url, {'medications': [self.first.pk]})
        extra.refresh_from_db()
        self.assertTrue(extra.taken)
        self.assertTrue(extra.is_extra)

    def test_stale_dashboard_cannot_change_stopped_course(self):
        self.client.post(self.url, {'medications': [self.first.pk]})
        response = self.client.post(
            reverse('toggle_intake', args=[self.taken.pk]),
            {'taken': 'false'},
            headers={'Accept': 'application/json'},
        )
        self.assertEqual(response.status_code, 409)
        self.taken.refresh_from_db()
        self.assertTrue(self.taken.taken)

    def test_failure_rolls_back_all_course_changes(self):
        with patch('django.db.models.query.QuerySet.delete', side_effect=RuntimeError('test')):
            with self.assertRaises(RuntimeError):
                self.client.post(self.url, {'medications': [self.first.pk, self.second.pk]})
        for med in [self.first, self.second]:
            med.refresh_from_db()
            self.assertIsNone(med.stopped_on)
            self.assertTrue(med.intakes.filter(date__gt=self.today).exists())
