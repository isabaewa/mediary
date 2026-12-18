"""Именованные маршруты: аутентификация, препараты, приёмы и дневник."""

from django.contrib.auth.views import (
    PasswordResetCompleteView,
    PasswordResetDoneView,
)
from django.urls import path

from . import auth_views, catalog_views, report_views, views

urlpatterns = [
    # Аутентификация использует стандартные механизмы паролей и сессий Django.
    path(
        'accounts/password/change/',
        auth_views.ProfilePasswordChangeView.as_view(),
        name='password_change',
    ),
    path(
        'accounts/password/reset/',
        auth_views.AccountPasswordResetView.as_view(),
        name='password_reset',
    ),
    path(
        'accounts/password/reset/sent/',
        PasswordResetDoneView.as_view(),
        name='password_reset_done',
    ),
    path(
        'accounts/password/reset/confirm/<uidb64>/<token>/',
        auth_views.AccountPasswordResetConfirmView.as_view(),
        name='password_reset_confirm',
    ),
    path(
        'accounts/password/reset/complete/',
        PasswordResetCompleteView.as_view(),
        name='password_reset_complete',
    ),
    path('accounts/login/', auth_views.SignInView.as_view(), name='login'),
    path('accounts/signup/', auth_views.signup_view, name='signup'),
    path('accounts/logout/', auth_views.signout_view, name='logout'),
    path('accounts/profile/', auth_views.profile_view, name='profile'),
    path(
        'accounts/email/send/',
        auth_views.email_verification_send_view,
        name='email_verification_send',
    ),
    path(
        'accounts/email/confirm/<slug:token>/',
        auth_views.email_confirmation_link_view,
        name='email_confirm',
    ),
    path('accounts/email/confirm/', auth_views.email_confirm_view, name='email_confirm_submit'),
    path('accounts/activity/', auth_views.activity_view, name='activity'),
    path('accounts/measurements/', auth_views.measurements_view, name='measurements'),
    path('accounts/diary/', auth_views.diary_preferences_view, name='diary_preferences'),
    path('medications/section/', views.medication_section_view, name='medication_section'),
    path('intake/add/', views.quick_intake_view, name='quick_intake'),
    # Главная
    path('', views.dashboard_view, name='dashboard'),
    # Лекарства CRUD
    path('medications/', views.medication_list_view, name='medication_list'),
    path('medications/catalog/', catalog_views.catalog_list_view, name='catalog_list'),
    path(
        'medications/catalog/suggest/', catalog_views.catalog_suggest_view, name='catalog_suggest'
    ),
    path('medications/add/', views.medication_create_view, name='medication_create'),
    path('medications/stop/', views.medication_stop_view, name='medication_stop'),
    path('medications/<int:pk>/', views.medication_detail_view, name='medication_detail'),
    path('medications/<int:pk>/edit/', views.medication_update_view, name='medication_update'),
    path(
        'medications/<int:repeat_pk>/repeat/',
        views.medication_create_view,
        name='medication_repeat',
    ),
    path('medications/<int:pk>/delete/', views.medication_delete_view, name='medication_delete'),
    path('medications/<int:pk>/take/', views.record_as_needed_view, name='record_as_needed'),
    # Изменение статуса выполняется только POST; один URL поддерживает HTML и JSON.
    path('intake/<int:pk>/toggle/', views.toggle_intake_status_view, name='toggle_intake'),
    # Дневник CRUD
    path('diary/', views.diary_list_view, name='diary_list'),
    path('diary/add/', views.diary_create_view, name='diary_create'),
    path('diary/<int:pk>/', views.diary_detail_view, name='diary_detail'),
    path('diary/<int:pk>/edit/', views.diary_update_view, name='diary_update'),
    path('diary/<int:pk>/delete/', views.diary_delete_view, name='diary_delete'),
    # История
    path('history/', views.history_view, name='history'),
    path('history/exports/', report_views.report_exports_view, name='report_exports'),
    path(
        'history/exports/<int:pk>/download/',
        report_views.report_download_view,
        name='report_download',
    ),
    path('history/exports/<int:pk>/delete/', report_views.report_delete_view, name='report_delete'),
    path('history/export/pdf/', report_views.history_export_view, name='history_pdf'),
    path(
        'history/export/xlsx/',
        report_views.history_export_view,
        {'file_format': 'xlsx'},
        name='history_xlsx',
    ),
]
