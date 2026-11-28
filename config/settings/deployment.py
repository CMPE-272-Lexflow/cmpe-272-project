from .deployment_security import *

required("DJANGO_PRIVATE_MEDIA_ROOT")
if not PRIVATE_MEDIA_ROOT.is_absolute():
    raise ImproperlyConfigured("DJANGO_PRIVATE_MEDIA_ROOT must be an absolute private path.")
DOCUMENT_REQUIRE_SCAN = True
DOCUMENT_CLAMDSCAN = required("DJANGO_CLAMDSCAN_PATH")
if not Path(DOCUMENT_CLAMDSCAN).is_absolute():
    raise ImproperlyConfigured("DJANGO_CLAMDSCAN_PATH must be an absolute executable path.")
# Configure forwarded-proto trust for the specific hosting proxy.
