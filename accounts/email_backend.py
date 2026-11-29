"""Send Django's password-reset emails through Resend's HTTPS API."""

import json
from http.client import HTTPException, HTTPSConnection

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class EmailDeliveryError(Exception):
    """A sanitized failure safe for Django's password-reset error logger."""


class ResendEmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages or []:
            if not message.recipients():
                continue
            try:
                self._send(message)
            except EmailDeliveryError:
                if not self.fail_silently:
                    raise
            else:
                sent += 1
        return sent

    def _send(self, message):
        api_key = getattr(settings, "RESEND_API_KEY", "").strip()
        if not api_key:
            raise EmailDeliveryError("Set RESEND_API_KEY to enable email delivery.")
        if message.attachments:
            raise EmailDeliveryError("The recovery email backend does not support attachments.")
        # Preserve Django's header validation before using the message's fields.
        message.message()
        payload = {
            "from": message.from_email,
            "to": message.to,
            "subject": message.subject,
            "html" if message.content_subtype == "html" else "text": message.body,
        }
        for alternative in getattr(message, "alternatives", []):
            if alternative.mimetype != "text/html":
                raise EmailDeliveryError("Unsupported recovery email alternative.")
            payload["html"] = alternative.content
        for field in ("cc", "bcc", "reply_to"):
            if value := getattr(message, field):
                payload[field] = value
        if message.extra_headers:
            payload["headers"] = message.extra_headers

        # HTTPSConnection verifies TLS and never follows redirects. Do not log the
        # request, key, email body, recipient, or provider response (reset tokens).
        connection = HTTPSConnection("api.resend.com", timeout=settings.EMAIL_TIMEOUT)
        try:
            connection.request(
                "POST",
                "/emails",
                body=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                    "User-Agent": "LexFlow/0.1",
                },
            )
            response = connection.getresponse()
            if not 200 <= response.status < 300:
                raise EmailDeliveryError(
                    f"Email provider rejected delivery (HTTP {response.status})."
                )
            result = json.loads(response.read(65536))
            if not isinstance(result, dict) or not result.get("id"):
                raise EmailDeliveryError("Email provider returned an invalid delivery response.")
        except (OSError, HTTPException, ValueError):
            raise EmailDeliveryError("Email provider request failed.") from None
        finally:
            connection.close()
