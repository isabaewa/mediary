"""HTTP-обработчики дневника: доступ к своим записям, проверка форм и ответы.

Проверки ввода находятся в forms.py, согласование расписания — в services.py.
JSON используется только для отметки планового приёма; остальные формы работают
через POST/redirect/GET и остаются доступны без асинхронных запросов.
"""

from datetime import date, datetime, time
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, DateField, IntegerField, Q, Value, When
from django.http import Http404, HttpResponseBadRequest, HttpResponseNotAllowed, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from django.views.decorators.vary import vary_on_headers

from .calendars import month_weeks, shift_day, week_containing
from .filter_forms import (
    HealthEntryFilterForm,
    HistoryFilterForm,
    MedicationFilterForm,
    ReportFilterForm,
)
from .forms import HealthEntryForm, MedicationForm, MedicationStopForm, QuickIntakeForm
from .models import CatalogMedication, HealthEntry, Medication, MedicationIntake
from .selectors import health_entries_for, history_records_for, medications_for, recorded_dates
from .services import record_extra_intake, stop_courses, sync_intakes
from .validators import DIARY_MIN_DATE


# Главная и отметки приёмов
def dashboard_calendar(user, selected_date, expanded):
    month = selected_date.replace(day=1)
    weeks = month_weeks(month) if expanded else [week_containing(selected_date)]
    first_day = next(day for day in weeks[0] if day)
    last_day = max(day for day in weeks[-1] if day)
    dates = set(
        recorded_dates(
            HealthEntry.objects.filter(owner=user, date__range=(first_day, last_day)),
            MedicationIntake.objects.filter(
                medication__owner=user, date__range=(first_day, last_day)
            ),
        )
    )
    previous = shift_day(month, -1) if expanded else shift_day(selected_date, -7)
    return {
        'month': month,
        'expanded': expanded,
        'first_day': first_day,
        'last_day': last_day,
        'previous': previous.replace(day=1) if expanded and previous else previous,
        'next': shift_day(last_day, 1) if expanded else shift_day(selected_date, 7),
        'weeks': [[(day, day in dates) if day else None for day in week] for week in weeks],
    }


@login_required
def dashboard_view(request):
    """Показать дневник и расписание выбранного дня."""
    today = timezone.localdate()
    try:
        selected_date = date.fromisoformat(request.GET.get('date', ''))
    except ValueError:
        try:
            month = date.fromisoformat(request.GET.get('month', '') + '-01')
        except ValueError:
            month = today.replace(day=1)
        selected_date = today if month == today.replace(day=1) else month
    can_mark = selected_date <= today
    calendar_view = request.GET.get('view')
    if calendar_view in ('week', 'month'):
        if request.session.get('dashboard_calendar_view') != calendar_view:
            request.session['dashboard_calendar_view'] = calendar_view
    elif 'month' in request.GET:
        calendar_view = 'month'
    else:
        calendar_view = request.session.get('dashboard_calendar_view', 'week')
    expanded = calendar_view == 'month'
    selected_entry = (
        HealthEntry.objects.filter(owner=request.user, date=selected_date).first()
        if can_mark
        else None
    )
    intakes = MedicationIntake.objects.filter(
        medication__owner=request.user, date=selected_date
    ).select_related('medication')
    planned = list(
        intakes.filter(
            is_extra=False,
            medication__as_needed=False,
            medication__start_date__lte=selected_date,
            medication__end_date__gte=selected_date,
        )
        .filter(
            Q(medication__stopped_on__isnull=True) | Q(medication__stopped_on__gt=selected_date)
        )
        .order_by('medication_id', 'slot')
    )
    for intake in planned:
        intake.scheduled_at = (
            timezone.make_aware(datetime.combine(intake.date, intake.scheduled_time))
            if intake.scheduled_time
            else None
        )
    other_taken = (
        intakes.filter(taken=True).exclude(pk__in=[intake.pk for intake in planned])
        if can_mark
        else intakes.none()
    )
    taken_count = sum(intake.taken for intake in planned) if can_mark else 0
    context = {
        'today': today,
        'calendar': dashboard_calendar(request.user, selected_date, expanded),
        'selected_date': selected_date,
        'selected_entry': selected_entry,
        'can_add_entry': DIARY_MIN_DATE <= selected_date <= today,
        'can_mark': can_mark,
        'has_other_record': bool(selected_entry) or bool(other_taken),
        'other_taken_intakes': other_taken,
        'planned_intakes': planned,
        'total_intakes': len(planned),
        'taken_intakes': taken_count,
        'intake_progress': round(taken_count * 100 / len(planned)) if planned else 0,
    }
    if selected_date == today:
        context.update(
            quick_form=QuickIntakeForm(user=request.user),
            quick_medications_data=list(
                Medication.objects.filter(owner=request.user).values('id', 'dosage')
            ),
        )
    return render(request, 'dashboard.html', context)


