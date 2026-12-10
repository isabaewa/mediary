"""Переключение RU/EN в браузере, динамические подписи и защита введённых данных."""

from .base import BrowserCase


class LanguageBrowserTests(BrowserCase):
    def test_language_switch_forms_fetch_pdf_and_management(self):
        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save(update_fields=['is_staff', 'is_superuser'])
        self.run_browser('languages')
        self.medication.refresh_from_db()
        self.entry.refresh_from_db()
        self.assertEqual(self.medication.name, 'English test medication')
        self.assertEqual(self.entry.mood, 'Хорошее')
        self.assertEqual(self.entry.note, 'English note')

    def test_language_switch_without_javascript(self):
        self.run_browser('languageNative')


class LanguageMobileBrowserTests(LanguageBrowserTests):
    viewport = (390, 844)
