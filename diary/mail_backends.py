"""Отправка транзакционных писем Mediary через HTTPS API Resend."""

import json
from http.client import HTTPException, HTTPSConnection

from django.core.mail.backends.base import BaseEmailBackend


class ResendEmailBackend(BaseEmailBackend):
    def __init__(self, *, api_key, fail_silently=False, **kwargs):
        super().__init__(**kwargs)
        self.fail_silently = fail_silently
        self.api_key = api_key

    def send_messages(self, email_messages):
        if not email_messages:
            return 0

        connection = HTTPSConnection('api.resend.com', timeout=10)
        headers = {
            'Authorization': f'Bearer {self.api_key}',
            'Content-Type': 'application/json',
            'User-Agent': 'Mediary',
        }
        sent = 0
        try:
            for message in email_messages:
                body = json.dumps(
                    {
                        'from': message.from_email,
                        'to': message.to,
                        'subject': message.subject,
                        'text': message.body,
                    }
                ).encode('utf-8')
                try:
                    connection.request('POST', '/emails', body, headers)
                    response = connection.getresponse()
                    response.read()
                    if not 200 <= response.status < 300:
                        raise OSError(f'Resend returned HTTP {response.status}.')
                    sent += 1
                except (OSError, HTTPException):
                    connection.close()
                    if not self.fail_silently:
                        raise
        finally:
            connection.close()
        return sent