@login_required
def quick_intake_view(request):
    """Записать дополнительный приём, при необходимости создав препарат."""
    form = QuickIntakeForm(request.POST if request.method == 'POST' else None, user=request.user)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        new_medication = (
            {'name': data['name'], 'dosage': data['dosage']} if data['mode'] == 'new' else None
        )
        try:
            intake = record_extra_intake(
                owner=request.user,
                medication_id=data['medication'].pk if new_medication is None else None,
                new_medication=new_medication,
                taken_at=data['taken_at'],
                reason=data['reason'],
            )
        except Medication.DoesNotExist as error:
            # Препарат мог быть удалён в другой вкладке после проверки формы.
            raise Http404(_('Препарат не найден.')) from error
        messages.success(
            request, (_('Приём записан: %(value1)s') % {'value1': intake.medication.name})
        )
        return redirect('dashboard')
    return render(
        request,
        'quick_intake.html',
        {
            'quick_form': form,
            'quick_medications_data': list(
                Medication.objects.filter(owner=request.user).values('id', 'dosage')
            ),
        },
    )


@require_POST
@login_required
def record_as_needed_view(request, pk):
    """Записать приём существующего препарата «По необходимости» текущим временем."""
    try:
        intake = record_extra_intake(
            owner=request.user,
            medication_id=pk,
            as_needed_only=True,
        )
    except Medication.DoesNotExist as error:
        raise Http404(_('Препарат не найден.')) from error
    messages.success(request, (_('Приём записан: %(value1)s') % {'value1': intake.medication.name}))
    return redirect('dashboard')


@require_POST
@login_required
def toggle_intake_status_view(request, pk):
    """Сохранить статус своего приёма и вернуть JSON либо обычный redirect.

    taken=true/false задаёт желаемое состояние: повтор такого запроса не меняет
    время уже отмеченного приёма. Без taken обычная HTML-форма переключает статус.
    """
    desired = request.POST.get('taken')
    if desired is not None and desired not in ('true', 'false'):
        return JsonResponse({'error': _('Некорректный статус приёма.')}, status=400)
    with transaction.atomic():
        intake = get_object_or_404(
            MedicationIntake.objects.select_for_update(), pk=pk, medication__owner=request.user
        )
        if intake.date > timezone.localdate():
            return JsonResponse(
                {'error': _('Будущий приём можно отметить в день приёма.')}, status=409
            )
        if (
            not intake.is_extra
            and intake.medication.stopped_on
            and intake.date >= intake.medication.stopped_on
        ):
            return JsonResponse({'error': _('Этот курс уже завершён.')}, status=409)
        # Явный статус защищает повторные запросы от двойного переключения.
        taken = desired == 'true' if desired is not None else not intake.taken
        if taken != intake.taken:
            intake.taken = taken
            intake.taken_at = timezone.now() if taken else None
            intake.marked_at = (
                intake.taken_at if not intake.is_extra and not intake.medication.as_needed else None
            )
            fields = ['taken', 'taken_at', 'marked_at']
            if not taken:
                # Курс мог измениться: восстановить актуальное время без конфликта истории.
                times = intake.medication.scheduled_times
                value = times[intake.slot - 1] if len(times) >= intake.slot else None
                scheduled = time.fromisoformat(value) if value else None
                if (
                    scheduled
                    and intake.medication.intakes.filter(date=intake.date, scheduled_time=scheduled)
                    .exclude(pk=intake.pk)
                    .exists()
                ):
                    scheduled = None
                intake.scheduled_time = scheduled
                fields.append('scheduled_time')
            intake.save(update_fields=fields)
    # Один маршрут поддерживает fetch и обычный POST без JavaScript.
    if 'application/json' in request.headers.get('Accept', ''):
        actual = timezone.localtime(intake.taken_at) if intake.taken_at else None
        time_format = '%d.%m.%Y %H:%M' if actual and actual.date() != intake.date else '%H:%M'
        return JsonResponse(
            {'taken': intake.taken, 'taken_at': actual.strftime(time_format) if actual else None}
        )
    if intake.taken:
        messages.success(
            request, (_('✓ Вы приняли лекарство: %(value1)s') % {'value1': intake.medication.name})
        )
    else:
        messages.info(
            request, (_('Отметка о приёме %(value1)s снята.') % {'value1': intake.medication.name})
        )
    if request.POST.get('calendar_date') == intake.date.isoformat():
        query = {'date': intake.date.isoformat()}
        calendar_view = request.POST.get('calendar_view')
        if calendar_view in ('week', 'month'):
            query['view'] = calendar_view
        return redirect(reverse('dashboard', query=query))
    return redirect('dashboard')


