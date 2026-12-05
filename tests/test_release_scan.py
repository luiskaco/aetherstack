"""Pruebas del escaneo de datos personales de tools/build_release_zip.py (sin red)."""
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, "tools"))
import build_release_zip as brz  # noqa: E402


class ScanTests(unittest.TestCase):
    def scan(self, content, user="luisk", email="luiskaco@example.com"):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "p.zip")
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("aetherstack/core.py", content)
            with mock.patch.object(brz.getpass, "getuser", return_value=user), \
                    mock.patch.object(brz, "run_git", return_value=email), \
                    mock.patch.object(brz.socket, "gethostname", return_value="equipo-x"):
                return brz.scan_for_leaks(path)

    def test_url_publica_del_repo_no_es_fuga_aunque_contenga_el_usuario(self):
        self.assertEqual(self.scan("https://github.com/luiskaco/aetherstack/releases"), [])

    def test_usuario_de_windows_suelto_si_es_fuga(self):
        self.assertTrue(self.scan(r"C:\Users\luisk\proyecto"))

    def test_usuario_junto_a_la_url_publica_sigue_detectandose(self):
        self.assertTrue(self.scan("luiskaco/aetherstack y C:/Users/luisk/x"))

    def test_email_de_git_si_es_fuga(self):
        self.assertTrue(self.scan("contacto: luiskaco@example.com", user="otro"))


class ExclusionTests(unittest.TestCase):
    def test_copias_de_la_actualizacion_de_servicios_no_viajan_en_el_paquete(self):
        for prefix in ("bin/.service-backup/", "bin/.staging/"):
            self.assertIn(prefix, brz.SKIP_REL_PREFIXES)
            self.assertTrue((prefix + "nginx/nginx.exe").startswith(brz.SKIP_REL_PREFIXES))


if __name__ == "__main__":
    unittest.main()
