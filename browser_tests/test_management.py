"""Администратор выполняет CRUD в собственном интерфейсе на разных экранах."""

from diary.models import Medication

from .base import BrowserCase


class ManagementBrowserTests(BrowserCase):
    def test_management_user_and_record_workflows(self):
        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save(update_fields=['is_staff', 'is_superuser'])
        self.run_browser('management')
        self.medication.refresh_from_db()
        self.entry.refresh_from_db()
        self.assertEqual(self.medication.name, 'Курс после редактирования')
        self.assertEqual(self.entry.note, 'Исправлено администратором')
        self.assertEqual(Medication.objects.filter(owner=self.user).count(), 1)
        self.assertTrue(self.medication.intakes.filter(reason='Административная проверка').exists())


class ManagementMobileBrowserTests(ManagementBrowserTests):
    viewport = (390, 844)
