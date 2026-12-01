import os
import subprocess
import sys
from datetime import timedelta
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch

from botocore.response import StreamingBody
from botocore.stub import Stubber
from django.core.exceptions import ImproperlyConfigured
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from cases.models import Case
from documents.models import Document
from documents.scanning import scan_stored_file
from documents.supabase_storage import PrivateSupabaseStorage

from .test_foundation import SeededTestCase

OPTIONS = {
    "endpoint_url": "https://test-project.storage.supabase.co/storage/v1/s3",
    "region_name": "us-east-1",
    "bucket_name": "lexflow-documents",
    "access_key": "fake-test-access",
    "secret_key": "fake-test-secret",
    "security_token": None,
}
REMOTE_STORAGES = {
    "default": {"BACKEND": "documents.supabase_storage.PrivateSupabaseStorage", "OPTIONS": OPTIONS},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


def stub_download(stubber, key, data):
    params = {"Bucket": OPTIONS["bucket_name"], "Key": key}
    stubber.add_response("head_object", {"ContentLength": len(data)}, params)
    stubber.add_response(
        "get_object", {"Body": StreamingBody(BytesIO(data), len(data)), "ContentLength": len(data)}
    )


class SupabaseStorageTests(SimpleTestCase):
    def test_render_configuration_requires_scanner_key_to_enable_uploads(self):
        env = {
            **os.environ,
            "DJANGO_SETTINGS_MODULE": "config.settings.render_demo",
            "DJANGO_SECRET_KEY": "test-configuration-only-key-" * 4,
            "DJANGO_ALLOWED_HOSTS": "lexflow.onrender.com",
            "DJANGO_CSRF_TRUSTED_ORIGINS": "https://lexflow.onrender.com",
            "DJANGO_DOCUMENT_STORAGE": "supabase",
            "CLOUDMERSIVE_API_KEY": "",
            "SUPABASE_S3_ENDPOINT_URL": OPTIONS["endpoint_url"],
            "SUPABASE_S3_REGION": OPTIONS["region_name"],
            "SUPABASE_STORAGE_BUCKET": OPTIONS["bucket_name"],
            "SUPABASE_S3_ACCESS_KEY_ID": OPTIONS["access_key"],
            "SUPABASE_S3_SECRET_ACCESS_KEY": OPTIONS["secret_key"],
        }
        code = """
import django
django.setup()
from django.conf import settings
from django.core.files.storage import default_storage
from django.core.management import call_command
from documents.supabase_storage import PrivateSupabaseStorage
assert isinstance(default_storage, PrivateSupabaseStorage)
assert settings.DOCUMENT_UPLOADS_ENABLED == bool(settings.CLOUDMERSIVE_API_KEY)
assert settings.DOCUMENT_REQUIRE_SCAN
assert 'whitenoise' in settings.STORAGES['staticfiles']['BACKEND']
call_command('check', deploy=True, fail_level='WARNING')
"""
        result = subprocess.run(
            [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=30
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        env["CLOUDMERSIVE_API_KEY"] = "test-key"
        result = subprocess.run(
            [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=30
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        env.pop("SUPABASE_S3_SECRET_ACCESS_KEY")
        result = subprocess.run(
            [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=30
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SUPABASE_S3_SECRET_ACCESS_KEY", result.stderr)

    def test_private_urls_paths_and_credentials(self):
        storage = PrivateSupabaseStorage(**OPTIONS)
        with self.assertRaises(ValueError):
            storage.url("cases/1/file")
        with self.assertRaises(NotImplementedError):
            storage.path("cases/1/file")
        for endpoint in (
            "http://test.supabase.co/storage/v1/s3",
            "https://example.com/storage/v1/s3",
        ):
            with self.assertRaises(ImproperlyConfigured):
                PrivateSupabaseStorage(**{**OPTIONS, "endpoint_url": endpoint})
        with self.assertRaises(ImproperlyConfigured):
            PrivateSupabaseStorage(**{**OPTIONS, "secret_key": ""})

    def test_save_does_not_request_public_acl_or_overwrite_existing_keys(self):
        storage = PrivateSupabaseStorage(**OPTIONS)
        key = "cases/1/" + "a" * 32
        with Stubber(storage.connection.meta.client) as stubber:
            stubber.add_response("head_object", {"ContentLength": 5})
            stubber.add_client_error("head_object", service_error_code="404", http_status_code=404)
            stubber.add_response("put_object", {})
            saved = storage.save(key, ContentFile(b"demo"))
            self.assertNotEqual(saved, key)
            stubber.assert_no_pending_responses()
        self.assertIsNone(storage.default_acl)
        self.assertEqual(storage.object_parameters["CacheControl"], "no-store")

    def test_download_bytes_and_missing_or_unavailable_storage(self):
        storage = PrivateSupabaseStorage(**OPTIONS)
        key = "cases/1/" + "a" * 32
        with Stubber(storage.connection.meta.client) as stubber:
            stub_download(stubber, key, b"fictional bytes")
            with storage.open(key) as file:
                self.assertEqual(file.read(), b"fictional bytes")
            stubber.add_client_error("head_object", service_error_code="404", http_status_code=404)
            with self.assertRaises(FileNotFoundError):
                storage.open(key)
            stubber.add_client_error(
                "head_object",
                service_error_code="AccessDenied",
                service_message="private-provider-details",
                http_status_code=403,
            )
            with self.assertRaisesRegex(OSError, "^Private document storage is unavailable.$"):
                storage.exists(key)
            stubber.assert_no_pending_responses()

    def test_listing_paginates_for_orphan_cleanup(self):
        storage = PrivateSupabaseStorage(**OPTIONS)
        now = timezone.now()
        with Stubber(storage.connection.meta.client) as stubber:
            stubber.add_response(
                "list_objects_v2",
                {
                    "IsTruncated": True,
                    "NextContinuationToken": "page-two",
                    "Contents": [{"Key": "cases/1/one", "LastModified": now}],
                },
            )
            stubber.add_response(
                "list_objects_v2",
                {
                    "IsTruncated": False,
                    "Contents": [{"Key": "cases/1/two", "LastModified": now}],
                },
                {
                    "Bucket": "lexflow-documents",
                    "Prefix": "cases/",
                    "ContinuationToken": "page-two",
                },
            )
            self.assertEqual(
                list(storage.iter_document_objects()),
                [
                    ("cases/1/one", now.timestamp()),
                    ("cases/1/two", now.timestamp()),
                ],
            )
            stubber.assert_no_pending_responses()

    def test_scanning_stages_remote_bytes_in_private_temporary_file(self):
        source = ContentFile(b"fictional bytes")
        staged_name = None

        def scan(path):
            nonlocal staged_name
            staged_name = path
            self.assertEqual(Path(path).stat().st_mode & 0o777, 0o600)
            self.assertEqual(Path(path).read_bytes(), b"fictional bytes")
            return timezone.now()

        with patch("documents.scanning.scan_path", side_effect=scan):
            self.assertIsNotNone(scan_stored_file(source))
        self.assertFalse(Path(staged_name).exists())


class SupabaseDocumentWorkflowTests(SeededTestCase):
    def test_remote_download_checks_membership_before_accessing_storage(self):
        case = Case.objects.get(number="DEMO-ALPHA")
        document = case.documents.get(state=Document.State.ACTIVE)
        url = reverse("cases:document_download", args=[case.pk, document.pk])
        self.client.force_login(User.objects.get(email="attorney.b@example.test"))
        with override_settings(STORAGES=REMOTE_STORAGES):
            storage = default_storage
            with Stubber(storage.connection.meta.client) as stubber:
                # No SDK responses are queued: unauthorized requests must not touch storage.
                self.assertEqual(self.client.get(url).status_code, 404)
                self.client.force_login(User.objects.get(email="attorney.a@example.test"))
                stub_download(stubber, document.file.name, b"fictional remote bytes")
                response = self.client.get(url)
                self.assertEqual(b"".join(response.streaming_content), b"fictional remote bytes")
                response.close()
                stubber.assert_no_pending_responses()

    def test_remote_cleanup_preserves_references_and_grace_period(self):
        case = Case.objects.get(number="DEMO-ALPHA")
        referenced = case.documents.get(state=Document.State.ACTIVE).file.name
        orphan = f"cases/{case.pk}/" + "c" * 32
        recent = f"cases/{case.pk}/" + "d" * 32
        old = (timezone.now() - timedelta(days=2)).timestamp()
        candidates = [(referenced, old), (orphan, old), (recent, timezone.now().timestamp())]
        with (
            patch(
                "documents.management.commands.cleanup_orphan_documents.candidate_files",
                return_value=iter(candidates),
            ),
            patch(
                "documents.management.commands.cleanup_orphan_documents.default_storage.delete"
            ) as delete,
        ):
            output = StringIO()
            call_command("cleanup_orphan_documents", "--delete", stdout=output)
            self.assertIn("Removed 1", output.getvalue())
            delete.assert_called_once_with(orphan)

    def test_remote_backup_archives_original_keys_and_bytes(self):
        import tarfile
        from tempfile import TemporaryDirectory

        from documents.management.commands.backup_lexflow import archive_files

        documents = list(Document.objects.order_by("pk"))
        with TemporaryDirectory() as tmp, override_settings(STORAGES=REMOTE_STORAGES):
            archive = Path(tmp) / "documents.tar"
            with Stubber(default_storage.connection.meta.client) as stubber:
                for document in documents:
                    data = b"x" * document.size
                    stubber.add_response("head_object", {"ContentLength": len(data)})
                    stub_download(stubber, document.file.name, data)
                archive_files(archive)
                stubber.assert_no_pending_responses()
            with tarfile.open(archive) as files:
                self.assertEqual(files.getnames(), [doc.file.name for doc in documents])
                for document in documents:
                    with files.extractfile(document.file.name) as file:
                        self.assertEqual(file.read(), b"x" * document.size)