# Препараты: список и операции с курсами
@login_required
def medication_list_view(request):
    """Показать свои препараты: GET-поиск, фильтры, стабильный порядок и страницы."""
    section = request.session.get('medication_section', 'all')
    if section not in ('all', 'courses', 'occasional'):
        section = 'all'
    params = request.GET.copy()
    # При переходе из меню восстанавливаем настройки списка, но не поисковый текст.
    if not params:
        saved = request.session.get('medication_filters', {})
        if isinstance(saved, dict):
            for key in ('scope', 'sort'):
                if key in saved:
                    params[key] = saved[key]
    params.setdefault('section', section)
    params.setdefault('sort', 'status_first')
    form = MedicationFilterForm(params)
    records = Medication.objects.filter(owner=request.user)
    total = records.count()
    if form.is_valid():
        records = medications_for(request.user, form.cleaned_data)
        if request.GET:
            request.session['medication_filters'] = {
                'scope': form.cleaned_data['scope'] or 'all',
                'sort': form.cleaned_data['sort'],
            }
    else:
        # Невалидный URL показывает ошибки, а не расширяет выборку до всех записей.
        records = records.none()
    # Разбиваем на страницы уже отфильтрованный и отсортированный список.
    page = Paginator(records, 20).get_page(request.GET.get('page'))
    grouped_by_status = not form.errors and form.cleaned_data['sort'] == 'status_first'
    if grouped_by_status:
        groups = {
            0: _('Активные курсы'),
            1: _('Будущие курсы'),
            2: _('Без курса'),
            3: _('Завершённые курсы'),
        }
        for medication in page:
            medication.list_group = groups[medication._course_rank]
            medication.list_group_id = medication._course_rank
    return render(
        request,
        'medications/list.html',
        {
            'medications': page,
            'can_stop_courses': any(med.is_active_course for med in page),
            'grouped_by_status': grouped_by_status,
            'page_numbers': page.paginator.get_elided_page_range(page.number, on_each_side=1),
            'page_obj': page,
            'filter_form': form,
            'total_records': total,
            'reset_url': reverse('medication_list') + '?scope=all&sort=status_first',
        },
    )


