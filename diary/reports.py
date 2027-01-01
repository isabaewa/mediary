"""PDF личной истории; данные выбираются обработчиком с проверкой владельца."""

from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.utils import timezone
from django.utils.formats import number_format
from django.utils.translation import gettext as _
from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer

from .measurements import weight_trend
from .models import ReportExport


def draw_weight_chart(points, width):
    """Расположить точки пропорционально числу дней между измерениями."""
    height = 155
    left, right, bottom, top = 66, width - 12, 25, height - 15
    lowest = min(point['weight'] for point in points)
    highest = max(point['weight'] for point in points)
    padding = max((highest - lowest) / 10, 0.1)
    floor, ceiling = max(0, lowest - padding), highest + padding
    chart = Drawing(width, height)
    for value in (floor, (floor + ceiling) / 2, ceiling):
        y = bottom + (value - floor) * (top - bottom) / (ceiling - floor)
        chart.add(Line(left, y, right, y, strokeColor=colors.lightgrey))
        label = f'{number_format(value, decimal_pos=2)} {_("кг")}'
        chart.add(String(left - 6, y - 3, label, fontName='Mediary', fontSize=8, textAnchor='end'))
    positions = [
        (
            left + point['days'] * (right - left) / points[-1]['days'],
            bottom + (point['weight'] - floor) * (top - bottom) / (ceiling - floor),
        )
        for point in points
    ]
    accent = colors.HexColor('#087f6b')
    chart.add(PolyLine(positions, strokeColor=accent, strokeWidth=1.5))
    for x, y in positions:
        chart.add(Circle(x, y, 2.5, strokeColor=None, fillColor=accent))
    chart.add(String(left, 8, points[0]['date'], fontName='Mediary', fontSize=8))
    chart.add(
        String(right, 8, points[-1]['date'], fontName='Mediary', fontSize=8, textAnchor='end')
    )
    return chart


def observation_lines(entry):
    if entry.sleep_duration_display:
        yield f'{_("Сон")} · {entry.sleep_duration_display}'
    if entry.sleep_quality is not None:
        yield f'{_("Качество сна")} · {entry.get_sleep_quality_display()}'
    if entry.sleep_bedtime is not None:
        yield f'{_("Время засыпания")} · {entry.sleep_bedtime:%H:%M}'
    if entry.sleep_wake_time is not None:
        yield f'{_("Время пробуждения")} · {entry.sleep_wake_time:%H:%M}'
    if entry.bowel_absent:
        yield _('Стула не было')
    for number, event in enumerate(entry.bowel_events.all(), start=1):
        details = [_('Событие %(number)s') % {'number': number}]
        if event.time is not None:
            details.append(f'{event.time:%H:%M}')
        if event.bristol_type:
            details.append(_('Тип по Бристольской шкале: %(type)s') % {'type': event.bristol_type})
        if event.note:
            details.append(event.note)
        yield ' · '.join(details)


def intake_status(record):
    if record.taken:
        return _('Принято')
    return _('Пропущено') if record.is_overdue else _('Ожидает')


def report_table(records, kind, paragraph, width, header_style):
    if kind == 'entries':
        columns = [_('Дата'), _('Самочувствие'), _('Настроение'), _('Боль'), _('Наблюдения')]
        fractions = (0.15, 0.19, 0.16, 0.08, 0.42)
        values = [
            (
                f'{entry.date:%d.%m.%Y}',
                entry.get_condition_display(),
                entry.get_mood_display(),
                f'{entry.pain_intensity}/10',
                '\n'.join(filter(None, (entry.symptoms, entry.note, *observation_lines(entry)))),
            )
            for entry in records
        ]
    else:
        columns = [
            _('Дата'),
            _('Препарат'),
            _('Доза'),
            _('Плановое время'),
            _('Фактическое время'),
            _('Статус и примечания'),
        ]
        fractions = (0.14, 0.17, 0.14, 0.15, 0.18, 0.22)
        values = [
            (
                f'{record.date:%d.%m.%Y}',
                record.medication.name,
                record.medication.dosage,
                record.scheduled_time.strftime('%H:%M')
                if record.scheduled_time is not None
                else '—',
                timezone.localtime(record.taken_at).strftime('%d.%m.%Y %H:%M')
                if record.taken_at
                else '—',
                '\n'.join(
                    filter(
                        None,
                        (
                            intake_status(record),
                            _('Дополнительный приём')
                            if record.is_extra or record.medication.as_needed
                            else '',
                            record.reason,
                        ),
                    )
                ),
            )
            for record in records
        ]
    return LongTable(
        [
            [paragraph(label, header_style) for label in columns],
            *([paragraph(value) for value in row] for row in values),
        ],
        colWidths=[width * fraction for fraction in fractions],
        repeatRows=1,
        splitInRow=1,
        style=[
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#edf5f2')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.lightgrey),
        ],
    )


