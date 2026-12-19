from pathlib import Path
import shutil
import subprocess
import tempfile
from unittest import TestCase, skipUnless


COMPANION = Path(__file__).resolve().parents[1] / "companion"


@skipUnless(shutil.which("javac") and shutil.which("java"), "needs a JDK on PATH")
class SharingWindowRulesTests(TestCase):
    def test_the_real_remote_access_rules_pass_on_a_plain_jvm(self):
        """Compiles the app's own RemoteAccess.java against tiny Android fakes and runs the checks."""
        sources = [COMPANION / "src/com/skillandroid/indicator/RemoteAccess.java",
                   *sorted((COMPANION / "host-tests").rglob("*.java"))]
        with tempfile.TemporaryDirectory() as classes:
            compiled = subprocess.run(["javac", "-d", classes, *map(str, sources)],
                                      capture_output=True, text=True, timeout=120)
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            done = subprocess.run(["java", "-cp", classes, "com.skillandroid.indicator.RemoteAccessTest"],
                                  capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("ALL CHECKS PASSED", done.stdout)
