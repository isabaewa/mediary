from django.urls import reverse

from .base import FormDataTestCase


class DiaryPreferencesTests(FormDataTestCase):
    def test_hidden_note_survives_edit_and_can_be_enabled_again(self):
        entry = self.entry()
        preferences = reverse('diary_preferences')
        edit = reverse('diary_update', args=[entry.pk])
        self.client.post(preferences, {})
        self.assertNotIn('note', self.client.get(edit).context['form'].fields)
        self.assertRedirects(self.client.post(edit, {**self.entry_data, 'note': ''}), '/')
        entry.refresh_from_db()
        self.assertEqual(entry.note, self.entry_data['note'])
        self.client.post(preferences, {'show_note': 'on'})
        self.assertEqual(self.client.get(edit).context['form'].initial['note'], entry.note)

    def test_sleep_is_optional_and_preserved_after_switching_off(self):
        entry = self.entry()
        preferences = reverse('diary_preferences')
        edit = reverse('diary_update', args=[entry.pk])
        self.client.post(preferences, {'show_sleep': 'on'})
        invalid = self.client.post(edit, {**self.entry_data, 'sleep_hours': 24, 'sleep_minutes': 1})
        self.assertIn('sleep_minutes', invalid.context['form'].errors)
        self.assertRedirects(
            self.client.post(edit, {**self.entry_data, 'sleep_hours': 7, 'sleep_minutes': 25}),
            reverse('dashboard'),
        )
        entry.refresh_from_db()
        self.assertEqual(entry.sleep_duration, 445)
        self.assertEqual(self.client.get(edit).context['form'].initial['sleep_minutes'], 25)
        self.client.post(preferences, {})
        self.assertRedirects(self.client.post(edit, self.entry_data), reverse('dashboard'))
        entry.refresh_from_db()
        self.assertEqual(entry.sleep_duration, 445)
