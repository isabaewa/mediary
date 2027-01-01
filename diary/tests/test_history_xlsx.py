from datetime import time, timedelta
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from diary.models import BodyMeasurement, BowelEvent, HealthEntry, Medication, MedicationIntake
from diary.report_views import REPORT_CONTENT_TYPES

from .base import OwnedTestCase

MAIN_NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
CHART_NS = 'http://schemas.openxmlformats.org/drawingml/2006/chart'


def workbook_strings(workbook):
    shared = ElementTree.fromstring(workbook.read('xl/sharedStrings.xml'))
    return {node.text for node in shared.iter(f'{{{MAIN_NS}}}t')}


def sheet_cells(workbook, index=1):
    sheet = ElementTree.fromstring(workbook.read(f'xl/worksheets/sheet{index}.xml'))
    return {cell.get('r'): cell for cell in sheet.iter(f'{{{MAIN_NS}}}c')}


class HistoryXlsxTests(OwnedTestCase):
    def test_diary_includes_typed_observations_only_from_the_selected_period(self):
        today = timezone.localdate()
        yesterday = today - timedelta(days=1)
        entry = HealthEntry.objects.create(
            owner=self.user,
            date=today,
            pain_intensity=3,
            symptoms='Моя запись',
            note='=2+3',
            sleep_duration=90,
            sleep_quality=4,
            sleep_bedtime=time(23, 30),
        )
        BowelEvent.objects.create(entry=entry, time=time(8, 30), bristol_type=4, note='Событие A')
        HealthEntry.objects.create(
            owner=self.user,
            date=today - timedelta(days=2),
            pain_intensity=1,
            symptoms='Вне периода',
        )
        other = get_user_model().objects.create_user(username='other_xlsx_owner')
        HealthEntry.objects.create(
            owner=other, date=today, pain_intensity=0, symptoms='Чужая запись'
        )
        for owner, day, weight in [
            (self.user, today, '65.40'),
            (self.user, yesterday, '67.00'),
            (self.user, today - timedelta(days=2), '88.22'),
            (other, today, '99.33'),
        ]:
            BodyMeasurement.objects.create(owner=owner, date=day, weight_kg=weight)

        response = self.client.get(
            reverse('history_xlsx'), {'kind': 'entries', 'date_from': yesterday}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], REPORT_CONTENT_TYPES['xlsx'])
        self.assertTrue(response['Content-Disposition'].endswith('.xlsx'))
        with ZipFile(BytesIO(response.content)) as workbook:
            strings = workbook_strings(workbook)
            self.assertTrue({'Моя запись', '=2+3', 'Событие A'} <= strings)
            self.assertFalse({'Чужая запись', 'Вне периода'} & strings)

            diary = sheet_cells(workbook)
            self.assertNotEqual(diary['A2'].get('t'), 's')
            self.assertEqual(diary['D2'].findtext(f'{{{MAIN_NS}}}v'), '3')
            self.assertEqual(diary['F2'].get('t'), 's')
            self.assertFalse(
                any(cell.find(f'{{{MAIN_NS}}}f') is not None for cell in diary.values())
            )
            self.assertAlmostEqual(float(diary['G2'].findtext(f'{{{MAIN_NS}}}v')), 1.5 / 24)
            measurements = sheet_cells(workbook, index=3)
            self.assertAlmostEqual(float(measurements['B2'].findtext(f'{{{MAIN_NS}}}v')), 65.4)
            self.assertNotIn('B4', measurements)
            chart = ElementTree.fromstring(workbook.read('xl/charts/chart1.xml'))
            self.assertIsNotNone(chart.find(f'.//{{{CHART_NS}}}dateAx'))

        report = self.user.report_exports.get()
        self.assertEqual(report.file_format, 'xlsx')
        self.assertEqual(report.record_count, 1)
        self.assertEqual(report.measurement_count, 2)
        self.assertEqual(report.observations, ['sleep', 'bowel', 'weight'])
        download = self.client.get(reverse('report_download', args=[report.pk]))
        self.assertEqual(download.content, response.content)
        self.assertEqual(download['Content-Type'], response['Content-Type'])

    def test_intake_export_preserves_filters_and_offers_excel_in_history(self):
        today = timezone.localdate()
        medicine = Medication.objects.create(
            owner=self.user, name='Контроль', dosage='1', as_needed=True
        )
        MedicationIntake.objects.create(
            medication=medicine,
            date=today - timedelta(days=1),
            taken=True,
            taken_at=timezone.now(),
            reason='Искомая причина',
        )
        MedicationIntake.objects.create(
            medication=medicine,
            date=today,
            taken=True,
            reason='Другая причина',
        )
        params = {'kind': 'intakes', 'q': 'Искомая', 'date_from': today}
        history = self.client.get(reverse('history'), params)
        self.assertContains(history, 'Скачать Excel')
        self.assertContains(history, 'name="q" value="Искомая"')

        response = self.client.get(reverse('history_xlsx'), {**params, 'period': 'all'})
        self.assertEqual(response.status_code, 200)
        with ZipFile(BytesIO(response.content)) as workbook:
            self.assertTrue(
                {'Контроль', 'Искомая причина', 'Принято'} <= workbook_strings(workbook)
            )
            self.assertNotIn('Другая причина', workbook_strings(workbook))
            cells = sheet_cells(workbook)
            self.assertNotEqual(cells['F2'].get('t'), 's')
        report = self.user.report_exports.get()
        self.assertIsNone(report.date_from)
        self.assertEqual(report.record_count, 1)

    def test_combined_report_includes_only_the_selected_measurement_columns(self):
        today = timezone.localdate()
        medication = Medication.objects.create(
            owner=self.user, name='Проверка препарата', dosage='1', as_needed=True
        )
        MedicationIntake.objects.create(medication=medication, date=today)
        HealthEntry.objects.create(
            owner=self.user, date=today, pain_intensity=0, symptoms='Проверка дневника'
        )
        BodyMeasurement.objects.create(owner=self.user, date=today, weight_kg='70', height_cm='170')
        BodyMeasurement.objects.create(owner=self.user, date=today, weight_kg='72')
        other = get_user_model().objects.create_user(username='other_height_owner')
        BodyMeasurement.objects.create(owner=other, date=today, height_cm='190')
        response = self.client.get(
            reverse('history_xlsx'),
            {
                'kind': 'both',
                'q': 'Проверка',
                'include_weight': 'false',
                'include_height': ['false', 'true'],
            },
        )
        self.assertEqual(response.status_code, 200)
        with ZipFile(BytesIO(response.content)) as workbook:
            strings = workbook_strings(workbook)
            self.assertTrue({'Проверка препарата', 'Проверка дневника', 'Рост, см'} <= strings)
            self.assertNotIn('Вес, кг', strings)
            self.assertNotIn('xl/charts/chart1.xml', workbook.namelist())
            measurements = sheet_cells(workbook, index=3)
            self.assertAlmostEqual(float(measurements['B2'].findtext(f'{{{MAIN_NS}}}v')), 170)
            self.assertNotIn('C2', measurements)
            self.assertNotIn('B3', measurements)
        report = self.user.report_exports.get()
        self.assertEqual(
            (report.kind, report.record_count, report.measurement_count), ('both', 2, 1)
        )
        self.assertEqual(report.observations, ['height'])

    def test_text_longer_than_one_cell_is_kept_in_a_continuation_sheet(self):
        note = 'А' * 34000 + 'Конец длинной заметки'
        HealthEntry.objects.create(
            owner=self.user, date=timezone.localdate(), pain_intensity=0, note=note
        )
        response = self.client.get(reverse('history_xlsx'), {'kind': 'entries'})
        self.assertEqual(response.status_code, 200)
        with ZipFile(BytesIO(response.content)) as workbook:
            strings = workbook_strings(workbook)
            self.assertIn(note[:32767], strings)
            self.assertIn(note[32767:], strings)
