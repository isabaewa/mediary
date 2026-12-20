"""Ссылки подтверждения почты и проверка адреса восстановления."""

import logging
from datetime import timedelta
from secrets import compare_digest, token_urlsafe

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac

logger = logging.getLogger(__name__)


def is_email_confirmed(user):
    verification = getattr(user, 'email_verification', None)
    return bool(user.email and verification and verification.confirmed_email == user.email)


def verification_digest(user, email, token):
    return salted_hmac(
        'mediary.email_verification',
        '\0'.join((token, str(user.pk), user.password, user.email, email)),
        algorithm='sha256',
    ).hexdigest()


def issue_verification(user, verification):
    """Сохранить данные новой ссылки и вернуть параметры для отправки письма."""
    token = token_urlsafe(32)
    verification.token_digest = verification_digest(user, verification.pending_email, token)
    verification.expires_at = timezone.now() + timedelta(
        seconds=settings.EMAIL_CONFIRMATION_TIMEOUT
    )
    verification.save()
    return reverse('email_confirm', kwargs={'token': token}), verification.pending_email


def valid_verification(user, token):
    verification = getattr(user, 'email_verification', None)
    if (
        user.is_active
        and verification
        and verification.pending_email
        and verification.expires_at
        and verification.expires_at > timezone.now()
        and compare_digest(
            verification.token_digest, verification_digest(user, verification.pending_email, token)
        )
    ):
        return verification
    return None


def deliver_verification(user_id, verification_url, destination):
    context = {'verification_url': verification_url}
    subject = ''.join(render_to_string('account/email_confirmation_subject.txt').splitlines())
    body = render_to_string('account/email_confirmation.txt', context)
    try:
        return bool(send_mail(subject, body, None, [destination]))
    except Exception:
        logger.exception('Failed to send email confirmation for user %s', user_id)
        return False