def add_detailed_records(story, records, kind, paragraph, record_heading):
    for record in records:
        if kind == 'entries':
            story.append(paragraph(f'{record.date:%d.%m.%Y}', record_heading))
            story.append(
                paragraph(
                    (
                        _('Состояние: %(value1)s. Настроение: %(value2)s. Боль: %(value3)s/10.')
                        % {
                            'value1': record.get_condition_display(),
                            'value2': record.get_mood_display(),
                            'value3': record.pain_intensity,
                        }
                    )
                )
            )
            story.append(paragraph((_('Симптомы: %(value1)s') % {'value1': record.symptoms})))
            if record.note:
                story.append(paragraph((_('Заметка: %(value1)s') % {'value1': record.note})))
            story.extend(paragraph(line) for line in observation_lines(record))
        else:
            status = intake_status(record)
            story.append(
                paragraph(
                    f'{record.date:%d.%m.%Y} - {record.medication.name}',
                    record_heading,
                )
            )
            story.append(
                paragraph(
                    (
                        _('Дозировка: %(value1)s. Статус: %(value2)s.')
                        % {'value1': record.medication.dosage, 'value2': status}
                    )
                )
            )
            plan = (
                record.scheduled_time.strftime('%H:%M')
                if record.scheduled_time
                else _('без заданного времени')
            )
            label = (
                _('Дополнительный приём')
                if record.is_extra or record.medication.as_needed
                else (_('Приём %(value1)s') % {'value1': record.slot})
            )
            story.append(
                paragraph((_('%(value1)s. План: %(value2)s.') % {'value1': label, 'value2': plan}))
            )
            if record.taken_at:
                taken_at = timezone.localtime(record.taken_at)
                story.append(
                    paragraph(
                        (_('Принято: %(value1)s') % {'value1': format(taken_at, '%d.%m.%Y %H:%M')})
                    )
                )
            elif record.taken:
                story.append(paragraph(_('Фактическое время не записано.')))
            if record.reason:
                story.append(paragraph((_('Причина: %(value1)s') % {'value1': record.reason})))


