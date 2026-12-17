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

    def test_bowel_absence_and_multiple_events_are_distinct_and_preserved(self):
        entry = self.entry()
        preferences = reverse('diary_preferences')
        edit = reverse('diary_update', args=[entry.pk])
        self.client.post(preferences, {'show_bowel': 'on'})
        data = {
            **self.entry_data,
            'bowel_events-TOTAL_FORMS': '2',
            'bowel_events-INITIAL_FORMS': '0',
        }
        self.assertRedirects(self.client.post(edit, {**data, 'bowel_absent': 'on'}), '/')
        entry.refresh_from_db()
        self.assertTrue(entry.bowel_absent)
        events = {'bowel_events-0-recorded': 'on', 'bowel_events-1-bristol_type': '4'}
        invalid = self.client.post(edit, {**data, **events, 'bowel_absent': 'on'})
        self.assertIn('bowel_absent', invalid.context['form'].errors)
        self.assertRedirects(self.client.post(edit, {**data, **events}), '/')
        entry.refresh_from_db()
        self.assertFalse(entry.bowel_absent)
        self.assertEqual(list(entry.bowel_events.values_list('bristol_type', flat=True)), [None, 4])
        self.client.post(preferences, {})
        self.assertRedirects(self.client.post(edit, self.entry_data), '/')
        self.assertEqual(entry.bowel_events.count(), 2)

    def test_open_form_preserves_sleep_and_note_enabled_in_another_tab(self):
        entry = self.entry()
        entry.sleep_duration = 420
        entry.save(update_fields=['sleep_duration'])
        self.client.post(reverse('diary_preferences'), {'show_note': 'on', 'show_sleep': 'on'})
        data = {key: value for key, value in self.entry_data.items() if key != 'note'}
        self.assertRedirects(
            self.client.post(reverse('diary_update', args=[entry.pk]), data),
            reverse('dashboard'),
        )
        entry.refresh_from_db()
        self.assertEqual(entry.sleep_duration, 420)
        self.assertEqual(entry.note, self.entry_data['note'])
