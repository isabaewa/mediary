"""Табличный отчёт с датами, временем и числами в формате Excel."""

from datetime import date, datetime, timedelta
from io import BytesIO

from django.utils import timezone
from django.utils.translation import gettext as _
from xlsxwriter import Workbook

from .measurements import daily_weights
from .models import ReportExport
from .reports import intake_status

EXCEL_FIRST_DATE = date(1900, 1, 1)
EXCEL_CELL_TEXT_LIMIT = 32767


class TooManyReportRows(ValueError):
    """Количество строк превышает размер листа XLSX."""


class ReportWorkbook:
    def __init__(self, workbook):
        self.workbook = workbook
        self.formats = {
            'header': workbook.add_format(
                {'bold': True, 'bg_color': '#087f6b', 'font_color': '#FFFFFF', 'text_wrap': True}
            ),
            'text': workbook.add_format({'text_wrap': True, 'valign': 'top'}),
            'date': workbook.add_format({'num_format': 'dd.mm.yyyy'}),
            'datetime': workbook.add_format({'num_format': 'dd.mm.yyyy hh:mm'}),
            'time': workbook.add_format({'num_format': 'hh:mm'}),
            'duration': workbook.add_format({'num_format': '[h]:mm'}),
            'decimal': workbook.add_format({'num_format': '0.00'}),
            'change': workbook.add_format({'num_format': '+0.00;-0.00;0.00'}),
        }
        self.text_continuations = []

    def add_table(self, name, columns, rows):
        sheet = self.workbook.add_worksheet(name)
        for col, (label, width, format_name) in enumerate(columns):
            sheet.write(0, col, label, self.formats['header'])
            sheet.set_column(col, col, width, self.formats.get(format_name))
        sheet.set_row(0, 30)
        sheet.freeze_panes(1, 0)

        row = 0
        for row, values in enumerate(rows, start=1):
            if row >= sheet.xls_rowmax:
                raise TooManyReportRows
            for col, value in enumerate(values):
                if isinstance(value, str) and len(value) > EXCEL_CELL_TEXT_LIMIT:
                    self.text_continuations.append((name, row + 1, columns[col][0], value))
                    value = f'{value[:2000]}… ({_("Продолжение текста")})'
                elif isinstance(value, date):
                    day = value.date() if isinstance(value, datetime) else value
                    if day < EXCEL_FIRST_DATE:
                        value = (
                            value.isoformat(sep=' ')
                            if isinstance(value, datetime)
                            else value.isoformat()
                        )
                sheet.write(row, col, value)
        if row:
            sheet.autofilter(0, 0, row, len(columns) - 1)
        return sheet

    def add_text_continuations(self):
        if not self.text_continuations:
            return
        self.add_table(
            _('Продолжение текста'),
            [
                (_('Лист'), 23, None),
                (_('Строка'), 10, None),
                (_('Столбец'), 20, None),
                (_('Фрагмент'), 12, None),
                (_('Текст'), 65, 'text'),
            ],
            (
                (sheet, row, column, number, text[offset : offset + EXCEL_CELL_TEXT_LIMIT])
                for sheet, row, column, text in self.text_continuations
                for number, offset in enumerate(range(0, len(text), EXCEL_CELL_TEXT_LIMIT), start=1)
            ),
        )

    def add_weight_chart(self, weights):
        name = _('Динамика веса')
        sheet = self.add_table(
            name,
            [(_('Дата'), 16, 'date'), (_('Вес, кг'), 15, 'decimal')],
            weights,
        )
        chart = self.workbook.add_chart({'type': 'line'})
        chart.add_series(
            {
                'categories': [name, 1, 0, len(weights), 0],
                'values': [name, 1, 1, len(weights), 1],
                'line': {'color': '#087f6b'},
                'marker': {'type': 'circle', 'size': 5},
            }
        )
        chart.set_title({'name': _('График веса')})
        chart.set_x_axis({'date_axis': True, 'num_format': 'dd.mm.yyyy'})
        chart.set_y_axis({'name': _('Вес, кг')})
        chart.set_legend({'none': True})
        sheet.insert_chart('D2', chart)


def diary_rows(entries):
    for entry in entries:
        yield (
            entry.date,
            entry.get_condition_display(),
            entry.get_mood_display(),
            entry.pain_intensity,
            entry.symptoms,
            entry.note,
            timedelta(minutes=entry.sleep_duration) if entry.sleep_duration is not None else None,
            entry.sleep_quality,
            entry.sleep_bedtime,
            entry.sleep_wake_time,
            0 if entry.bowel_absent else (len(entry.bowel_events.all()) or None),
        )


