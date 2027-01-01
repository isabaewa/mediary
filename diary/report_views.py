"""Скачивание отчёта по тем же фильтрам и правилам доступа, что и история."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from .filter_forms import ReportFilterForm
from .models import ReportExport, ReportSnapshot
from .reports import build_history_pdf
from .selectors import history_records_for
from .xlsx_reports import TooManyReportRows, build_history_xlsx

REPORT_CONTENT_TYPES = {
    ReportExport.FileFormat.PDF: 'application/pdf',
    ReportExport.FileFormat.XLSX: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
}


def report_response(content, filename, file_format):
    response = HttpResponse(content, content_type=REPORT_CONTENT_TYPES[file_format])
    response['Content-Disposition'] = content_disposition_header(True, filename)
    return response


def report_measurements_for(user, filters, columns):
    if not columns:
        return []
    available = Q()
    for field, _label in columns:
        available |= Q(**{f'{field}__isnull': False})
    measurements = user.body_measurements.filter(available, date__lte=timezone.localdate())
    if filters['date_from']:
        measurements = measurements.filter(date__gte=filters['date_from'])
    if filters['date_to']:
        measurements = measurements.filter(date__lte=filters['date_to'])
    return list(measurements)


@login_required
@require_safe
@never_cache
def history_export_view(request, file_format=ReportExport.FileFormat.PDF):
    params = request.GET.copy()
    params.setdefault('kind', 'intakes')
    if file_format == ReportExport.FileFormat.XLSX:
        params['layout'] = ReportExport.Layout.TABLE
    form = ReportFilterForm(params)
    if not form.is_valid():
        return HttpResponseBadRequest(_('Проверьте параметры поиска и периода.'))

    filters = form.cleaned_data
    filters['generated_at'] = timezone.now()
    kind = ReportExport.Kind(filters['kind'])
    kinds = (
        (ReportExport.Kind.INTAKES, ReportExport.Kind.ENTRIES)
        if kind == ReportExport.Kind.BOTH
        else (kind,)
    )
    sections = {
        section: history_records_for(request.user, {**filters, 'kind': section})
        for section in kinds
    }
    if ReportExport.Kind.ENTRIES in sections:
        sections[ReportExport.Kind.ENTRIES] = sections[ReportExport.Kind.ENTRIES].prefetch_related(
            'bowel_events'
        )
    columns = []
    if filters['include_weight']:
        columns.append(('weight_kg', _('Вес, кг')))
    if filters['include_height']:
        columns.append(('height_cm', _('Рост, см')))
    filters['measurement_columns'] = columns
    measurements = report_measurements_for(request.user, filters, columns)
    filters['measurements'] = measurements
    if file_format == ReportExport.FileFormat.XLSX:
        try:
            content = build_history_xlsx(request.user, sections, filters)
        except TooManyReportRows:
            return HttpResponseBadRequest(
                _('Для Excel слишком много строк. Выберите более короткий период.')
            )
    else:
        content = build_history_pdf(request.user, sections, filters)
    names = {
        ReportExport.Kind.INTAKES: _('записи приёмов'),
        ReportExport.Kind.ENTRIES: _('дневник самочувствия'),
        ReportExport.Kind.BOTH: _('приёмы и самочувствие'),
    }
    filename = f'{request.user.get_username()} - {names[kind]}.{file_format}'
    if request.method == 'GET':
        observations = []
        entries = sections.get(ReportExport.Kind.ENTRIES, ())
        if any(entry.has_sleep_observation for entry in entries):
            observations.append(ReportExport.Observation.SLEEP)
        if any(entry.bowel_absent or entry.bowel_events.all() for entry in entries):
            observations.append(ReportExport.Observation.BOWEL)
        if filters['include_weight'] and any(row.weight_kg is not None for row in measurements):
            observations.append(ReportExport.Observation.WEIGHT)
        if filters['include_height'] and any(row.height_cm is not None for row in measurements):
            observations.append(ReportExport.Observation.HEIGHT)
        with transaction.atomic():
            report = ReportExport.objects.create(
                owner=request.user,
                generated_at=filters['generated_at'],
                kind=filters['kind'],
                layout=filters['layout'],
                file_format=file_format,
                date_from=filters['date_from'],
                date_to=filters['date_to'],
                query=filters['q'],
                record_count=sum(len(records) for records in sections.values()),
                measurement_count=len(measurements),
                observations=observations,
            )
            ReportSnapshot.objects.create(report=report, filename=filename, content=content)
    return report_response(content, filename, file_format)


@login_required
@require_safe
@never_cache
def report_exports_view(request):
    reports = request.user.report_exports.annotate(
        has_snapshot=Exists(ReportSnapshot.objects.filter(report_id=OuterRef('pk')))
    )
    page = Paginator(reports, 20).get_page(request.GET.get('page'))
    return render(
        request,
        'history/exports.html',
        {
            'page_obj': page,
            'page_numbers': page.paginator.get_elided_page_range(page.number, on_each_side=1),
        },
    )


@login_required
@require_safe
@never_cache
def report_download_view(request, pk):
    snapshot = get_object_or_404(
        ReportSnapshot.objects.select_related('report'), report_id=pk, report__owner=request.user
    )
    return report_response(snapshot.content, snapshot.filename, snapshot.report.file_format)


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
@never_cache
def report_delete_view(request, pk):
    report = get_object_or_404(request.user.report_exports, pk=pk)
    if request.method == 'POST':
        report.delete()
        messages.success(request, _('Отчёт удалён.'))
        return redirect('report_exports')
    return render(request, 'history/confirm_delete_report.html', {'report': report})
