"""Собственный интерфейс администратора с серверной проверкой разрешений."""

from functools import wraps

from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from .management_forms import (
    ManagedCatalogForm,
    ManagedHealthEntryForm,
    ManagedIntakeForm,
    ManagedMedicationForm,
    ManagedUserForm,
)
from .models import CatalogMedication, HealthEntry, Medication, MedicationIntake
from .selectors import search_text
from .services import sync_intakes

# Только перечисленные разделы и поля доступны через интерфейс управления.
SECTIONS = {
    'users': {
        'title': _('Пользователи'),
        'singular': _('Пользователь'),
        'model': get_user_model(),
        'form': ManagedUserForm,
        'search': ['username', 'first_name', 'last_name', 'email'],
        'columns': [_('Логин'), _('Имя'), _('Роль'), _('Статус')],
    },
    'medications': {
        'title': _('Препараты'),
        'singular': _('Препарат'),
        'model': Medication,
        'form': ManagedMedicationForm,
        'search': ['name', 'owner__username', 'purpose'],
        'columns': [_('Препарат'), _('Владелец'), _('Дозировка'), _('Статус')],
    },
    'catalog': {
        'title': _('Каталог препаратов'),
        'singular': _('Позиция каталога'),
        'model': CatalogMedication,
        'form': ManagedCatalogForm,
        'search': ['name', 'release_form', 'strength'],
        'columns': [
            _('Препарат'),
            _('Форма выпуска'),
            _('Содержание действующего вещества'),
            _('Статус'),
        ],
    },
    'intakes': {
        'title': _('Приёмы'),
        'singular': _('Приём'),
        'model': MedicationIntake,
        'form': ManagedIntakeForm,
        'search': ['medication__name', 'medication__owner__username', 'reason'],
        'columns': [_('Препарат'), _('Владелец'), _('Дата'), _('Статус')],
    },
    'entries': {
        'title': _('Дневник'),
        'singular': _('Запись самочувствия'),
        'model': HealthEntry,
        'form': ManagedHealthEntryForm,
        'search': ['owner__username', 'symptoms', 'note'],
        'columns': [_('Дата'), _('Владелец'), _('Состояние'), _('Боль')],
    },
}


def management_required(view):
    """Вход в раздел разрешён активному персоналу; права модели проверяются отдельно."""

    @login_required
    @never_cache
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_active or not request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapped


def allowed(user, section, action='view'):
    if section == 'users':
        return user.is_superuser
    model_name = SECTIONS[section]['model']._meta.model_name
    return user.has_perm(f'diary.{action}_{model_name}')


def section_for(user, section, action='view'):
    if section not in SECTIONS:
        raise Http404
    if not allowed(user, section, action):
        raise PermissionDenied
    return SECTIONS[section]


def navigation(user):
    return [
        {'key': key, 'title': info['title'], 'url': reverse('management:list', args=[key])}
        for key, info in SECTIONS.items()
        if allowed(user, key)
    ]


def record_cells(section, obj):
    if section == 'users':
        role = (
            _('Администратор')
            if obj.is_superuser
            else (_('Сотрудник') if obj.is_staff else _('Пользователь'))
        )
        return [
            obj.username,
            obj.get_full_name() or '—',
            role,
            _('Активен') if obj.is_active else _('Отключён'),
        ]
    if section == 'medications':
        return [obj.name, obj.owner.username, obj.dosage, obj.course_status]
    if section == 'catalog':
        return [obj.name, obj.release_form, obj.strength or '—', obj.get_status_display()]
    if section == 'entries':
        return [
            obj.date.strftime('%d.%m.%Y'),
            obj.owner.username,
            obj.get_condition_display(),
            f'{obj.pain_intensity}/10',
        ]
    status = _('Принято') if obj.taken else _('Пропущено') if obj.is_overdue else _('Ожидает')
    return [
        obj.medication.name,
        obj.medication.owner.username,
        obj.date.strftime('%d.%m.%Y'),
        status,
    ]


@management_required
@require_safe
def index(request):
    cards = []
    for key, info in SECTIONS.items():
        if allowed(request.user, key):
            cards.append(
                {
                    'title': info['title'],
                    'count': info['model'].objects.count(),
                    'url': reverse('management:list', args=[key]),
                }
            )
    return render(
        request,
        'management/index.html',
        {
            'cards': cards,
            'management_nav': navigation(request.user),
        },
    )


@management_required
@require_safe
def record_list(request, section):
    info = section_for(request.user, section)
    records = info['model'].objects.all().order_by('-pk')
    if section in ('medications', 'entries'):
        records = records.select_related('owner')
    elif section == 'intakes':
        records = records.select_related('medication', 'medication__owner')
    query = request.GET.get('q', '').strip()[:150]
    records = search_text(records, query, info['search'])
    page = Paginator(records, 20).get_page(request.GET.get('page'))
    rows = [{'object': obj, 'cells': record_cells(section, obj)} for obj in page]
    return render(
        request,
        'management/list.html',
        {
            'section': section,
            'info': info,
            'rows': rows,
            'query': query,
            'page_obj': page,
            'page_numbers': page.paginator.get_elided_page_range(page.number, on_each_side=1),
            'can_add': allowed(request.user, section, 'add'),
            'can_change': allowed(request.user, section, 'change'),
            'can_delete': allowed(request.user, section, 'delete'),
            'management_nav': navigation(request.user),
        },
    )


@management_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def record_edit(request, section, pk=None):
    info = section_for(request.user, section, 'change' if pk else 'add')
    instance = get_object_or_404(info['model'], pk=pk) if pk else None
    kwargs = {'instance': instance}
    if section == 'users':
        kwargs['actor'] = request.user
    form = info['form'](request.POST if request.method == 'POST' else None, **kwargs)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            obj = form.save()
            if section == 'medications':
                sync_intakes(obj)
        if section == 'users' and obj.pk == request.user.pk:
            update_session_auth_hash(request, obj)
        messages.success(request, _('Изменения сохранены.') if pk else _('Запись добавлена.'))
        return redirect('management:list', section=section)
    return render(
        request,
        'management/form.html',
        {
            'form': form,
            'section': section,
            'title': (_('Редактирование: %(value1)s') % {'value1': info['singular'].lower()})
            if pk
            else (_('Добавление: %(value1)s') % {'value1': info['singular'].lower()}),
            'management_nav': navigation(request.user),
        },
    )


@management_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def record_delete(request, section, pk):
    info = section_for(request.user, section, 'delete')
    obj = get_object_or_404(info['model'], pk=pk)
    self_delete = section == 'users' and obj.pk == request.user.pk
    related = []
    if section == 'users':
        related = [
            (_('Препараты: %(value1)s') % {'value1': obj.medications.count()}),
            (
                _('Приёмы: %(value1)s')
                % {'value1': MedicationIntake.objects.filter(medication__owner=obj).count()}
            ),
            (_('Записи самочувствия: %(value1)s') % {'value1': obj.health_entries.count()}),
        ]
    elif section == 'medications':
        related = [(_('Приёмы: %(value1)s') % {'value1': obj.intakes.count()})]
    if request.method == 'POST':
        if self_delete:
            messages.error(request, _('Нельзя удалить собственный аккаунт.'))
        else:
            with transaction.atomic():
                obj.delete()
            messages.success(request, _('Запись удалена.'))
        return redirect('management:list', section=section)
    return render(
        request,
        'management/delete.html',
        {
            'section': section,
            'object': obj,
            'related': related,
            'self_delete': self_delete,
            'management_nav': navigation(request.user),
        },
    )
