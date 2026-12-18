"""Личный кабинет, вход, регистрация и управление сессией Django Authentication."""

from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import (
    LoginView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetView,
)
from django.contrib.messages.views import SuccessMessageMixin
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .calendars import month_weeks, shift_day
from .email_verification import (
    deliver_verification,
    is_email_confirmed,
    issue_verification,
    valid_verification,
)
from .forms import (
    AccountPasswordResetForm,
    BodyMeasurementForm,
    DiaryPreferencesForm,
    ProfileForm,
    SignInForm,
    SignUpForm,
)
from .measurements import weight_trend
from .models import DiaryPreferences, EmailVerification
from .selectors import (
    account_summary_for,
    activity_by_date,
    activity_streak_for,
    scheduled_intake_stats,
)

EMAIL_CONFIRMATION_SESSION_KEY = 'email_confirmation_token'


def save_profile_email(user, verification, address):
    """Сохранить новый адрес как ожидающий подтверждения."""
    if address == (verification.pending_email or user.email):
        return None
    verification.clear_request()
    if not address:
        user.email = ''
        verification.confirmed_email = ''
    elif address != user.email:
        verification.pending_email = address
        if settings.ACCOUNT_EMAIL_ENABLED:
            return issue_verification(user, verification)
    verification.save()
    return None


def send_confirmation(request, delivery):
    path, destination = delivery
    if deliver_verification(request.user.pk, request.build_absolute_uri(path), destination):
        messages.success(request, _('Письмо для подтверждения адреса отправлено.'))
    else:
        messages.error(request, _('Не удалось отправить письмо. Попробуйте ещё раз.'))


@login_required
@never_cache
@require_http_methods(['GET', 'HEAD', 'POST'])
def profile_view(request):
    """Кабинет без id в URL: форма всегда привязана к request.user."""
    if request.method == 'POST':
        delivery = None
        with transaction.atomic():
            user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
            verification = getattr(user, 'email_verification', None) or EmailVerification(
                owner=user
            )
            form = ProfileForm(
                request.POST,
                instance=user,
                initial={'email': verification.pending_email or user.email},
            )
            if form.is_valid():
                user = form.save(commit=False)
                delivery = save_profile_email(user, verification, form.cleaned_data['email'])
                user.save(update_fields=[*ProfileForm.Meta.fields, 'email'])
        if not form.errors:
            messages.success(request, _('Данные профиля сохранены.'))
            if delivery:
                send_confirmation(request, delivery)
            return redirect('profile')
    else:
        verification = getattr(request.user, 'email_verification', None) or EmailVerification()
        form = ProfileForm(
            instance=request.user,
            initial={'email': verification.pending_email or request.user.email},
        )
    measurements = request.user.body_measurements.all()
    counts = activity_by_date(request.user)
    email_confirmed = is_email_confirmed(request.user)
    return render(
        request,
        'account/profile.html',
        {
            'form': form,
            'summary': account_summary_for(request.user),
            'email_to_confirm': verification.pending_email
            or ('' if email_confirmed else request.user.email),
            'email_confirmed': email_confirmed,
            'account_email_enabled': settings.ACCOUNT_EMAIL_ENABLED,
            'active_days': len(counts),
            'activity_records': counts.total(),
            'streak': activity_streak_for(request.user),
            'latest_weight': measurements.filter(weight_kg__isnull=False).first(),
            'latest_height': measurements.filter(height_cm__isnull=False).first(),
        },
    )


@login_required
@require_POST
def email_verification_send_view(request):
    if not settings.ACCOUNT_EMAIL_ENABLED:
        return redirect('profile')
    with transaction.atomic():
        user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
        verification = getattr(user, 'email_verification', None) or EmailVerification(owner=user)
        if not verification.pending_email:
            if not user.email or is_email_confirmed(user):
                return redirect('profile')
            verification.pending_email = user.email
        delivery = issue_verification(user, verification)
    send_confirmation(request, delivery)
    return redirect('profile')


@never_cache
@login_required
@require_safe
def email_confirmation_link_view(request, token):
    if not valid_verification(request.user, token):
        return render(request, 'account/email_confirm.html', {'validlink': False})
    if request.method == 'GET':
        request.session[EMAIL_CONFIRMATION_SESSION_KEY] = token
    response = redirect('email_confirm_submit')
    response['Referrer-Policy'] = 'no-referrer'
    return response


@never_cache
@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def email_confirm_view(request):
    token = request.session.get(EMAIL_CONFIRMATION_SESSION_KEY)
    if not token:
        return render(request, 'account/email_confirm.html', {'validlink': False})
    if request.method == 'POST':
        with transaction.atomic():
            user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
            verification = valid_verification(user, token)
            if verification:
                user.email = verification.pending_email
                user.save(update_fields=['email'])
                verification.confirmed_email = user.email
                verification.clear_request()
                verification.save()
        if verification:
            request.session.pop(EMAIL_CONFIRMATION_SESSION_KEY, None)
            messages.success(request, _('Адрес электронной почты подтверждён.'))
            return redirect('profile')
    else:
        verification = valid_verification(request.user, token)
    return render(request, 'account/email_confirm.html', {'validlink': bool(verification)})


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def diary_preferences_view(request):
    preferences = getattr(request.user, 'diary_preferences', None)
    form = DiaryPreferencesForm(
        request.POST if request.method == 'POST' else None, instance=preferences
    )
    if request.method == 'POST' and form.is_valid():
        DiaryPreferences.objects.update_or_create(owner=request.user, defaults=form.cleaned_data)
        messages.success(request, _('Настройки дневника сохранены.'))
        return redirect('diary_preferences')
    return render(request, 'account/diary_preferences.html', {'form': form})