def build_history_pdf(user, sections, filters):
    """Сформировать все результаты фильтра, без ограничения страницей сайта."""
    font_dir = Path(__file__).parent / 'fonts'
    # Шрифты поставляются с проектом, поэтому PDF не зависит от шрифтов сервера.
    if 'Mediary' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('Mediary', str(font_dir / 'DejaVuSans.ttf')))
        pdfmetrics.registerFont(TTFont('MediaryBold', str(font_dir / 'DejaVuSans-Bold.ttf')))
        pdfmetrics.registerFontFamily(
            'Mediary',
            normal='Mediary',
            bold='MediaryBold',
            italic='Mediary',
            boldItalic='MediaryBold',
        )

    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        'ReportBody',
        fontName='Mediary',
        fontSize=10,
        leading=15,
        spaceAfter=6,
        wordWrap='CJK',
    )
    heading = ParagraphStyle(
        'ReportHeading',
        parent=body,
        fontName='MediaryBold',
        fontSize=17,
        leading=23,
        textColor=colors.HexColor('#087f6b'),
        spaceAfter=14,
    )
    record_heading = ParagraphStyle(
        'RecordHeading',
        parent=body,
        fontName='MediaryBold',
        spaceBefore=13,
        keepWithNext=True,
    )
    table_heading = ParagraphStyle('TableHeading', parent=body, wordWrap=None)
    footer_style = ParagraphStyle(
        'Footer',
        parent=styles['Normal'],
        fontName='Mediary',
        fontSize=8,
        alignment=TA_CENTER,
    )
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=42,
        leftMargin=42,
        topMargin=42,
        bottomMargin=45,
        title=_('Mediary - История'),
        author=user.get_username(),
    )
    story = [Paragraph(_('Mediary - отчёт по истории'), heading)]

    def paragraph(text, style=body):
        # Пользовательский текст не должен интерпретироваться как разметка PDF.
        return Paragraph(escape(str(text)).replace('\n', '<br/>'), style)

    section = ReportExport.Kind(filters['kind']).label
    date_from = filters.get('date_from')
    date_to = filters.get('date_to')
    period = (
        (_('с %(value1)s') % {'value1': format(date_from, '%d.%m.%Y')})
        if date_from
        else _('с начала истории')
    ) + (
        (_(' по %(value1)s') % {'value1': format(date_to, '%d.%m.%Y')})
        if date_to
        else _(' по текущую дату')
    )
    story.extend(
        [
            paragraph(
                (
                    _('Пользователь: %(value1)s')
                    % {'value1': user.get_full_name() or user.get_username()}
                )
            ),
            paragraph((_('Раздел: %(value1)s') % {'value1': section})),
            paragraph((_('Период: %(value1)s') % {'value1': period})),
            paragraph(
                (
                    _('Сформирован: %(value1)s')
                    % {
                        'value1': format(
                            timezone.localtime(filters.get('generated_at')), '%d.%m.%Y %H:%M'
                        )
                    }
                )
            ),
        ]
    )
    if filters.get('q'):
        story.append(paragraph((_('Поиск: %(value1)s') % {'value1': filters['q']})))

    count = sum(len(records) for records in sections.values())
    table_layout = filters.get('layout') == 'table'
    if count:
        for section_kind, records in sections.items():
            if len(sections) > 1:
                story.append(paragraph(section_kind.label, record_heading))
            if not records:
                story.append(paragraph(_('За выбранный период записи не найдены.')))
            elif table_layout:
                story.append(
                    report_table(
                        records, section_kind, paragraph, document.width - 12, table_heading
                    )
                )
            else:
                add_detailed_records(story, records, section_kind, paragraph, record_heading)

    story.append(Spacer(1, 14))
    story.append(paragraph((_('Всего записей: %(value1)s.') % {'value1': count})))
    if not count:
        story.append(paragraph(_('За выбранный период записи не найдены.')))

    columns = filters['measurement_columns']
    if columns:
        measurements = filters['measurements']
        story.append(paragraph(_('Измерения'), record_heading))
        if filters['include_weight']:
            trend = weight_trend(measurements)
            if len(trend['points']) > 1:
                story.append(paragraph(f'{_("Изменение веса")} · {trend["change"]} {_("кг")}'))
                story.append(draw_weight_chart(trend['points'], document.width - 12))
            elif trend['points']:
                story.append(paragraph(_('Для графика нужны измерения веса за разные даты.')))
            else:
                story.append(paragraph(_('Вес не отмечен.')))
        if measurements:
            rows = [[paragraph(_('Дата')), *(paragraph(label) for _, label in columns)]]
            for measurement in measurements:
                values = (getattr(measurement, field) for field, _ in columns)
                rows.append(
                    [
                        paragraph(f'{measurement.date:%d.%m.%Y}'),
                        *(
                            paragraph(number_format(value) if value is not None else '—')
                            for value in values
                        ),
                    ]
                )
            story.append(
                LongTable(
                    rows,
                    colWidths=[(document.width - 12) / len(rows[0])] * len(rows[0]),
                    repeatRows=1,
                    style=[
                        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                        ('LINEBELOW', (0, 0), (-1, 0), 0.75, colors.lightgrey),
                    ],
                )
            )
        else:
            story.append(paragraph(_('За выбранный период измерения не найдены.')))

    def page_footer(canvas, doc):
        canvas.saveState()
        footer = Paragraph(
            (_('Mediary · Страница %(value1)s') % {'value1': doc.page}), footer_style
        )
        footer.wrap(doc.width, 20)
        footer.drawOn(canvas, doc.leftMargin, 24)
        canvas.restoreState()

    document.build(story, onFirstPage=page_footer, onLaterPages=page_footer)
    return output.getvalue()