@login_required
@require_POST
def medication_stop_view(request):
    """Проверить выбранные препараты и передать завершение курсов сервису."""
    form = MedicationStopForm(request.POST, user=request.user)
    if not form.is_valid():
        return HttpResponseBadRequest(_('Выберите свои активные курсы для завершения.'))
    count = stop_courses(
        owner=request.user,
        medication_ids=form.cleaned_data['medications'].values_list('pk', flat=True),
    )
    if count:
        messages.success(
            request,
            (_('Завершено курсов: %(value1)s. История приёмов сохранена.') % {'value1': count}),
        )
    else:
        messages.info(request, _('Выбранные курсы уже не активны.'))
    url = reverse('medication_list')
    query = request.GET.urlencode()
    return redirect(f'{url}?{query}' if query else url)


@require_POST
@login_required
def medication_section_view(request):
    """Сохранить только допустимое значение раздела в сессии."""
    section = request.POST.get('section')
    if section not in ('all', 'courses', 'occasional'):
        return HttpResponseBadRequest(_('Неизвестный раздел.'))
    request.session['medication_section'] = section
    request.session.pop('medication_filters', None)
    # Переключение сохранённого раздела не сбрасывает поиск и сортировку.
    params = {key: request.POST[key] for key in ('q', 'status', 'sort') if request.POST.get(key)}
    if params:
        params['section'] = section
        return redirect(reverse('medication_list') + '?' + urlencode(params))
    return redirect('medication_list')


@login_required
def medication_detail_view(request, pk):
    """Показать препарат владельца и постраничную историю его приёмов."""
    medication = get_object_or_404(Medication, pk=pk, owner=request.user)
    today = timezone.localdate()
    # Прошлые записи идут от новых к старым, будущий план — от ближайших дат.
    intakes = medication.intakes.annotate(
        future_group=Case(
            When(date__lte=today, then=Value(0)), default=Value(1), output_field=IntegerField()
        ),
        history_date=Case(
            When(date__lte=today, then='date'), default=Value(None), output_field=DateField()
        ),
    ).order_by('future_group', '-history_date', 'date', '-slot')
    page = Paginator(intakes, 20).get_page(request.GET.get('page'))
    return render(
        request,
        'medications/detail.html',
        {'medication': medication, 'intakes': page, 'intake_page': page},
    )


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def medication_create_view(request, repeat_pk=None):
    """Добавление лекарства"""
    source = None
    if repeat_pk is not None:
        source = get_object_or_404(Medication, pk=repeat_pk, owner=request.user)
        if not source.can_repeat_course:
            raise Http404
    if request.method == 'POST':
        form = MedicationForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                medication = form.save(commit=False)
                medication.owner = request.user
                medication.save()
                sync_intakes(medication)
            messages.success(
                request, (_('Препарат «%(value1)s» добавлен!') % {'value1': medication.name})
            )
            return redirect('medication_list')
    else:
        initial = {'start_date': timezone.localdate().isoformat()}
        if source:
            for field in (
                'name',
                'release_form',
                'strength',
                'purpose',
                'dosage',
                'frequency',
                'daily_doses',
            ):
                initial[field] = getattr(source, field)
            initial.update(
                {f'dose_time_{n}': value for n, value in enumerate(source.scheduled_times, 1)}
            )
        elif (
            (item_id := request.GET.get('catalog', '')).isascii()
            and item_id.isdecimal()
            and len(item_id) <= 18
        ):
            item = CatalogMedication.objects.filter(
                pk=int(item_id), status=CatalogMedication.Status.PUBLISHED
            ).first()
            if item:
                initial.update(
                    name=item.name, release_form=item.release_form, strength=item.strength
                )
        elif name := request.GET.get('name', '').strip():
            initial['name'] = name[:100]
        form = MedicationForm(initial=initial)
    return render(
        request,
        'form.html',
        {
            'form': form,
            'form_kind': 'medication',
            'title': _('Новый курс') if source else _('Добавление препарата'),
            'show_catalog': not source,
        },
    )


