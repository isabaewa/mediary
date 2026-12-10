"""PDF личной истории; данные выбираются обработчиком с проверкой владельца."""

from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def build_history_pdf(user, records, filters):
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
        title='Mediary - История',
        author=user.get_username(),
    )
    story = [Paragraph('Mediary - отчёт по истории', heading)]

    def paragraph(text, style=body):
        # Пользовательский текст не должен интерпретироваться как разметка PDF.
        return Paragraph(escape(str(text)).replace('\n', '<br/>'), style)

    kind = filters['kind']
    section = 'Дневник самочувствия' if kind == 'entries' else 'Приёмы препаратов'
    date_from = filters.get('date_from')
    date_to = filters.get('date_to')
    period = (f'с {date_from:%d.%m.%Y}' if date_from else 'с начала истории') + (
        f' по {date_to:%d.%m.%Y}' if date_to else ' по текущую дату'
    )
    story.extend(
        [
            paragraph(f'Пользователь: {user.get_full_name() or user.get_username()}'),
            paragraph(f'Раздел: {section}'),
            paragraph(f'Период: {period}'),
            paragraph(f'Сформирован: {timezone.localtime():%d.%m.%Y %H:%M}'),
        ]
    )
    if filters.get('q'):
        story.append(paragraph(f'Поиск: {filters["q"]}'))

    count = 0
    for record in records:
        count += 1
        if kind == 'entries':
            story.append(paragraph(f'{record.date:%d.%m.%Y}', record_heading))
            story.append(
                paragraph(
                    f'Состояние: {record.condition}. Настроение: {record.mood}. '
                    f'Боль: {record.pain_intensity}/10.'
                )
            )
            story.append(paragraph(f'Симптомы: {record.symptoms}'))
            if record.note:
                story.append(paragraph(f'Заметка: {record.note}'))
        else:
            status = (
                'Принято' if record.taken else ('Пропущено' if record.is_overdue else 'Ожидает')
            )
            story.append(
                paragraph(
                    f'{record.date:%d.%m.%Y} - {record.medication.name}',
                    record_heading,
                )
            )
            story.append(paragraph(f'Дозировка: {record.medication.dosage}. Статус: {status}.'))
            plan = (
                record.scheduled_time.strftime('%H:%M')
                if record.scheduled_time
                else 'без заданного времени'
            )
            label = (
                'Дополнительный приём'
                if record.is_extra or record.medication.as_needed
                else f'Приём {record.slot}'
            )
            story.append(paragraph(f'{label}. План: {plan}.'))
            if record.taken_at:
                taken_at = timezone.localtime(record.taken_at)
                story.append(paragraph(f'Принято: {taken_at:%d.%m.%Y %H:%M}'))
            elif record.taken:
                story.append(paragraph('Фактическое время не записано.'))
            if record.reason:
                story.append(paragraph(f'Причина: {record.reason}'))

    story.append(Spacer(1, 14))
    story.append(paragraph(f'Всего записей: {count}.'))
    if not count:
        story.append(paragraph('За выбранный период записи не найдены.'))

    def page_footer(canvas, doc):
        canvas.saveState()
        footer = Paragraph(f'Mediary · Страница {doc.page}', footer_style)
        footer.wrap(doc.width, 20)
        footer.drawOn(canvas, doc.leftMargin, 24)
        canvas.restoreState()

    document.build(story, onFirstPage=page_footer, onLaterPages=page_footer)
    return output.getvalue()
