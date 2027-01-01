"""Пользовательские сценарии с настоящими POST, GET и тестовой базой Django."""

from datetime import timedelta

from django.core import mail
from django.test import override_settings
from django.utils import timezone

from diary.models import (
    CatalogMedication,
    DiaryPreferences,
    HealthEntry,
    Medication,
    MedicationIntake,
)

from .base import BrowserCase


class ComponentTests(BrowserCase):
    def test_bowel_controls_save_selected_type_and_explicit_removals(self):
        DiaryPreferences.objects.create(owner=self.user, show_bowel=True)
        self.run_browser('bowelControls')
        self.entry.refresh_from_db()
        self.assertTrue(self.entry.bowel_absent)
        self.assertFalse(self.entry.bowel_events.exists())

    def test_catalog_suggestion_prefills_reference_fields(self):
        CatalogMedication.objects.create(
            name='Проверочная позиция',
            release_form='Таблетки',
            strength='25 мг',
            source_url='https://example.test/reference',
            status=CatalogMedication.Status.PUBLISHED,
        )
        self.run_browser('catalogSuggestion')

    def test_medication_filters_survive_navigation_and_reset(self):
        self.run_browser('savedFilters')

    def prepare_history(self):
        today = timezone.localdate()
        self.medication.name = 'Демонстрационный курс'
        self.medication.save()
        for offset in range(1, 26):
            day = today - timedelta(days=offset)
            MedicationIntake.objects.create(
                medication=self.medication, date=day, reason='Проверка истории'
            )
            HealthEntry.objects.create(
                owner=self.user,
                date=day,
                mood='Хорошее',
                condition='Нормальное',
                symptoms='Проверка истории',
                pain_intensity=2,
            )

    def test_history_filters_pages_fetch_back_and_retry(self):
        self.prepare_history()
        self.run_browser('historyList')

    def test_history_filters_work_without_javascript(self):
        self.prepare_history()
        self.run_browser('historyNative')

    def test_single_course_has_no_select_all_control(self):
        self.run_browser('singleCourseSelection')
        self.medication.refresh_from_db()
        self.assertIsNone(self.medication.stopped_on)

    def test_bulk_stop_courses_from_list(self):
        second = Medication.objects.create(
            owner=self.user,
            name='Второй тестовый курс',
            dosage='Тестовая дозировка',
            start_date=timezone.localdate(),
            end_date=timezone.localdate(),
        )
        yesterday = timezone.localdate() - timedelta(days=1)
        tomorrow = timezone.localdate() + timedelta(days=1)
        Medication.objects.create(
            owner=self.user,
            name='Архивный тестовый курс',
            dosage='1',
            start_date=yesterday,
            end_date=yesterday,
        )
        Medication.objects.create(
            owner=self.user,
            name='Препарат без курса',
            dosage='1',
            as_needed=True,
        )
        Medication.objects.create(
            owner=self.user,
            name='Будущий тестовый курс',
            dosage='1',
            start_date=tomorrow,
            end_date=tomorrow,
        )
        self.run_browser('stopCourses')
        self.medication.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(self.medication.stopped_on, timezone.localdate())
        self.assertEqual(second.stopped_on, timezone.localdate())
        self.assertEqual(self.medication.intakes.count(), 1)
        self.assertTrue(self.medication.intakes.get().taken)

    @override_settings(
        MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}}
    )
    def test_profile_can_be_opened_and_edited_without_losing_session(self):
        self.run_browser('profile')
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, 'updated_browser_user')
        self.assertEqual(self.user.first_name, 'Анна')
        self.assertEqual(self.user.last_name, 'Тестовая')
        self.assertEqual(self.user.email, '')
        self.assertEqual(self.user.email_verification.pending_email, 'profile@example.test')
        self.assertFalse(self.user.is_staff)
        link = next(line for line in mail.outbox[-1].body.splitlines() if line.startswith('http'))
        self.run_browser('emailConfirmation', parameters={'MEDIARY_TEST_CONFIRMATION_URL': link})
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'profile@example.test')

    def test_medication_search_filters_sort_and_pagination(self):
        for index in range(25):
            Medication.objects.create(
                owner=self.user,
                name=f'Запас {index:02}',
                dosage='Тестовая дозировка',
                as_needed=True,
            )
        self.run_browser('medicationList')

    def test_diary_search_filters_ranges_and_reset(self):
        today = timezone.localdate()
        for index in range(1, 26):
            HealthEntry.objects.create(
                owner=self.user,
                date=today - timedelta(days=index),
                mood='Хорошее',
                condition='Нормальное',
                pain_intensity=index % 11,
                symptoms='Головная боль',
            )
        self.run_browser('diaryList')

    def test_medication_mode_count_and_save(self):
        self.run_browser('medication')
        self.medication.refresh_from_db()
        self.assertTrue(self.medication.as_needed)
        self.assertEqual(self.medication.frequency, 'После еды')
        self.assertEqual(self.medication.intakes.filter(taken=True).count(), 1)
        self.assertEqual(self.medication.intakes.filter(taken=False).count(), 0)

    def test_health_choices_initial_value_and_save(self):
        self.run_browser('health')
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.mood, 'Отличное')
        self.assertEqual(self.entry.condition, 'Отличное')
        self.assertEqual(self.entry.pain_intensity, 0)

    def test_pill_toggle_updates_database_and_progress_without_navigation(self):
        self.run_browser('toggle')
        self.assertEqual(self.medication.intakes.filter(taken=True).count(), 1)
        last = self.medication.intakes.get(slot=2)
        self.assertFalse(last.taken)
        self.assertIsNone(last.taken_at)

    def test_failed_request_does_not_change_status_and_can_be_retried(self):
        self.run_browser('retry')
        self.assertEqual(self.medication.intakes.filter(taken=True).count(), 2)

    def test_quick_intake_uses_app_timezone_and_preserves_daily_goal(self):
        self.run_browser('quick')
        extra = MedicationIntake.objects.select_related('medication').get(is_extra=True)
        self.assertEqual(extra.reason, 'Synthetic reason')
        self.assertEqual(extra.medication.owner_id, self.user.pk)
        self.assertTrue(extra.medication.as_needed)
        self.assertEqual(self.medication.intakes.filter(is_extra=False).count(), 2)

    def test_native_diary_form_works_without_javascript(self):
        self.run_browser('native')
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.mood, 'Плохое')
        self.assertEqual(self.entry.pain_intensity, 6)


class MobileComponentTests(ComponentTests):
    """Те же сценарии выполняются на узком экране без копирования тестов."""

    viewport = (390, 844)
