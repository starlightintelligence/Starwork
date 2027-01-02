"""The Windows installer, Installed Apps entry and client must agree."""

import re
import unittest
from pathlib import Path
from xml.etree import ElementTree

from version import APP_VERSION


class Packaging(unittest.TestCase):
    def test_windows_versions_match_the_client(self):
        root = Path(__file__).resolve().parent
        installer = (root / "installer.cs").read_text(encoding="utf-8")
        versions = re.findall(r'const string APP_VERSION = "([^"]+)";', installer)
        self.assertEqual(versions, [APP_VERSION])
        for name in ("installer.manifest", "launcher.manifest"):
            with self.subTest(name=name):
                identity = ElementTree.parse(root / name).find("{*}assemblyIdentity")
                self.assertEqual(identity.get("version"), APP_VERSION + ".0")