def intake_rows(intakes):
    for intake in intakes:
        yield (
            intake.date,
            intake.medication.name,
            intake.medication.dosage,
            _('Дополнительный приём')
            if intake.is_extra or intake.medication.as_needed
            else intake.slot,
            intake.scheduled_time,
            timezone.localtime(intake.taken_at).replace(tzinfo=None) if intake.taken_at else None,
            intake_status(intake),
            intake.reason,
        )


def add_diary_sheets(report, entries):
    report.add_table(
        _('Дневник самочувствия'),
        [
            (_('Дата'), 16, 'date'),
            (_('Самочувствие'), 18, None),
            (_('Настроение'), 17, None),
            (_('Боль'), 10, None),
            (_('Симптомы'), 36, 'text'),
            (_('Заметка'), 44, 'text'),
            (_('Длительность сна'), 18, 'duration'),
            (_('Качество сна'), 14, None),
            (_('Время засыпания'), 18, 'time'),
            (_('Время пробуждения'), 19, 'time'),
            (_('Событий стула'), 17, None),
        ],
        diary_rows(entries),
    )
    if any(entry.bowel_events.all() for entry in entries):
        report.add_table(
            _('Стул'),
            [
                (_('Дата'), 16, 'date'),
                (_('Событие'), 12, None),
                (_('Время события'), 18, 'time'),
                (_('Тип по Бристольской шкале'), 26, None),
                (_('Примечания'), 44, 'text'),
            ],
            (
                (entry.date, number, event.time, event.bristol_type, event.note)
                for entry in entries
                for number, event in enumerate(entry.bowel_events.all(), start=1)
            ),
        )


def add_report_info(report, user, sections, filters, weights):
    sheet = report.workbook.add_worksheet(_('Параметры отчёта'))
    sheet.set_column(0, 0, 26)
    sheet.set_column(1, 1, 48, report.formats['text'])
    now = timezone.localtime(filters['generated_at'])
    metadata = [
        (_('Сформирован'), now.replace(tzinfo=None), 'datetime'),
        (_('Пользователь'), user.get_full_name() or user.get_username(), 'text'),
        (_('Раздел'), str(ReportExport.Kind(filters['kind']).label), 'text'),
        (_('С даты'), filters['date_from'] or _('с начала истории'), 'date'),
        (_('По дату'), filters['date_to'] or now.date(), 'date'),
        (_('Поиск'), filters['q'], 'text'),
        (_('Записей'), sum(len(records) for records in sections.values()), None),
    ]
    if len(weights) > 1:
        metadata.append(
            (f'{_("Изменение веса")}, {_("кг")}', weights[-1][1] - weights[0][1], 'change')
        )
    elif filters['include_weight']:
        note = (
            _('Для графика нужны измерения веса за разные даты.')
            if weights
            else _('Вес не отмечен.')
        )
        metadata.append((_('График веса'), note, 'text'))
    for row, (label, value, format_name) in enumerate(metadata):
        sheet.write(row, 0, label, report.formats['header'])
        sheet.write(row, 1, value, report.formats.get(format_name))


def build_history_xlsx(user, sections, filters):
    """Выгрузить выбранные разделы и измерения на отдельных листах."""
    output = BytesIO()
    options = {'in_memory': True, 'strings_to_formulas': False, 'strings_to_urls': False}
    with Workbook(output, options) as workbook:
        report = ReportWorkbook(workbook)
        if ReportExport.Kind.INTAKES in sections:
            report.add_table(
                _('Приёмы препаратов'),
                [
                    (_('Дата'), 16, 'date'),
                    (_('Препарат'), 25, 'text'),
                    (_('Доза'), 23, 'text'),
                    (_('Приём'), 24, None),
                    (_('Плановое время'), 17, 'time'),
                    (_('Фактическое время'), 23, 'datetime'),
                    (_('Статус'), 14, None),
                    (_('Причина'), 36, 'text'),
                ],
                intake_rows(sections[ReportExport.Kind.INTAKES]),
            )
        if ReportExport.Kind.ENTRIES in sections:
            add_diary_sheets(report, sections[ReportExport.Kind.ENTRIES])
        columns = filters['measurement_columns']
        measurements = filters['measurements']
        if columns:
            report.add_table(
                _('Измерения'),
                [(_('Дата'), 16, 'date'), *((label, 15, 'decimal') for _, label in columns)],
                (
                    (row.date, *(getattr(row, field) for field, _ in columns))
                    for row in measurements
                ),
            )
        weights = daily_weights(measurements) if filters['include_weight'] else []
        # Для оси дат Excel нужны даты не раньше 1900 года.
        chart_weights = [(day, weight) for day, weight in weights if day >= EXCEL_FIRST_DATE]
        if len(chart_weights) > 1:
            report.add_weight_chart(chart_weights)
        add_report_info(report, user, sections, filters, weights)
        report.add_text_continuations()
    return output.getvalue()
