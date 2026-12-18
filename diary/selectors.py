"""Чтение списков: сначала ограничение владельцем, затем поиск и фильтры."""

from collections import Counter
from datetime import timedelta

from django.db.models import Case, Count, F, IntegerField, Max, Q, Value, When
from django.db.models.functions import TruncDate
from django.utils import timezone

from .db_functions import UnicodeLower
from .models import HealthEntry, Medication, MedicationIntake


def recorded_dates(entries, intakes):
    """Даты дневника и фактически отмеченных приёмов в переданных выборках."""
    return (
        entries.order_by()
        .values_list('date', flat=True)
        .union(intakes.filter(taken=True).order_by().values_list('date', flat=True))
    )


def activity_by_date(user):
    """Посчитать сохранённые записи по датам наблюдений."""
    today = timezone.localdate()
    counts = Counter()
    for records in (
        user.health_entries.filter(date__lte=today),
        MedicationIntake.objects.filter(medication__owner=user, taken=True, date__lte=today),
        user.body_measurements.filter(date__lte=today),
    ):
        counts.update(dict(records.order_by().values_list('date').annotate(total=Count('pk'))))
    return counts


def activity_streak_for(user):
    """Использовать время действия пользователя, независимо от даты наблюдения."""
    now = timezone.now()
    today = timezone.localdate(now)
    diary_days = (
        user.health_entries.filter(recorded_at__lte=now)
        .order_by()
        .annotate(action_day=TruncDate('recorded_at'))
        .values_list('action_day', flat=True)
    )
    measurement_days = (
        user.body_measurements.filter(recorded_at__lte=now)
        .order_by()
        .annotate(action_day=TruncDate('recorded_at'))
        .values_list('action_day', flat=True)
    )
    intake_days = (
        MedicationIntake.objects.filter(
            medication__owner=user, taken=True, is_extra=False, marked_at__lte=now
        )
        .order_by()
        .annotate(action_day=TruncDate('marked_at'))
        .values_list('action_day', flat=True)
    )
    previous = None
    longest = current = 0
    for day in diary_days.union(measurement_days, intake_days).order_by('action_day'):
        current = current + 1 if previous and day - previous == timedelta(days=1) else 1
        longest = max(longest, current)
        previous = day
    if previous is None or today - previous > timedelta(days=1):
        current = 0
    return {'current': current, 'longest': longest, 'last_day': previous}


def scheduled_intake_stats(user, start, end):
    """Считать выполненные и уже наступившие плановые приёмы за период."""
    now = timezone.localtime()
    due = Q(date__lt=now.date()) | Q(scheduled_time__lte=now.time())
    summary = MedicationIntake.objects.filter(
        medication__owner=user,
        medication__as_needed=False,
        is_extra=False,
        date__range=(start, min(end, now.date())),
    ).aggregate(
        completed=Count('pk', filter=Q(taken=True)),
        missed=Count('pk', filter=Q(taken=False) & due),
        pending=Count('pk', filter=Q(taken=False) & ~due),
    )
    total = summary['completed'] + summary['missed']
    return {
        **summary,
        'total': total,
        'percent': round(100 * summary['completed'] / total) if total else None,
    }


def account_summary_for(user):
    """Сводка кабинета: только свои записи, без загрузки истории целиком."""
    today = timezone.localdate()
    medications = Medication.objects.filter(owner=user).aggregate(
        medication_count=Count('pk'),
        active_course_count=Count(
            'pk',
            filter=Q(
                as_needed=False,
                stopped_on__isnull=True,
                start_date__lte=today,
                end_date__gte=today,
            ),
        ),
    )
    entries = HealthEntry.objects.filter(owner=user).aggregate(
        entry_count=Count('pk'),
        last_entry_date=Max('date'),
    )
    taken_count = MedicationIntake.objects.filter(medication__owner=user, taken=True).count()
    return {**medications, **entries, 'taken_count': taken_count}


