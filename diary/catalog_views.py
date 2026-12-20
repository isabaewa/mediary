"""Поиск опубликованных позиций и личные предложения в справочник."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe
from django.views.decorators.vary import vary_on_headers

from .forms import CatalogSuggestionForm
from .models import CatalogMedication
from .selectors import search_text


@login_required
@never_cache
@require_safe
@vary_on_headers('Accept')
def catalog_list_view(request):
    query = request.GET.get('q', '').strip()[:100]
    items = search_text(
        CatalogMedication.objects.filter(status=CatalogMedication.Status.PUBLISHED),
        query,
        ['name', 'release_form', 'strength'],
    )
    if 'application/json' in request.headers.get('Accept', ''):
        results = (
            [] if len(query) < 2 else list(items.values('name', 'release_form', 'strength')[:8])
        )
        return JsonResponse({'results': results})
    page = Paginator(items, 20).get_page(request.GET.get('page'))
    return render(
        request,
        'medications/catalog.html',
        {
            'query': query,
            'personal_url': reverse('medication_create', query={'name': query})
            if query
            else reverse('medication_create'),
            'page_obj': page,
            'page_numbers': page.paginator.get_elided_page_range(page.number, on_each_side=1),
        },
    )


@login_required
@never_cache
@require_http_methods(['GET', 'HEAD', 'POST'])
def catalog_suggest_view(request):
    form = CatalogSuggestionForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        suggestion = form.save(commit=False)
        suggestion.submitted_by = request.user
        suggestion.save()
        messages.success(request, _('Предложение отправлено на проверку.'))
        return redirect('catalog_suggest')
    page = Paginator(request.user.catalog_suggestions.order_by('-pk'), 20).get_page(
        request.GET.get('page')
    )
    return render(
        request,
        'medications/catalog_suggest.html',
        {
            'form': form,
            'page_obj': page,
            'page_numbers': page.paginator.get_elided_page_range(page.number, on_each_side=1),
        },
    )
