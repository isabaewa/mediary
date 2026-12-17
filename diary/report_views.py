"""Скачивание отчёта по тем же фильтрам и правилам доступа, что и история."""

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseBadRequest
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .filter_forms import ReportFilterForm
from .reports import build_history_pdf
from .selectors import history_records_for


@login_required
@require_safe
@never_cache
def history_pdf_view(request):
    params = request.GET.copy()
    params.setdefault('kind', 'intakes')
    form = ReportFilterForm(params)
    if not form.is_valid():
        return HttpResponseBadRequest(_('Проверьте параметры поиска и периода.'))

    filters = form.cleaned_data
    records = history_records_for(request.user, filters)
    if filters['kind'] == 'entries':
        records = records.prefetch_related('bowel_events')
        measurements = request.user.body_measurements.filter(date__lte=timezone.localdate())
        if filters['date_from']:
            measurements = measurements.filter(date__gte=filters['date_from'])
        if filters['date_to']:
            measurements = measurements.filter(date__lte=filters['date_to'])
        filters['measurements'] = list(measurements)
    content = build_history_pdf(request.user, records, filters)
    response = HttpResponse(content, content_type='application/pdf')
    section = _('дневник самочувствия') if filters['kind'] == 'entries' else _('записи приёмов')
    filename = f'{request.user.get_username()} - {section}.pdf'
    response['Content-Disposition'] = content_disposition_header(True, filename)
    return response