MEDICATION_ORDERING = {
    'status_first': ('_course_rank', '_name_lower', 'pk'),
    'name_asc': ('_name_lower', 'pk'),
    'name_desc': ('-_name_lower', '-pk'),
    'start_desc': (F('start_date').desc(nulls_last=True), '_name_lower', 'pk'),
    'start_asc': (F('start_date').asc(nulls_last=True), '_name_lower', 'pk'),
    'end_asc': (F('end_date').asc(nulls_last=True), '_name_lower', 'pk'),
}
HEALTH_ORDERING = {
    'date_desc': ('-date', '-pk'),
    'date_asc': ('date', 'pk'),
    'pain_desc': ('-pain_intensity', '-date', '-pk'),
    'pain_asc': ('pain_intensity', '-date', '-pk'),
}


def search_text(queryset, text, fields):
    """Буквальный поиск подстроки; ORM экранирует %, _ и параметры SQL."""
    if not text:
        return queryset
    condition = Q()
    aliases = {}
    for index, field in enumerate(fields):
        alias = f'_search_{index}'
        aliases[alias] = UnicodeLower(field)
        condition |= Q(**{f'{alias}__contains': text.lower()})
    return queryset.alias(**aliases).filter(condition)


def medications_for(user, filters):
    """filters — только cleaned_data успешно проверенной MedicationFilterForm."""
    records = Medication.objects.filter(owner=user).alias(_name_lower=UnicodeLower('name'))
    # Для поиска достаточно совпадения в одном из полей препарата.
    records = search_text(records, filters['q'], ['name', 'dosage', 'purpose', 'frequency'])
    # Тип препарата и состояние курса ограничивают одну и ту же выборку.
    section = filters['section']
    if section != 'all':
        records = records.filter(as_needed=section == 'occasional')
    today = timezone.localdate()
    status = filters['status']
    if status:
        records = records.filter(as_needed=False)
        if status == 'active':
            records = records.filter(
                start_date__lte=today, end_date__gte=today, stopped_on__isnull=True
            )
        elif status == 'upcoming':
            records = records.filter(start_date__gt=today, stopped_on__isnull=True)
        elif status == 'finished':
            records = records.filter(Q(end_date__lt=today) | Q(stopped_on__isnull=False))
    if filters['sort'] == 'status_first':
        records = records.annotate(
            _course_rank=Case(
                When(as_needed=True, then=Value(2)),
                When(Q(stopped_on__isnull=False) | Q(end_date__lt=today), then=Value(3)),
                When(start_date__gt=today, then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            )
        )
    # Набор SQL-полей задан в коде; строка из URL никогда не передаётся в order_by.
    return records.order_by(*MEDICATION_ORDERING[filters['sort']])


def health_entries_for(user, filters):
    """filters — cleaned_data HealthEntryFilterForm; границы диапазонов включительны."""
    records = HealthEntry.objects.filter(owner=user)
    records = search_text(records, filters['q'], ['symptoms', 'note'])
    # Каждый заполненный фильтр добавляет условие к результатам поиска.
    lookups = {
        'date_from': 'date__gte',
        'date_to': 'date__lte',
        'condition': 'condition',
        'mood': 'mood',
        'pain_min': 'pain_intensity__gte',
        'pain_max': 'pain_intensity__lte',
    }
    for key, lookup in lookups.items():
        value = filters.get(key)
        # Ноль — допустимая оценка боли, его нельзя проверять через if value.
        if value is not None and value != '':
            records = records.filter(**{lookup: value})
    return records.order_by(*HEALTH_ORDERING[filters['sort']])


def history_records_for(user, filters):
    """Ограничить историю владельцем и периодом до постраничного вывода."""
    if filters['kind'] == 'entries':
        records = HealthEntry.objects.filter(owner=user, date__lte=timezone.localdate())
        records = search_text(records, filters['q'], ['symptoms', 'note'])
        ordering = ('-date', '-pk')
    else:
        records = MedicationIntake.objects.filter(
            medication__owner=user, date__lte=timezone.localdate()
        ).select_related('medication')
        records = search_text(records, filters['q'], ['medication__name', 'reason'])
        ordering = ('-date', '-taken_at', '-scheduled_time', '-pk')
    if filters.get('date_from'):
        records = records.filter(date__gte=filters['date_from'])
    if filters.get('date_to'):
        records = records.filter(date__lte=filters['date_to'])
    return records.order_by(*ordering)
