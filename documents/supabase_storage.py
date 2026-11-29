"""Private Supabase objects accessed only through authorized Django views."""

from functools import wraps
from urllib.parse import urlsplit

from boto3.exceptions import Boto3Error
from boto3.s3.transfer import TransferConfig
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.core.exceptions import ImproperlyConfigured
from storages.backends.s3 import S3Storage

from documents.uploads import MAX_DOCUMENT_BYTES


def storage_errors(method):
    """Translate SDK failures at the storage boundary into the app's I/O errors."""

    @wraps(method)
    def wrapped(*args, **kwargs):
        try:
            return method(*args, **kwargs)
        except (BotoCoreError, ClientError, Boto3Error):
            # Provider messages may contain private object paths or credentials.
            raise OSError("Private document storage is unavailable.") from None

    return wrapped


class PrivateSupabaseStorage(S3Storage):
    def __init__(self, **options):
        endpoint = urlsplit(options.get("endpoint_url", ""))
        if (
            endpoint.scheme != "https"
            or not endpoint.hostname
            or not endpoint.hostname.endswith(".supabase.co")
            or endpoint.path.rstrip("/") != "/storage/v1/s3"
            or endpoint.username
            or endpoint.password
            or endpoint.query
            or endpoint.fragment
        ):
            raise ImproperlyConfigured("Set SUPABASE_S3_ENDPOINT_URL to the HTTPS S3 endpoint.")
        for option in ("access_key", "secret_key", "bucket_name", "region_name"):
            if not options.get(option):
                raise ImproperlyConfigured(f"Supabase storage requires {option}.")
        super().__init__(
            **options,
            default_acl=None,
            file_overwrite=False,
            custom_domain=None,
            location="",
            max_memory_size=2 * 1024 * 1024,
            object_parameters={
                "ContentType": "application/octet-stream",
                "CacheControl": "no-store",
            },
            client_config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                connect_timeout=5,
                read_timeout=10,
                retries={"total_max_attempts": 2, "mode": "standard"},
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
            # Files are capped at 10 MiB. Avoid transfer threads and unnecessary
            # multipart operations on a small Render instance.
            transfer_config=TransferConfig(multipart_threshold=16 * 1024 * 1024, use_threads=False),
        )

    def url(self, name, **kwargs):
        raise ValueError("Private files have no public URL.")

    @storage_errors
    def _open(self, name, mode="rb"):
        if mode != "rb":
            raise ValueError("Open private objects in read-only binary mode; use save() to upload.")
        file = super()._open(name, mode)
        try:
            if file.size > MAX_DOCUMENT_BYTES:
                raise OSError("Stored document exceeds the document size limit.")
            # Download to a bounded spool now so errors are handled before Django
            # starts streaming an HTTP response. Large files roll to private disk.
            file.seek(0)
        except Exception:
            file.close()
            raise
        return file

    @storage_errors
    def _save(self, name, content):
        if content.size > MAX_DOCUMENT_BYTES:
            raise OSError("Document exceeds the document size limit.")
        return super()._save(name, content)

    @storage_errors
    def exists(self, name):
        return super().exists(name)

    @storage_errors
    def delete(self, name):
        return super().delete(name)

    @storage_errors
    def size(self, name):
        return super().size(name)

    @storage_errors
    def check_connection(self):
        self.connection.meta.client.head_bucket(Bucket=self.bucket_name)

    def iter_document_objects(self):
        """List object timestamps for orphan cleanup, including every result page."""
        try:
            paginator = self.connection.meta.client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=self.bucket_name, Prefix="cases/"):
                for item in page.get("Contents", []):
                    yield item["Key"], item["LastModified"].timestamp()
        except (BotoCoreError, ClientError, Boto3Error):
            raise OSError("Private document storage is unavailable.") from None