@login_required
@transaction.atomic
def medication_update_view(request, pk):
    """Обновить свой препарат и пересчитать только невыполненный план."""
    medication = get_object_or_404(
        Medication.objects.select_for_update(), pk=pk, owner=request.user
    )
    if request.method == 'POST':
        form = MedicationForm(request.POST, instance=medication)
        if form.is_valid():
            with transaction.atomic():
                medication = form.save(commit=False)
                medication.owner = request.user
                medication.save()
                sync_intakes(medication)
            messages.success(request, _('Препарат успешно обновлен.'))
            return redirect('medication_list')
    else:
        form = MedicationForm(instance=medication)
    return render(
        request,
        'form.html',
        {
            'form': form,
            'form_kind': 'medication',
            'title': _('Редактирование препарата'),
        },
    )


@login_required
def medication_delete_view(request, pk):
    """Показать подтверждение; удалить свой препарат только после POST."""
    medication = get_object_or_404(Medication, pk=pk, owner=request.user)
    if request.method == 'POST':
        name = medication.name
        medication.delete()
        messages.success(request, (_('Препарат «%(value1)s» удален.') % {'value1': name}))
        return redirect('medication_list')
    return render(request, 'medications/confirm_delete.html', {'medication': medication})


# Дневник самочувствия
def diary_search_excerpt(entry, query):
    """Вернуть один фрагмент вокруг первого совпадения."""
    for label, value in ((_('Симптомы'), entry.symptoms), (_('Заметка'), entry.note)):
        if not value:
            continue
        start = value.lower().find(query.lower())
        if start < 0:
            continue
        end = start + len(query)
        left = max(0, start - 24)
        right = min(len(value), end + 24)
        return {
            'label': label,
            'before': ('…' if left else '') + value[left:start],
            'match': value[start:end],
            'after': value[end:right] + ('…' if right < len(value) else ''),
        }
    return None


@login_required
@never_cache
@require_safe
@vary_on_headers('X-Diary-Fragment')
def diary_list_view(request):
    """Отобразить личный дневник с поиском, диапазонами и сортировкой."""
    params = request.GET.copy()
    if params.get('reset_dates') == '1':
        for key in ('reset_dates', 'date_from', 'date_to', 'page'):
            params.pop(key, None)
        url = reverse('diary_list')
        query = params.urlencode()
        return redirect(f'{url}?{query}' if query else url)
    params.setdefault('sort', 'date_desc')
    form = HealthEntryFilterForm(params)
    records = HealthEntry.objects.filter(owner=request.user)
    total = records.count()
    records = (
        health_entries_for(request.user, form.cleaned_data) if form.is_valid() else records.none()
    )
    page = Paginator(records, 20).get_page(request.GET.get('page'))
    query = form.cleaned_data.get('q') if not form.errors else ''
    if query:
        for entry in page:
            entry.search_excerpt = diary_search_excerpt(entry, query)
    template = (
        'diary/list_fragment.html'
        if request.headers.get('X-Diary-Fragment') == '1'
        else 'diary/list.html'
    )
    return render(
        request,
        template,
        {
            'entries': page,
            'page_numbers': page.paginator.get_elided_page_range(page.number, on_each_side=1),
            'page_obj': page,
            'filter_form': form,
            'total_records': total,
            'reset_url': reverse('diary_list'),
            'filters_active': params['sort'] != 'date_desc'
            or any(
                params.get(key)
                for key in ('date_from', 'date_to', 'condition', 'mood', 'pain_min', 'pain_max')
            ),
        },
    )


