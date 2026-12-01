from tempfile import NamedTemporaryFile
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, override_settings

from documents.scanning import ScanUnavailable, scan_path


@override_settings(CLOUDMERSIVE_API_KEY="test-key")
class HostedScanTests(SimpleTestCase):
    def test_only_explicit_clean_response_passes(self):
        with NamedTemporaryFile() as staged, patch("documents.scanning.requests.post") as post:
            staged.write(b"fictional document")
            staged.flush()
            for status, verdict, error in [
                (200, True, None),
                (200, False, ValidationError),
                (200, "true", ScanUnavailable),
                (429, True, ScanUnavailable),
                (503, True, ScanUnavailable),
            ]:
                with self.subTest(status=status, verdict=verdict):
                    post.return_value.status_code = status
                    post.return_value.json.return_value = {"CleanResult": verdict}
                    if error:
                        with self.assertRaises(error):
                            scan_path(staged.name)
                    else:
                        self.assertIsNotNone(scan_path(staged.name))

    def test_oversize_file_is_rejected_before_transmission(self):
        with NamedTemporaryFile() as staged, patch("documents.scanning.requests.post") as post:
            staged.truncate(3_500_001)
            with self.assertRaises(ValidationError):
                scan_path(staged.name)
            post.assert_not_called()
