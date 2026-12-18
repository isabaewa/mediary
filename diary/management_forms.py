"""Формы управления сайтом; личные формы не дают менять права аккаунта."""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .forms import CatalogSuggestionForm, HealthEntryForm, MedicationForm
from .models import MedicationIntake


class ManagedCatalogForm(CatalogSuggestionForm):
    class Meta(CatalogSuggestionForm.Meta):
        fields = [*CatalogSuggestionForm.Meta.fields, 'status']
        labels = {'status': _('Статус')}
        help_texts = {
            'source_url': _(
                'Перед публикацией сверьте название, форму и содержание вещества с источником.'
            ),
        }


class ManagedUserForm(forms.ModelForm):
    role = forms.ChoiceField(
        label=_('Роль'),
        choices=[('user', _('Пользователь')), ('admin', _('Администратор'))],
    )
    password1 = forms.CharField(
        label=_('Новый пароль'),
        required=False,
        strip=False,
        widget=forms.PasswordInput,
        help_text=_('При редактировании оставьте пустым, чтобы сохранить текущий пароль.'),
    )
    password2 = forms.CharField(
        label=_('Повторите пароль'),
        required=False,
        strip=False,
        widget=forms.PasswordInput,
    )

    class Meta:
        model = get_user_model()
        fields = ['username', 'first_name', 'last_name', 'email', 'is_active']
        labels = {'is_active': _('Аккаунт активен')}

    def __init__(self, *args, actor, **kwargs):
        self.actor = actor
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            if self.instance.is_staff and not self.instance.is_superuser:
                self.fields['role'].choices.append(('staff', _('Сотрудник с отдельными правами')))
            self.initial['role'] = (
                'admin'
                if self.instance.is_superuser
                else 'staff'
                if self.instance.is_staff
                else 'user'
            )
        else:
            self.fields['password1'].required = True
            self.fields['password2'].required = True
            self.initial['role'] = 'user'
        self.fields['is_active'].initial = True

    def clean(self):
        data = super().clean()
        password = data.get('password1')
        if password != data.get('password2'):
            self.add_error('password2', _('Пароли не совпадают.'))
        if password:
            # Проверяем пароль с новыми данными пользователя, включая логин.
            candidate = get_user_model()(
                username=data.get('username', ''),
                first_name=data.get('first_name', ''),
                last_name=data.get('last_name', ''),
                email=data.get('email', ''),
            )
            try:
                validate_password(password, candidate)
            except ValidationError as error:
                self.add_error('password1', error)
        if self.instance.pk == self.actor.pk:
            if not data.get('is_active'):
                self.add_error('is_active', _('Нельзя отключить собственный аккаунт.'))
            if data.get('role') != 'admin':
                self.add_error('role', _('Нельзя снять права администратора у себя.'))
        return data

    def save(self, commit=True):
        user = super().save(commit=False)
        role = self.cleaned_data['role']
        user.is_staff = role in ('admin', 'staff')
        user.is_superuser = role == 'admin'
        if self.cleaned_data.get('password1'):
            user.set_password(self.cleaned_data['password1'])
        if commit:
            user.save()
        return user


class ManagedMedicationForm(MedicationForm):
    class Meta(MedicationForm.Meta):
        fields = ['owner', *MedicationForm.Meta.fields]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['owner'].disabled = bool(self.instance.pk)
        self.fields['owner'].help_text = _('Владелец сохраняется при редактировании препарата.')


class ManagedHealthEntryForm(HealthEntryForm):
    class Meta(HealthEntryForm.Meta):
        fields = ['owner', *HealthEntryForm.Meta.fields]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['owner'].disabled = bool(self.instance.pk)


class ManagedIntakeForm(forms.ModelForm):
    class Meta:
        model = MedicationIntake
        fields = [
            'medication',
            'date',
            'slot',
            'scheduled_time',
            'is_extra',
            'taken',
            'taken_at',
            'reason',
        ]
        widgets = {
            'date': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'scheduled_time': forms.TimeInput(format='%H:%M', attrs={'type': 'time'}),
            'taken_at': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M',
                attrs={'type': 'datetime-local'},
            ),
            'reason': forms.Textarea(attrs={'rows': 3}),
        }
        help_texts = {
            'slot': _('Номер должен быть уникальным для препарата в пределах выбранного дня.'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['medication'].label_from_instance = (
            lambda medication: f'{medication.name} — {medication.owner.username}'
        )
        self.fields['medication'].queryset = self.fields['medication'].queryset.select_related(
            'owner'
        )
        self.fields['medication'].disabled = bool(self.instance.pk)
        self.fields['taken_at'].input_formats = ['%Y-%m-%dT%H:%M']

    def clean(self):
        data = super().clean()
        taken_at = data.get('taken_at')
        if taken_at:
            if taken_at > timezone.now():
                self.add_error('taken_at', _('Фактический приём не может быть в будущем.'))
            if not data.get('taken'):
                self.add_error(
                    'taken_at', _('Укажите статус «Выполнен» или очистите фактическое время.')
                )
            if data.get('date') and timezone.localtime(taken_at).date() != data['date']:
                self.add_error(
                    'taken_at', _('Дата фактического приёма должна совпадать с датой записи.')
                )
        return data
