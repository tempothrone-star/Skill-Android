import hashlib
import importlib
import io
from pathlib import Path
import sys
import tempfile
from unittest import TestCase, mock
from urllib.error import URLError


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
companion = importlib.import_module("download_companion")


class CompanionDownloadTests(TestCase):
    def test_saves_only_verified_data_and_reuses_the_same_file(self):
        signed_apk = b"fixture APK bytes"
        digest = hashlib.sha256(signed_apk).hexdigest()
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(companion, "APK_SHA256", digest), \
                mock.patch.object(companion, "build_opener") as opener:
            opener.return_value.open.return_value = io.BytesIO(signed_apk)
            path = Path(directory) / "Agent-Activity.apk"
            companion.download(path)
            companion.download(path)
            self.assertEqual(path.read_bytes(), signed_apk)
            opener.return_value.open.assert_called_once()
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, companion.APK_URL)

    def test_digest_failure_leaves_no_download_and_preserves_existing_files(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(companion, "build_opener") as opener:
            opener.return_value.open.return_value = io.BytesIO(b"wrong content")
            path = Path(directory) / "Agent-Activity.apk"
            with self.assertRaisesRegex(ValueError, "did not match the SHA-256"):
                companion.download(path)
            self.assertFalse(path.exists())
            path.write_bytes(b"existing file")
            with self.assertRaisesRegex(ValueError, "already exists"):
                companion.download(path)
            self.assertEqual(path.read_bytes(), b"existing file")

    def test_redirects_reject_an_unexpected_host_and_unencrypted_transport(self):
        redirect = companion.GitHubRedirect()
        for url in ("https://example.org/Agent-Activity.apk",
                    "http://release-assets.githubusercontent.com/Agent-Activity.apk"):
            with self.assertRaises(URLError):
                redirect.redirect_request(None, None, 302, "Found", {}, url)
