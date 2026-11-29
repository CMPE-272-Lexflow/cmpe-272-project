"""Render-only demo: HTTPS and static assets, with document uploads disabled."""

from .deployment_security import *

# Render terminates HTTPS and forwards the original scheme. Use this profile only
# behind Render's proxy, not on a directly exposed application server.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Render Free blocks standard SMTP ports. Missing credentials fail only when a
# send is attempted so builds and non-email management commands still work.
EMAIL_BACKEND = "accounts.email_backend.ResendEmailBackend"
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
DEFAULT_FROM_EMAIL = os.environ.get("DJANGO_DEFAULT_FROM_EMAIL", "onboarding@resend.dev")

MIDDLEWARE = MIDDLEWARE.copy()
MIDDLEWARE.insert(
    MIDDLEWARE.index("django.middleware.security.SecurityMiddleware") + 1,
    "whitenoise.middleware.WhiteNoiseMiddleware",
)
STORAGES = {
    **STORAGES,
    # Vendored Bootstrap references an omitted developer source map. Compression
    # without a manifest serves the existing assets without rewriting that URL.
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# Render Free has no persistent disk or local scanner. Uploads must remain blocked
# until private object storage and scanning are available. Keep the download scan
# requirement so importing an unscanned record cannot expose it through this demo.
DOCUMENT_UPLOADS_ENABLED = False
DOCUMENT_REQUIRE_SCAN = True
DOCUMENT_CLAMDSCAN = ""
ALLOW_DEMO_DATA = False
