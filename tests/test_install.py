"""Offline safety checks. See tools/test_install.py for real installer runs."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools import install


class Bootstrap(unittest.TestCase):
    def test_unavailable_index_stays_hash_locked(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            install, "ROOT", Path(directory)
        ), patch.object(install, "pip", return_value=False) as pip:
            args = install.argparse.Namespace(offline=False, wheelhouse=None)
            with self.assertRaisesRegex(install.Failure, "PyPI"):
                install.install_packages(args)
            pip.assert_called_once()
            self.assertIn("--require-hashes", pip.call_args.args)
            self.assertIn("--only-binary=:all:", pip.call_args.args)
            self.assertIn("https://pypi.org/simple", pip.call_args.args)
            args.offline = True
            with self.assertRaisesRegex(install.Failure, "Offline"):
                install.install_packages(args)
            pip.assert_called_once()

    def test_reject_untrusted_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "wheels.zip"
            target = root / "wheels"
            target.mkdir()
            for name in ["../escape.whl", r"..\escape.whl", "evil.pth", "nested/file.whl"]:
                with zipfile.ZipFile(archive, "w") as z:
                    z.writestr(name, b"")
                with self.assertRaises(install.Failure):
                    install.unpack(archive, target)
            self.assertFalse((root / "escape.whl").exists())
            self.assertEqual(list(target.iterdir()), [])
            archive.write_bytes(b"interrupted")
            with self.assertRaisesRegex(install.Failure, "Invalid"):
                install.unpack(archive, target)

    def test_interpreter(self):
        with patch.object(install.platform, "machine", return_value="AMD64"), patch.object(
            install.sysconfig, "get_platform", return_value="win-amd64"
        ), patch.object(install.os, "name", "nt"), patch.object(
            install.sysconfig, "get_config_var", return_value=0
        ):
            for minor in (11, 12, 13, 14):
                with patch.object(install.sys, "version_info", (3, minor)):
                    self.assertEqual(install.compatible(), minor in (12, 13))
            with patch.object(install.platform, "machine", return_value="ARM64"):
                self.assertFalse(install.compatible())
            with patch.object(install.sysconfig, "get_config_var", return_value=1):
                self.assertFalse(install.compatible())
