"""Настройки опубликованного приложения за HTTPS-прокси."""

import os

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403
from .settings import BASE_DIR, MIDDLEWARE

DEBUG = False

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY')
if not SECRET_KEY:
    raise ImproperlyConfigured('Задайте DJANGO_SECRET_KEY для опубликованного приложения.')

ALLOWED_HOSTS = [
    host.strip() for host in os.environ.get('DJANGO_ALLOWED_HOSTS', '').split(',') if host.strip()
]
if render_host := os.environ.get('RENDER_EXTERNAL_HOSTNAME'):
    ALLOWED_HOSTS.append(render_host)
if not ALLOWED_HOSTS or '*' in ALLOWED_HOSTS:
    raise ImproperlyConfigured('Укажите точное имя хоста приложения в DJANGO_ALLOWED_HOSTS.')

database = dj_database_url.config(conn_max_age=60, conn_health_checks=True)
if database.get('ENGINE') != 'django.db.backends.postgresql':
    raise ImproperlyConfigured('Задайте DATABASE_URL для постоянной базы PostgreSQL.')
database.setdefault('OPTIONS', {}).setdefault('sslmode', 'require')
DATABASES = {'default': database}

SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 3600
# HSTS действует для адреса приложения. Поддомены и preload требуют отдельной настройки домена.
SILENCED_SYSTEM_CHECKS = ['security.W005', 'security.W021']
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
LANGUAGE_COOKIE_SECURE = True

MIDDLEWARE = [MIDDLEWARE[0], 'whitenoise.middleware.WhiteNoiseMiddleware', *MIDDLEWARE[1:]]
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
}

_resend_api_key = os.environ.get('RESEND_API_KEY', '')
DEFAULT_FROM_EMAIL = os.environ.get('DJANGO_FROM_EMAIL', '')
PASSWORD_RESET_EMAIL_ENABLED = bool(_resend_api_key and DEFAULT_FROM_EMAIL)
MAILERS = {
    'default': {
        'BACKEND': 'diary.mail_backends.ResendEmailBackend',
        'OPTIONS': {'api_key': _resend_api_key},
    },
}
