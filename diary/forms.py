"""Серверная валидация ввода; проверки обязательны независимо от JavaScript."""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm, UserCreationForm
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .email_verification import is_email_confirmed
from .models import (
    BodyMeasurement,
    BowelEvent,
    CatalogMedication,
    DiaryPreferences,
    HealthEntry,
    Medication,
)
from .validators import DIARY_MIN_DATE, validate_diary_date


class MedicationForm(forms.ModelForm):
    """Количество приёмов обязательно, конкретное время — по желанию."""

    intake_mode = forms.ChoiceField(
        label=_('Режим приёма'),
        choices=[('regular', _('Курсом')), ('occasional', _('По необходимости'))],
        initial='regular',
        widget=forms.RadioSelect,
    )

    class Meta:
        model = Medication
        fields = [
            'name',
            'release_form',
            'strength',
            'purpose',
            'dosage',
            'frequency',
            'as_needed',
            'daily_doses',
            'start_date',
            'end_date',
        ]
        labels = {'dosage': _('Доза за один приём')}
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'release_form': forms.TextInput(attrs={'class': 'form-control'}),
            'strength': forms.TextInput(attrs={'class': 'form-control'}),
            'purpose': forms.TextInput(attrs={'class': 'form-control'}),
            'dosage': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': _('Например: 1 таблетка или 5 мл')}
            ),
            'frequency': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'daily_doses': forms.NumberInput(
                attrs={
                    'class': 'form-control',
                    'min': 1,
                    'max': 12,
                    'step': 1,
                    'inputmode': 'numeric',
                }
            ),
            'start_date': forms.DateInput(
                format='%Y-%m-%d', attrs={'type': 'date', 'class': 'form-control'}
            ),
            'end_date': forms.DateInput(
                format='%Y-%m-%d', attrs={'type': 'date', 'class': 'form-control'}
            ),
        }

    def __init__(self, *args, **kwargs):
        # Совместимость с прежними POST, где режим задавался только as_needed.
        if args and args[0] is not None and 'intake_mode' not in args[0]:
            data = args[0].copy()
            data['intake_mode'] = 'occasional' if data.get('as_needed') else 'regular'
            args = (data, *args[1:])
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields['intake_mode'].initial = (
                'occasional' if self.instance.as_needed else 'regular'
            )
        self.fields['daily_doses'].required = False
        self.fields['daily_doses'].min_value = 1
        self.fields['daily_doses'].max_value = 12
        self.fields['daily_doses'].widget.attrs.update({'min': 1, 'max': 12})
        times = self.instance.scheduled_times or []
        # Все 12 полей существуют и без JS; клиент лишь управляет видимостью слотов.
        for n in range(1, 13):
            self.fields[f'dose_time_{n}'] = forms.TimeField(
                required=False,
                label=(_('Приём %(value1)s') % {'value1': n}),
                initial=times[n - 1] if len(times) >= n else None,
                input_formats=['%H:%M'],
                widget=forms.TimeInput(
                    format='%H:%M', attrs={'type': 'time', 'class': 'form-control'}
                ),
            )

    @property
    def time_fields(self):
        return [self[f'dose_time_{n}'] for n in range(1, 13)]

    @property
    def has_scheduled_times(self):
        return any(
            self[f'dose_time_{n}'].value() or self[f'dose_time_{n}'].errors for n in range(1, 13)
        )

    def clean(self):
        data = super().clean()
        # Сервер повторно определяет режим: скрытым и отключённым полям доверять нельзя.
        data['as_needed'] = data.get('intake_mode') == 'occasional'
        if data['as_needed']:
            data['start_date'] = None
            data['end_date'] = None
            data['daily_doses'] = 1
            self.instance.scheduled_times = []
            return data
        for field in ['start_date', 'end_date', 'daily_doses']:
            if not data.get(field) and field not in self.errors:
                self.add_error(field, _('Заполните это поле для приёма курсом.'))
        count = data.get('daily_doses')
        if count and 1 <= count <= 12:
            times = [data.get(f'dose_time_{n}') for n in range(1, count + 1)]
            selected = [t for t in times if t is not None]
            if len(selected) != len(set(selected)):
                raise forms.ValidationError(_('Время приёмов не должно повторяться.'))
            self.instance.scheduled_times = [t.strftime('%H:%M') if t else None for t in times]
        return data