@login_required
@never_cache
def diary_detail_view(request, pk):
    """Показать запись владельца; чужой идентификатор возвращает 404."""
    entry = get_object_or_404(HealthEntry, pk=pk, owner=request.user)
    if request.method not in ('GET', 'HEAD'):
        return HttpResponseNotAllowed(['GET', 'HEAD'])
    return render(request, 'diary/detail.html', {'entry': entry})


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def diary_create_view(request):
    """Создать запись, при переходе из календаря предложить выбранный день."""
    today = timezone.localdate()
    try:
        selected_date = date.fromisoformat(request.GET.get('date', ''))
    except ValueError:
        selected_date = None
    from_calendar = selected_date is not None and DIARY_MIN_DATE <= selected_date <= today
    if request.method == 'POST':
        form = HealthEntryForm(request.POST, user=request.user)
        if form.is_valid():
            entry = form.save(commit=False)
            entry.owner = request.user
            entry.recorded_at = timezone.now()
            with transaction.atomic():
                entry.save()
                if form.bowel_formset is not None:
                    form.bowel_formset.save()
            messages.success(request, _('Запись в дневнике сохранена!'))
            if from_calendar:
                return redirect(reverse('dashboard', query={'date': entry.date.isoformat()}))
            return redirect('dashboard')
    else:
        form = HealthEntryForm(
            initial={'date': selected_date if from_calendar else today}, user=request.user
        )
    return render(
        request,
        'form.html',
        {
            'form': form,
            'form_kind': 'health',
            'cancel_url': reverse('dashboard', query={'date': selected_date.isoformat()})
            if from_calendar
            else None,
            'title': _('Новая запись самочувствия'),
        },
    )


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
@transaction.atomic
def diary_update_view(request, pk):
    """Обновить свою запись с проверкой даты и значений через форму."""
    entries = HealthEntry.objects.all()
    if request.method == 'POST':
        entries = entries.select_for_update()
    entry = get_object_or_404(entries, pk=pk, owner=request.user)
    if request.method == 'POST':
        form = HealthEntryForm(request.POST, instance=entry, user=request.user)
        if form.is_valid():
            form.save()
            if form.bowel_formset is not None:
                form.bowel_formset.save()
            messages.success(request, _('Изменения сохранены.'))
            return redirect('dashboard')
    else:
        form = HealthEntryForm(instance=entry, user=request.user)
    return render(
        request,
        'form.html',
        {
            'form': form,
            'form_kind': 'health',
            'title': _('Редактирование записи'),
        },
    )


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def diary_delete_view(request, pk):
    """Показать подтверждение; удалить свою запись только после POST."""
    entry = get_object_or_404(HealthEntry, pk=pk, owner=request.user)
    if request.method == 'POST':
        entry.delete()
        messages.success(request, _('Запись удалена.'))
        return redirect('dashboard')
    return render(request, 'diary/confirm_delete.html', {'entry': entry})


# Общая история
@login_required
@require_safe
@never_cache
@vary_on_headers('X-History-Fragment')
def history_view(request):
    """Личная история: проверенные фильтры, страницы и HTML-фрагмент для Fetch."""
    params = request.GET.copy()
    params.setdefault('kind', 'intakes')
    form = HistoryFilterForm(params)
    valid = form.is_valid()
    kind = form.cleaned_data.get('kind', 'intakes')
    if valid:
        records = history_records_for(request.user, form.cleaned_data)
    else:
        records = (
            HealthEntry.objects.none() if kind == 'entries' else MedicationIntake.objects.none()
        )
    page = Paginator(records, 20).get_page(params.get('page'))
    tabs = {}
    for name in ('intakes', 'entries'):
        tab_params = params.copy()
        tab_params['kind'] = name
        tab_params.pop('page', None)
        tabs[name] = reverse('history') + '?' + tab_params.urlencode()
    export_params = params.copy()
    export_params.pop('page', None)
    export_query = export_params.urlencode()
    context = {
        'filter_form': form,
        'kind': kind,
        'history_tabs': tabs,
        'export_url': reverse('history_pdf') + '?' + export_query,
        'xlsx_export_url': reverse('history_xlsx') + '?' + export_query,
        'export_form': ReportFilterForm(form.cleaned_data) if valid else None,
        'page_obj': page,
        'page_numbers': page.paginator.get_elided_page_range(page.number, on_each_side=1),
        'reset_url': reverse('history') + '?' + urlencode({'kind': kind}),
        'all_intakes': page.object_list if kind == 'intakes' else MedicationIntake.objects.none(),
        'all_entries': page.object_list if kind == 'entries' else HealthEntry.objects.none(),
    }
    template = (
        'history/list_fragment.html'
        if request.headers.get('X-History-Fragment') == '1'
        else 'history.html'
    )
    return render(request, template, context)
