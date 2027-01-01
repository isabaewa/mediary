"""PDF содержит все свои результаты фильтра и требует входа."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from diary.models import BodyMeasurement, HealthEntry, Medication, MedicationIntake, ReportSnapshot
from diary.reports import build_history_pdf

from .base import OwnedTestCase


class HistoryPdfTests(OwnedTestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse('history_pdf')
        self.today = timezone.localdate()

    def entry(self, user, day, **changes):
        return HealthEntry.objects.create(
            owner=user,
            date=day,
            mood='Хорошее',
            condition='Нормальное',
            symptoms='Контроль',
            pain_intensity=0,
            **changes,
        )

    def test_export_requires_login_and_read_only_method(self):
        self.assertEqual(self.client.post(self.url).status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_export_includes_all_pages_but_not_foreign_or_future_records(self):
        for offset in range(23):
            self.entry(self.user, self.today - timedelta(days=offset))
        other = get_user_model().objects.create_user(username='foreign_pdf_owner')
        self.entry(other, self.today)
        self.entry(self.user, self.today + timedelta(days=1))
        with patch('diary.report_views.build_history_pdf', wraps=build_history_pdf) as build:
            response = self.client.get(self.url, {'kind': 'entries', 'page': 2})
            records = list(build.call_args.args[1]['entries'])
        self.assertEqual(len(records), 23)
        self.assertTrue(all(record.owner_id == self.user.pk for record in records))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF-'))
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertIn('no-store', response['Cache-Control'])

    def test_period_search_and_literal_text(self):
        wanted = self.entry(self.user, self.today, note='<script> & заметка')
        self.entry(self.user, self.today - timedelta(days=1), note='Другая запись')
        with patch('diary.report_views.build_history_pdf', wraps=build_history_pdf) as build:
            response = self.client.get(
                self.url,
                {
                    'kind': 'entries',
                    'q': '<script>',
                    'date_from': self.today,
                    'date_to': self.today,
                },
            )
            self.assertEqual(list(build.call_args.args[1]['entries']), [wanted])
        self.assertEqual(response.status_code, 200)

    def test_invalid_filters_and_empty_results(self):
        for params in [
            {'kind': 'unknown'},
            {'date_from': 'wrong'},
            {'date_from': self.today, 'date_to': self.today - timedelta(days=1)},
        ]:
            self.assertEqual(self.client.get(self.url, params).status_code, 400)
        self.assertEqual(self.client.get(self.url, {'kind': 'entries'}).status_code, 200)

    def test_intake_export_and_link_preserve_filters(self):
        medication = Medication.objects.create(
            owner=self.user,
            name='Препарат & контроль',
            dosage='1 таблетка',
            as_needed=True,
        )
        MedicationIntake.objects.create(
            medication=medication,
            date=self.today,
            taken=True,
            reason='Причина <проверка>',
        )
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'%PDF-'))
        page = self.client.get(
            reverse('history'),
            {
                'kind': 'intakes',
                'q': 'контроль',
                'date_from': self.today,
                'page': 2,
            },
        )
        self.assertContains(page, 'Скачать PDF')
        self.assertContains(page, 'name="q" value="контроль"')
        self.assertContains(page, f'name="date_from" value="{self.today.isoformat()}"')
        self.assertNotContains(page, 'type="hidden" name="page"')

    def test_table_layout_and_all_time_override_dates(self):
        old = self.entry(
            self.user,
            self.today - timedelta(days=2),
            note='Одно наблюдение ' * 400,
            sleep_duration=425,
            bowel_absent=True,
        )
        new = self.entry(self.user, self.today)
        with patch('diary.report_views.build_history_pdf', wraps=build_history_pdf) as build:
            response = self.client.get(
                self.url,
                {
                    'kind': 'entries',
                    'layout': 'table',
                    'period': 'all',
                    'date_from': self.today,
                },
            )
            self.assertEqual(list(build.call_args.args[1]['entries']), [new, old])
            self.assertEqual(build.call_args.args[2]['layout'], 'table')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'%PDF-'))
        self.assertEqual(self.client.get(self.url, {'layout': 'unknown'}).status_code, 400)

    def test_combined_pdf_keeps_both_sections_and_respects_measurement_switches(self):
        entry = self.entry(self.user, self.today)
        medication = Medication.objects.create(
            owner=self.user, name='Препарат', dosage='1', as_needed=True
        )
        intake = MedicationIntake.objects.create(medication=medication, date=self.today)
        BodyMeasurement.objects.create(
            owner=self.user, date=self.today, weight_kg='70', height_cm='170'
        )
        with patch('diary.report_views.build_history_pdf', wraps=build_history_pdf) as build:
            response = self.client.get(
                self.url, {'kind': 'both', 'include_weight': 'false', 'include_height': 'false'}
            )
            _user, sections, filters = build.call_args.args
        self.assertEqual(list(sections['intakes']), [intake])
        self.assertEqual(list(sections['entries']), [entry])
        self.assertEqual(filters['measurement_columns'], [])
        self.assertEqual(filters['measurements'], [])
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'%PDF-'))
        report = self.user.report_exports.get()
        self.assertEqual(
            (report.kind, report.record_count, report.measurement_count), ('both', 2, 0)
        )
        self.assertEqual(report.observations, [])

    def test_journal_records_successful_exports_and_is_private(self):
        self.entry(self.user, self.today, note='Проверка', sleep_duration=0, bowel_absent=True)
        journal = reverse('report_exports')
        params = {'kind': 'entries', 'layout': 'table', 'q': 'Проверка', 'date_from': self.today}
        self.assertEqual(self.client.head(self.url, params).status_code, 200)
        self.assertEqual(self.client.get(self.url, {'layout': 'unknown'}).status_code, 400)
        self.assertEqual(self.user.report_exports.count(), 0)
        download = self.client.get(self.url, params)
        self.assertEqual(download.status_code, 200)
        export = self.user.report_exports.get()
        self.assertEqual(bytes(export.snapshot.content), download.content)
        self.assertTrue(export.snapshot.filename.endswith(' - дневник самочувствия.pdf'))
        self.assertEqual(export.record_count, 1)
        self.assertEqual(export.observations, ['sleep', 'bowel'])
        self.assertEqual(export.query, 'Проверка')
        self.assertEqual(export.date_from, self.today)
        self.assertEqual(list(self.client.get(journal).context['page_obj']), [export])
        self.client.force_login(get_user_model().objects.create_user(username='other_report_owner'))
        self.assertEqual(list(self.client.get(journal).context['page_obj']), [])

    def test_repeat_download_serves_original_bytes_after_the_diary_changes(self):
        entry = self.entry(self.user, self.today)
        original = self.client.get(self.url, {'kind': 'entries'})
        report = self.user.report_exports.get()
        url = reverse('report_download', args=[report.pk])
        entry.note = 'Исправлено после выгрузки'
        entry.save(update_fields=['note'])

        journal = self.client.get(reverse('report_exports'))
        self.assertContains(journal, url)
        with patch('diary.report_views.build_history_pdf') as build:
            download = self.client.get(url)
        build.assert_not_called()
        self.assertEqual(download.content, original.content)
        self.assertEqual(download['Content-Disposition'], original['Content-Disposition'])
        self.assertIn('no-store', download['Cache-Control'])
        self.assertEqual(self.user.report_exports.count(), 1)
        self.client.force_login(get_user_model().objects.create_user(username='other_pdf_reader'))
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_legacy_export_shows_metadata_without_download(self):
        report = self.user.report_exports.create(
            generated_at=timezone.now(),
            kind='entries',
            layout='detailed',
            record_count=0,
        )
        url = reverse('report_download', args=[report.pk])
        journal = self.client.get(reverse('report_exports'))
        self.assertContains(journal, 'Файл этой выгрузки не сохранён.')
        self.assertNotContains(journal, url)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_only_owner_can_delete_export_by_confirmed_post(self):
        entry = self.entry(self.user, self.today)
        self.client.get(self.url, {'kind': 'entries'})
        report = self.user.report_exports.get()
        url = reverse('report_delete', args=[report.pk])
        other = Client()
        other.force_login(get_user_model().objects.create_user(username='other_report_deleter'))
        self.assertEqual(other.post(url).status_code, 404)
        self.assertContains(self.client.get(url), 'Удалить отчёт?')
        self.assertTrue(ReportSnapshot.objects.filter(pk=report.pk).exists())
        self.assertRedirects(self.client.post(url), reverse('report_exports'))
        self.assertFalse(self.user.report_exports.exists())
        self.assertFalse(ReportSnapshot.objects.filter(pk=report.pk).exists())
        self.assertTrue(HealthEntry.objects.filter(pk=entry.pk).exists())
