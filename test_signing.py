"""Exercise the real installer resource reader with inert, temporary payloads."""
from pathlib import Path
import ast
import shutil
import subprocess
import tempfile
import unittest

from build_installer import metadata
from version import APP_VERSION

ROOT = Path(__file__).resolve().parent


class Signing(unittest.TestCase):
    def test_common_product_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            metadata(folder)
            cs = (folder / "StarworkVersion.cs").read_text()
            info = (folder / "Starwork.version").read_text()
            ast.parse(info, mode="eval")
            self.assertIn('AssemblyProduct("Starwork")', cs)
            self.assertIn(f'AssemblyInformationalVersion("{APP_VERSION}")', cs)
            self.assertIn("StringStruct('ProductName', 'Starwork')", info)
            self.assertIn(f"StringStruct('ProductVersion', '{APP_VERSION}')", info)

    def test_build_contract(self):
        source = (ROOT / "installer.cs").read_text()
        self.assertNotIn("STWRKPKG", source)
        self.assertIn("GetManifestResourceStream", source)
        self.assertIn("version=", (ROOT / "starwork.spec").read_text())
        script = (ROOT / "build.ps1").read_text()
        for name in ("starwork-app.exe", "starwork.exe", "star.ico"):
            self.assertIn("," + name, script)
        self.assertIn("Get-AuthenticodeSignature", script)

    @unittest.skipUnless(shutil.which("mcs") and shutil.which("mono"), "requires Mono")
    def test_managed_resources_survive_certificate(self):
        source = (ROOT / "installer.cs").read_text()
        start = source.index("static byte[][] ReadPayloads()")
        method = source[start:source.index("\n    }", start) + 6]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def run(*args):
                return subprocess.run(args, cwd=root, check=True, stdout=subprocess.PIPE).stdout
            names = ("starwork-app.exe", "starwork.exe", "star.ico")
            for i, name in enumerate(names):
                (root / name).write_bytes(bytes([i + 1, 0, 255]))
            (root / "Probe.cs").write_text("using System; using System.IO; class Installer {\n" + method + """
                static void Main(){
                    foreach(byte[] b in ReadPayloads()) Console.WriteLine(BitConverter.ToString(b));
                }
            }""")
            run("mcs", "Probe.cs", *("-resource:" + n + "," + n for n in names))
            expected = [b"01-00-FF", b"02-00-FF", b"03-00-FF"]
            self.assertEqual(run("mono", "Probe.exe").splitlines(), expected)
            if not (shutil.which("osslsigncode") and shutil.which("openssl")):
                self.skipTest("requires osslsigncode and openssl for certificate test")
            # Ephemeral test identity only. Never sign a release or install a trusted root.
            run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                "-subj", "/CN=Fixture only", "-keyout", "test.key", "-out", "test.crt")
            run("osslsigncode", "sign", "-certs", "test.crt", "-key", "test.key",
                "-in", "Probe.exe", "-out", "Signed.exe")
            run("osslsigncode", "verify", "-CAfile", "test.crt", "-in", "Signed.exe")
            self.assertEqual(run("mono", "Signed.exe").splitlines(), expected)
