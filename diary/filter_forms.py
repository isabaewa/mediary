"""Валидация GET-параметров списков; произвольные имена полей в сортировку не попадают."""

from django import forms
from django.utils.translation import gettext_lazy as _

from .models import HealthEntry, ReportExport
from .validators import DIARY_MIN_DATE, validate_diary_date

MEDICATION_SECTIONS = [('all', _('Все')), ('courses', _('Курсы')), ('occasional', _('Без курса'))]
MEDICATION_SORTS = [
    ('status_first', _('Сначала активные')),
    ('name_asc', _('Название: А–Я')),
    ('name_desc', _('Название: Я–А')),
    ('start_desc', _('Начало курса: сначала новые')),
    ('start_asc', _('Начало курса: сначала старые')),
    ('end_asc', _('Окончание курса: ближайшие')),
]
HEALTH_SORTS = [
    ('date_desc', _('Дата: сначала новые')),
    ('date_asc', _('Дата: сначала старые')),
    ('pain_desc', _('Боль: сначала сильнее')),
    ('pain_asc', _('Боль: сначала слабее')),
]


class ListFilterForm(forms.Form):
    q = forms.CharField(
        label=_('Поиск'),
        required=False,
        max_length=200,
        widget=forms.TextInput(attrs={'type': 'search', 'placeholder': _('Введите текст')}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = (
                'form-select' if isinstance(field.widget, forms.Select) else 'form-control'
            )


class MedicationFilterForm(ListFilterForm):
    SCOPES = {
        'all': (_('Все препараты'), 'all', ''),
        'courses': (_('Все курсы'), 'courses', ''),
        'active': (_('Активные курсы'), 'courses', 'active'),
        'upcoming': (_('Будущие курсы'), 'courses', 'upcoming'),
        'finished': (_('Завершённые курсы'), 'courses', 'finished'),
        'occasional': (_('Без курса'), 'occasional', ''),
    }
    scope = forms.ChoiceField(
        label=_('Препараты'),
        required=False,
        choices=[(key, label) for key, (label, _, _) in SCOPES.items()],
    )
    section = forms.ChoiceField(choices=MEDICATION_SECTIONS, widget=forms.HiddenInput)
    status = forms.ChoiceField(
        required=False,
        choices=[
            ('', _('Любой статус')),
            ('active', _('Активный')),
            ('upcoming', _('Ещё не начался')),
            ('finished', _('Завершён')),
        ],
        widget=forms.HiddenInput,
    )
    sort = forms.ChoiceField(label=_('Сортировка'), choices=MEDICATION_SORTS)

    def __init__(self, data):
        data = data.copy()
        # Старые URL и сохранённый раздел продолжают открывать прежнюю выборку.
        scope = data.get('scope')
        if scope in self.SCOPES:
            scope_label, data['section'], data['status'] = self.SCOPES[scope]
        elif not scope:
            data['scope'] = data.get('status') or data.get('section', 'all')
        super().__init__(data)
        self.fields['q'].widget.attrs['placeholder'] = _('Название, дозировка, назначение')


class HealthEntryFilterForm(ListFilterForm):
    date_from = forms.DateField(
        label=_('С даты'),
        required=False,
        input_formats=['%Y-%m-%d'],
        validators=[validate_diary_date],
        widget=forms.DateInput(
            format='%Y-%m-%d', attrs={'type': 'date', 'min': DIARY_MIN_DATE.isoformat()}
        ),
    )
    date_to = forms.DateField(
        label=_('По дату'),
        required=False,
        input_formats=['%Y-%m-%d'],
        validators=[validate_diary_date],
        widget=forms.DateInput(
            format='%Y-%m-%d', attrs={'type': 'date', 'min': DIARY_MIN_DATE.isoformat()}
        ),
    )
    condition = forms.ChoiceField(
        label=_('Самочувствие'),
        required=False,
        choices=[('', _('Любое'))] + list(HealthEntry._meta.get_field('condition').choices),
    )
    mood = forms.ChoiceField(
        label=_('Настроение'),
        required=False,
        choices=[('', _('Любое'))] + list(HealthEntry._meta.get_field('mood').choices),
    )
    pain_min = forms.IntegerField(label=_('Боль от'), required=False, min_value=0, max_value=10)
    pain_max = forms.IntegerField(label=_('Боль до'), required=False, min_value=0, max_value=10)
    sort = forms.ChoiceField(label=_('Сортировка'), choices=HEALTH_SORTS)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['q'].widget.attrs['placeholder'] = _('Симптомы или заметка')

    def clean(self):
        data = super().clean()
        if data.get('date_from') and data.get('date_to') and data['date_from'] > data['date_to']:
            self.add_error('date_to', _('Конец периода не может быть раньше начала.'))
        low, high = data.get('pain_min'), data.get('pain_max')
        if low is not None and high is not None and low > high:
            self.add_error('pain_max', _('Верхняя граница боли не может быть меньше нижней.'))
        return data


class HistoryFilterForm(ListFilterForm):
    """Общий период и поиск для двух разделов личной истории."""

    kind = forms.ChoiceField(
        choices=[
            (kind, kind.label) for kind in (ReportExport.Kind.INTAKES, ReportExport.Kind.ENTRIES)
        ],
        widget=forms.HiddenInput,
    )
    date_from = forms.DateField(
        label=_('С даты'),
        required=False,
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
    )
    date_to = forms.DateField(
        label=_('По дату'),
        required=False,
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
    )

    def __init__(self, data):
        super().__init__(data)
        self.fields['q'].widget.attrs['placeholder'] = (
            _('Симптомы или заметка')
            if data.get('kind') == 'entries'
            else _('Препарат или причина приёма')
        )

    def clean(self):
        data = super().clean()
        if data.get('date_from') and data.get('date_to') and data['date_from'] > data['date_to']:
            self.add_error('date_to', _('Конец периода не может быть раньше начала.'))
        return data


class ReportFilterForm(HistoryFilterForm):
    kind = forms.ChoiceField(choices=ReportExport.Kind.choices)
    include_weight = forms.BooleanField(required=False)
    include_height = forms.BooleanField(required=False)
    layout = forms.ChoiceField(label=_('Оформление'), choices=ReportExport.Layout.choices)
    period = forms.ChoiceField(
        label=_('Период'),
        choices=[('filtered', _('Период по фильтрам')), ('all', _('За всё время'))],
    )

    def __init__(self, data):
        data = data.copy()
        if data.get('kind') == ReportExport.Kind.ENTRIES and not (
            'include_weight' in data or 'include_height' in data
        ):
            # Сохранить состав выгрузки по старым ссылкам без параметров измерений.
            data['include_weight'] = data['include_height'] = True
        data.setdefault('layout', ReportExport.Layout.DETAILED)
        data.setdefault('period', 'filtered')
        if data['period'] == 'all':
            data.pop('date_from', None)
            data.pop('date_to', None)
        super().__init__(data)
