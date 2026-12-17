"""Личный кабинет, вход, регистрация и управление сессией Django Authentication."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, PasswordChangeView, PasswordResetView
from django.contrib.messages.views import SuccessMessageMixin
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .forms import BodyMeasurementForm, DiaryPreferencesForm, ProfileForm, SignInForm, SignUpForm
from .measurements import weight_trend
from .models import DiaryPreferences
from .selectors import account_summary_for, activity_by_date, activity_streak_for


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def profile_view(request):
    """Кабинет без id в URL: форма всегда привязана к request.user."""
    form = ProfileForm(
        request.POST if request.method == 'POST' else None,
        instance=request.user,
    )
    if request.method == 'POST':
        if form.is_valid():
            form.save()
            messages.success(request, _('Данные профиля сохранены.'))
            return redirect('profile')
        # ModelForm меняет instance при проверке; шапка должна показывать сохранённые данные.
        request.user.refresh_from_db()
    measurements = request.user.body_measurements.all()
    counts = activity_by_date(request.user)
    return render(
        request,
        'account/profile.html',
        {
            'form': form,
            'summary': account_summary_for(request.user),
            'active_days': len(counts),
            'activity_records': counts.total(),
            'streak': activity_streak_for(request.user),
            'latest_weight': measurements.filter(weight_kg__isnull=False).first(),
            'latest_height': measurements.filter(height_cm__isnull=False).first(),
        },
    )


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
    counts = activity_by_date(request.user)
    page = Paginator(sorted(counts.items(), reverse=True), 31).get_page(request.GET.get('page'))
    return render(
        request,
        'account/activity.html',
        {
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

    def dispatch(self, request, *args, **kwargs):
        if not settings.PASSWORD_RESET_EMAIL_ENABLED:
            return render(request, self.template_name, {'email_unavailable': True}, status=503)
        return super().dispatch(request, *args, **kwargs)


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
