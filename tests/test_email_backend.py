import json
import re
from unittest.mock import patch
from urllib.parse import urlsplit

from django.core.mail import EmailMessage, get_connection, send_mail
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from accounts.email_backend import EmailDeliveryError
from accounts.models import User


@override_settings(
    EMAIL_BACKEND="accounts.email_backend.ResendEmailBackend",
    RESEND_API_KEY="fake-test-key",
    DEFAULT_FROM_EMAIL="onboarding@resend.dev",
)
class ResendBackendTests(SimpleTestCase):
    def setUp(self):
        self.transport = patch("accounts.email_backend.HTTPSConnection").start()
        self.addCleanup(patch.stopall)
        self.connection = self.transport.return_value
        self.connection.getresponse.return_value.status = 200
        self.connection.getresponse.return_value.read.return_value = b'{"id":"test-delivery"}'

    def send(self, **kwargs):
        return send_mail(
            "Reset password", "Private reset link", None, ["demo@example.test"], **kwargs
        )

    def test_delivery_uses_https_authentication_and_bounded_timeout(self):
        self.assertEqual(self.send(), 1)
        self.transport.assert_called_once_with("api.resend.com", timeout=10)
        args, kwargs = self.connection.request.call_args
        self.assertEqual(args, ("POST", "/emails"))
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer fake-test-key")
        self.assertEqual(
            json.loads(kwargs["body"]),
            {
                "from": "onboarding@resend.dev",
                "to": ["demo@example.test"],
                "subject": "Reset password",
                "text": "Private reset link",
            },
        )
        self.connection.close.assert_called_once()

    def test_provider_rejections_and_redirects_are_not_reported_as_sent(self):
        for status in (302, 401, 403, 429, 500):
            with self.subTest(status=status):
                self.connection.getresponse.return_value.status = status
                with self.assertRaisesRegex(EmailDeliveryError, f"HTTP {status}"):
                    self.send()
                self.assertEqual(self.send(fail_silently=True), 0)

    def test_timeout_is_sanitized_without_retrying(self):
        self.connection.request.side_effect = TimeoutError("private-provider-details")
        with self.assertRaisesRegex(EmailDeliveryError, "^Email provider request failed.$"):
            self.send()
        self.assertEqual(self.connection.request.call_count, 1)
        self.connection.close.assert_called_once()

    @override_settings(RESEND_API_KEY="")
    def test_missing_key_does_not_send(self):
        with self.assertRaisesRegex(EmailDeliveryError, "Set RESEND_API_KEY"):
            self.send()
        self.transport.assert_not_called()

    def test_invalid_success_response_does_not_count_as_delivery(self):
        self.connection.getresponse.return_value.read.return_value = b"{}"
        with self.assertRaisesRegex(EmailDeliveryError, "invalid delivery response"):
            self.send()

    def test_empty_messages_are_not_sent_and_attachments_are_not_silently_dropped(self):
        backend = get_connection()
        self.assertEqual(backend.send_messages([]), 0)
        message = EmailMessage("Reset", "Body", to=[])
        self.assertEqual(backend.send_messages([message]), 0)
        message.to = ["demo@example.test"]
        message.attach("file.txt", b"fictional", "text/plain")
        with self.assertRaisesRegex(EmailDeliveryError, "does not support attachments"):
            backend.send_messages([message])
        self.transport.assert_not_called()


@override_settings(
    EMAIL_BACKEND="accounts.email_backend.ResendEmailBackend",
    RESEND_API_KEY="fake-test-key",
    DEFAULT_FROM_EMAIL="onboarding@resend.dev",
)
class ResendRecoveryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "recovery@example.test", "Fictional-old-password-73!", full_name="Fictional Recovery"
        )
        self.transport = patch("accounts.email_backend.HTTPSConnection").start()
        self.addCleanup(patch.stopall)
        self.connection = self.transport.return_value
        self.connection.getresponse.return_value.status = 200
        self.connection.getresponse.return_value.read.return_value = b'{"id":"test-delivery"}'

    def test_reset_email_https_link_changes_password_and_cannot_be_reused(self):
        response = self.client.post(
            reverse("accounts:password_reset"), {"email": self.user.email}, secure=True
        )
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        payload = json.loads(self.connection.request.call_args.kwargs["body"])
        self.assertEqual(payload["to"], [self.user.email])
        link = urlsplit(re.search(r"https?://\S+", payload["text"])[0])
        self.assertEqual(link.scheme, "https")
        self.assertEqual(link.netloc, "testserver")
        confirm = self.client.get(link.path, secure=True)
        new_password = "Fictional-new-password-97!"
        response = self.client.post(
            confirm.url,
            {"new_password1": new_password, "new_password2": new_password},
            secure=True,
        )
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))
        self.assertContains(self.client.get(link.path, secure=True), "Reset link unavailable")

    def test_unknown_user_and_failed_delivery_keep_generic_public_response(self):
        unknown = self.client.post(
            reverse("accounts:password_reset"), {"email": "unknown@example.test"}
        )
        self.transport.assert_not_called()
        self.connection.getresponse.return_value.status = 403
        with self.assertLogs("django.contrib.auth", level="ERROR") as logs:
            known = self.client.post(reverse("accounts:password_reset"), {"email": self.user.email})
        self.assertEqual(unknown.status_code, known.status_code)
        self.assertEqual(unknown.url, known.url)
        output = "\n".join(logs.output)
        self.assertIn("HTTP 403", output)
        self.assertNotIn("fake-test-key", output)
        self.assertNotIn(self.user.email, output)
