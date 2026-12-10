"""Скачивание отчёта по тем же фильтрам и правилам доступа, что и история."""

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseBadRequest
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .filter_forms import HistoryFilterForm
from .reports import build_history_pdf
from .selectors import history_records_for


@login_required
@require_safe
@never_cache
def history_pdf_view(request):
    params = request.GET.copy()
    params.setdefault('kind', 'intakes')
    form = HistoryFilterForm(params)
    if not form.is_valid():
        return HttpResponseBadRequest('Проверьте параметры поиска и периода.')

    filters = form.cleaned_data
    records = history_records_for(request.user, filters)
    content = build_history_pdf(request.user, records, filters)
    response = HttpResponse(content, content_type='application/pdf')
    response['Content-Disposition'] = (
        f'attachment; filename="mediary-history-{filters["kind"]}.pdf"'
    )
    return response