class CatalogSuggestionForm(forms.ModelForm):
    class Meta:
        model = CatalogMedication
        fields = ['name', 'release_form', 'strength', 'source_url']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'release_form': forms.TextInput(attrs={'class': 'form-control'}),
            'strength': forms.TextInput(attrs={'class': 'form-control'}),
            'source_url': forms.URLInput(attrs={'class': 'form-control'}),
        }


class MedicationStopForm(forms.Form):
    medications = forms.ModelMultipleChoiceField(queryset=Medication.objects.none())

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['medications'].queryset = Medication.objects.filter(owner=user, as_needed=False)


class DiaryPreferencesForm(forms.ModelForm):
    class Meta:
        model = DiaryPreferences
        fields = ['show_note', 'show_sleep', 'show_bowel']


class BowelEventForm(forms.ModelForm):
    recorded = forms.BooleanField(required=False, label=_('Сохранить событие без подробностей'))

    class Meta:
        model = BowelEvent
        fields = ['time', 'bristol_type', 'note']
        widgets = {
            'time': forms.TimeInput(
                format='%H:%M', attrs={'type': 'time', 'class': 'form-control'}
            ),
            'bristol_type': forms.RadioSelect,
            'note': forms.TextInput(attrs={'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial['recorded'] = bool(self.instance.pk)
        self.fields['bristol_type'].choices = [
            (1, _('Отдельные твёрдые комочки')),
            (2, _('Бугристая колбаска')),
            (3, _('Колбаска с трещинами')),
            (4, _('Гладкая мягкая колбаска')),
            (5, _('Мягкие кусочки с чёткими краями')),
            (6, _('Кашицеобразные кусочки с неровными краями')),
            (7, _('Водянистый, без твёрдых частиц')),
            ('', _('Не указано')),
        ]


BowelEventFormSet = forms.inlineformset_factory(
    HealthEntry, BowelEvent, form=BowelEventForm, extra=1
)


class HealthEntryForm(forms.ModelForm):
    """Форма для дневника самочувствия с валидацией оценки боли"""

    sleep_hours = forms.IntegerField(
        label=_('Часы сна'),
        required=False,
        min_value=0,
        max_value=24,
        widget=forms.NumberInput(attrs={'class': 'form-control'}),
    )
    sleep_minutes = forms.IntegerField(
        label=_('Минуты сна'),
        required=False,
        min_value=0,
        max_value=59,
        widget=forms.NumberInput(attrs={'class': 'form-control'}),
    )
    sleep_field_names = (
        'sleep_hours',
        'sleep_minutes',
        'sleep_quality',
        'sleep_bedtime',
        'sleep_wake_time',
    )

    @property
    def sleep_fields(self):
        return [self[name] for name in self.sleep_field_names if name in self.fields]

    mood = forms.ChoiceField(
        label=_('Настроение'),
        choices=[('', _('Выберите настроение'))]
        + [(v, _(v)) for v in ['Очень плохое', 'Плохое', 'Нормальное', 'Хорошее', 'Отличное']],
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    condition = forms.ChoiceField(
        label=_('Общее состояние'),
        choices=[('', _('Выберите состояние'))]
        + [(v, _(v)) for v in ['Плохое', 'Нормальное', 'Отличное']],
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    has_pain = forms.ChoiceField(
        label=_('Есть ли боль?'),
        choices=[('no', _('Нет')), ('yes', _('Да'))],
        initial='no',
        widget=forms.RadioSelect,
    )
    pain_intensity = forms.IntegerField(
        label=_('Интенсивность боли'),
        required=False,
        min_value=0,
        max_value=10,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 10}),
    )

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        preferences = getattr(self.user, 'diary_preferences', DiaryPreferences())
        if not preferences.show_note or (
            self.is_bound and self.add_prefix('note') not in self.data
        ):
            self.fields.pop('note')
        sleep_submitted = not self.is_bound or any(
            self.add_prefix(name) in self.data for name in self.sleep_field_names
        )
        if not preferences.show_sleep or not sleep_submitted:
            for name in self.sleep_field_names:
                self.fields.pop(name)
        elif self.instance.sleep_duration is not None:
            self.initial['sleep_hours'], self.initial['sleep_minutes'] = divmod(
                self.instance.sleep_duration, 60
            )
        self.bowel_formset = None
        if preferences.show_bowel:
            prefix = 'bowel_events'
            if not self.is_bound or f'{prefix}-TOTAL_FORMS' in self.data:
                self.bowel_formset = BowelEventFormSet(
                    self.data if self.is_bound else None, instance=self.instance, prefix=prefix
                )
        if self.bowel_formset is None:
            self.fields.pop('bowel_absent')
        pain = self.instance.pain_intensity or 0
        self.initial.setdefault('has_pain', 'yes' if pain > 0 else 'no')
        if not self.instance.pk:
            self.initial.setdefault('symptoms', _('Нет симптомов'))
        self.initial.setdefault('pain_intensity', pain)
        self.fields['date'].validators.append(validate_diary_date)
        self.fields['date'].widget.attrs.update(
            min=DIARY_MIN_DATE.isoformat(), max=timezone.localdate().isoformat()
        )

    class Meta:
        model = HealthEntry
        fields = [
            'date',
            'mood',
            'condition',
            'symptoms',
            'pain_intensity',
            'note',
            'sleep_quality',
            'sleep_bedtime',
            'sleep_wake_time',
            'bowel_absent',
        ]
        widgets = {
            'bowel_absent': forms.CheckboxInput(attrs={'role': 'switch'}),
            'sleep_quality': forms.Select(attrs={'class': 'form-select'}),
            'sleep_bedtime': forms.TimeInput(
                format='%H:%M', attrs={'type': 'time', 'class': 'form-control'}
            ),
            'sleep_wake_time': forms.TimeInput(
                format='%H:%M', attrs={'type': 'time', 'class': 'form-control'}
            ),
            'date': forms.DateInput(
                format='%Y-%m-%d', attrs={'type': 'date', 'class': 'form-control'}
            ),
            'mood': forms.Select(attrs={'class': 'form-select'}),
            'condition': forms.Select(attrs={'class': 'form-select'}),
            'symptoms': forms.Textarea(
                attrs={
                    'class': 'form-control',
                    'rows': 2,
                    'placeholder': _('Например: головная боль, насморк'),
                }
            ),
            'pain_intensity': forms.NumberInput(
                attrs={'class': 'form-control', 'min': 0, 'max': 10, 'placeholder': _('От 0 до 10')}
            ),
            'note': forms.Textarea(
                attrs={
                    'class': 'form-control',
                    'rows': 3,
                    'placeholder': _('Дополнительные заметки...'),
                }
            ),
        }

    def clean_date(self):
        value = self.cleaned_data['date']
        if (
            self.user
            and HealthEntry.objects.filter(owner=self.user, date=value)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError(_('Запись за эту дату уже существует.'))
        if value > timezone.localdate():
            raise forms.ValidationError(_('Самочувствие нельзя записать за будущий день.'))
        return value

    def clean(self):
        data = super().clean()
        if data.get('has_pain') == 'no':
            data['pain_intensity'] = 0
        elif data.get('has_pain') == 'yes':
            pain = data.get('pain_intensity')
            if pain is None or pain < 1:
                self.add_error(
                    'pain_intensity', _('При наличии боли выберите интенсивность от 1 до 10.')
                )
        if 'sleep_hours' in self.fields:
            hours, minutes = data.get('sleep_hours'), data.get('sleep_minutes')
            duration = (hours or 0) * 60 + (minutes or 0)
            if duration > 1440:
                self.add_error(
                    'sleep_minutes', _('Продолжительность сна не может превышать 24 часа.')
                )
            else:
                self.instance.sleep_duration = (
                    duration if hours is not None or minutes is not None else None
                )
        if self.bowel_formset is not None:
            if not self.bowel_formset.is_valid():
                self.add_error(None, _('Проверьте события стула.'))
            elif data.get('bowel_absent'):
                deleted_ids = [form.instance.pk for form in self.bowel_formset.deleted_forms]
                existing_events = (
                    self.instance.pk
                    and self.instance.bowel_events.exclude(pk__in=deleted_ids).exists()
                )
                new_events = any(
                    form.has_changed() and not form.cleaned_data.get('DELETE')
                    for form in self.bowel_formset.extra_forms
                )
                if existing_events or new_events:
                    self.add_error(
                        'bowel_absent',
                        _('Снимите отметку об отсутствии стула или удалите события.'),
                    )
        return data


class QuickIntakeForm(forms.Form):
    """Дополнительный приём: только свой препарат, новое название или прошедшее время."""

    reason = forms.CharField(
        max_length=300,
        required=False,
        label=_('Причина приёма'),
        widget=forms.TextInput(
            attrs={'class': 'form-control', 'placeholder': _('Например: поднялась температура')}
        ),
    )
    taken_at = forms.DateTimeField(
        required=False,
        label=_('Когда приняли?'),
        input_formats=['%Y-%m-%dT%H:%M'],
        widget=forms.DateTimeInput(
            format='%Y-%m-%dT%H:%M', attrs={'type': 'datetime-local', 'class': 'form-control'}
        ),
    )

    mode = forms.ChoiceField(
        choices=[('existing', _('Сохранённое')), ('new', _('Новое'))],
        initial='existing',
        widget=forms.HiddenInput,
    )
    medication = forms.ModelChoiceField(
        queryset=Medication.objects.none(),
        required=False,
        label=_('Какое лекарство?'),
        empty_label=_('Выберите лекарство'),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    name = forms.CharField(
        max_length=100,
        required=False,
        label=_('Название'),
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    dosage = forms.CharField(
        max_length=100,
        required=False,
        label=_('Доза за один приём'),
        widget=forms.TextInput(
            attrs={'class': 'form-control', 'placeholder': _('Например: 1 таблетка или 5 мл')}
        ),
    )

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        # ModelChoiceField отклоняет чужой id, даже если его подставили вручную в POST.
        self.fields['medication'].queryset = (
            Medication.objects.filter(owner=user).order_by('name')
            if user and user.is_authenticated
            else Medication.objects.none()
        )
        now = timezone.localtime().replace(second=0, microsecond=0)
        self.fields['taken_at'].initial = now
        self.fields['taken_at'].widget.attrs['max'] = now.strftime('%Y-%m-%dT%H:%M')

    def clean_taken_at(self):
        value = self.cleaned_data.get('taken_at') or timezone.now()
        if value > timezone.now():
            raise forms.ValidationError(_('Приём нельзя записать на будущее.'))
        return value

    def clean(self):
        data = super().clean()
        if data.get('mode') == 'new':
            for field in ['name', 'dosage']:
                if not data.get(field):
                    self.add_error(field, _('Заполните это поле.'))
        elif not data.get('medication'):
            self.add_error('medication', _('Выберите лекарство.'))
        return data


class SignUpForm(UserCreationForm):
    """Стандартные проверки логина и двух паролей Django."""


class SignInForm(AuthenticationForm):
    """Стандартная аутентификация с дополнительным выбором срока сессии."""

    remember_me = forms.BooleanField(required=False, label=_('Запомнить меня на 14 дней'))


class AccountPasswordResetForm(PasswordResetForm):
    def get_users(self, email):
        return (user for user in super().get_users(email) if is_email_confirmed(user))


class ProfileForm(forms.ModelForm):
    """Редактируем только разрешённые поля текущего аккаунта, без прав и пароля."""

    email = forms.EmailField(
        label=_('Электронная почта'),
        max_length=254,
        required=False,
        help_text=_('После подтверждения адрес можно использовать для восстановления пароля.'),
        widget=forms.EmailInput(attrs={'class': 'form-control', 'autocomplete': 'email'}),
    )

    class Meta:
        model = get_user_model()
        fields = ['first_name', 'last_name', 'username']
        labels = {
            'username': _('Логин'),
            'first_name': _('Имя'),
            'last_name': _('Фамилия'),
        }
        help_texts = {
            'username': _('Используется для входа в аккаунт.'),
            'first_name': '',
            'last_name': '',
        }
        widgets = {
            'username': forms.TextInput(
                attrs={'class': 'form-control', 'autocomplete': 'username'}
            ),
            'first_name': forms.TextInput(
                attrs={'class': 'form-control', 'autocomplete': 'given-name'}
            ),
            'last_name': forms.TextInput(
                attrs={'class': 'form-control', 'autocomplete': 'family-name'}
            ),
        }


class BodyMeasurementForm(forms.ModelForm):
    class Meta:
        model = BodyMeasurement
        fields = ['date', 'weight_kg', 'height_cm']
        widgets = {
            'date': forms.DateInput(
                format='%Y-%m-%d', attrs={'type': 'date', 'class': 'form-control'}
            ),
            'weight_kg': forms.NumberInput(attrs={'class': 'form-control'}),
            'height_cm': forms.NumberInput(attrs={'class': 'form-control'}),
        }

    def clean_date(self):
        value = self.cleaned_data['date']
        if value > timezone.localdate():
            raise forms.ValidationError(_('Дата измерения не может быть в будущем.'))
        return value

    def clean(self):
        data = super().clean()
        if not self.errors and data.get('weight_kg') is None and data.get('height_cm') is None:
            raise forms.ValidationError(_('Укажите вес или рост.'))
        return data