@login_required
@never_cache
@require_http_methods(['GET', 'HEAD'])
def activity_view(request):
    today = timezone.localdate()
    current_month = today.replace(day=1)
    try:
        month = min(date.fromisoformat(request.GET.get('month', '') + '-01'), current_month)
    except ValueError:
        month = current_month
    weeks = month_weeks(month)
    last_day = max(day for day in weeks[-1] if day)
    previous_month = shift_day(month, -1)
    counts = activity_by_date(request.user)
    page = Paginator(sorted(counts.items(), reverse=True), 31).get_page(request.GET.get('page'))
    return render(
        request,
        'account/activity.html',
        {
            'activity_month': month,
            'scheduled_stats': scheduled_intake_stats(request.user, month, last_day),
            'activity_weeks': [
                [(day, counts[day]) if day else None for day in week] for week in weeks
            ],
            'previous_month': previous_month,
            'next_month': shift_day(last_day, 1) if month < current_month else None,
            'today': today,
            'active_days': len(counts),
            'activity_records': counts.total(),
            'streak': activity_streak_for(request.user),
            'page_obj': page,
            'page_numbers': page.paginator.get_elided_page_range(page.number, on_each_side=1),
        },
    )


@login_required
@never_cache
@require_http_methods(['GET', 'HEAD', 'POST'])
def measurements_view(request):
    form = BodyMeasurementForm(
        request.POST if request.method == 'POST' else None,
        initial={'date': timezone.localdate()},
    )
    if request.method == 'POST' and form.is_valid():
        measurement = form.save(commit=False)
        measurement.owner = request.user
        measurement.recorded_at = timezone.now()
        measurement.save()
        messages.success(request, _('Измерение сохранено.'))
        return redirect('measurements')
    page = Paginator(request.user.body_measurements.all(), 20).get_page(request.GET.get('page'))
    return render(
        request,
        'account/measurements.html',
        {
            'form': form,
            'weight_trend': weight_trend(
                request.user.body_measurements.filter(weight_kg__isnull=False)
            ),
            'page_obj': page,
            'page_numbers': page.paginator.get_elided_page_range(page.number, on_each_side=1),
        },
    )


class ProfilePasswordChangeView(SuccessMessageMixin, PasswordChangeView):
    """Стандартная смена пароля Django сохраняет текущую сессию."""

    template_name = 'registration/password_change.html'
    success_url = reverse_lazy('profile')
    success_message = _('Пароль изменён.')


class AccountPasswordResetView(PasswordResetView):
    email_template_name = 'registration/password_reset_email.txt'
    form_class = AccountPasswordResetForm

    def dispatch(self, request, *args, **kwargs):
        if not settings.ACCOUNT_EMAIL_ENABLED:
            return render(request, self.template_name, {'email_unavailable': True}, status=503)
        return super().dispatch(request, *args, **kwargs)


class AccountPasswordResetConfirmView(PasswordResetConfirmView):
    @transaction.atomic
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_user(self, uidb64):
        user = super().get_user(uidb64)
        if user and self.request.method == 'POST':
            user = get_user_model().objects.select_for_update().filter(pk=user.pk).first()
        if user and user.is_active and user.has_usable_password() and is_email_confirmed(user):
            return user
        return None


class SignInView(LoginView):
    """Восстановить флажок из cookie; срок входа задать только после аутентификации."""

    template_name = 'registration/login.html'
    authentication_form = SignInForm
    redirect_authenticated_user = True

    def get_initial(self):
        initial = super().get_initial()
        initial['remember_me'] = self.request.COOKIES.get('mediary_remember') == '1'
        return initial

    def form_valid(self, form):
        response = super().form_valid(form)  # Django выполняет вход и меняет идентификатор сессии.
        remember = form.cleaned_data['remember_me']
        self.request.session.set_expiry(14 * 24 * 60 * 60 if remember else 0)
        # Cookie хранит только флажок; она не подтверждает вход и не содержит учётных данных.
        response.set_cookie(
            'mediary_remember',
            '1' if remember else '0',
            max_age=30 * 24 * 60 * 60,
            httponly=True,
            samesite='Lax',
            secure=self.request.is_secure(),
        )
        response.delete_cookie('mediary_compact')
        return response


def signup_view(request):
    """Создать аккаунт через UserCreationForm и направить пользователя на вход."""
    if request.user.is_authenticated:
        return redirect('dashboard')
    form = SignUpForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        form.save()  # UserCreationForm сохраняет хеш, а не исходный пароль.
        messages.success(request, _('Аккаунт создан. Войдите с вашим логином и паролем.'))
        return redirect('login')
    return render(request, 'registration/signup.html', {'form': form})


@require_POST
def signout_view(request):
    """Завершить сессию только по POST, защищённому CSRF middleware."""
    logout(request)  # Удаляет состояние входа и данные текущей сессии.
    response = redirect('login')
    response.delete_cookie('mediary_compact')
    return response
