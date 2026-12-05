"""Pruebas de services_update: lista firmada, verificación, instalación y vuelta atrás. Sin red."""
import base64
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import core
import services_update as su
import sign_release
import updater

SEED = bytes(range(32))
OTHER_SEED = bytes(range(1, 33))
PREFIX = su.ALLOWED_URL_PREFIX


class FakeResponse(io.BytesIO):
    def __init__(self, data, url=""):
        super().__init__(data)
        self._url = url

    def geturl(self):
        return self._url


def make_opener(files):
    """Opener falso: {url: bytes}. Una URL ausente simula falta de red."""
    def opener(req, timeout=30):
        url = req.full_url
        if url not in files:
            raise OSError("sin red")
        return FakeResponse(files[url], url)
    return opener


def sign_manifest(raw, serial, seed=SEED):
    digest = hashlib.sha256(raw).hexdigest()
    return base64.b64encode(sign_release.sign(seed, su.signing_message(serial, digest)))


def make_zip(sid, files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(f"{sid}/{name}" if sid else name, data)
    return buf.getvalue()


def entry(sid, version, blob):
    return {"version": version, "url": f"{PREFIX}AetherStack-svc-{sid}-{version}.zip",
            "sha256": hashlib.sha256(blob).hexdigest(), "size": len(blob)}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = os.path.join(self.tmp, "bin")
        self.conf = os.path.join(self.tmp, "conf")
        self.data = os.path.join(self.tmp, "data")
        for d in (self.bin, self.conf, self.data):
            os.makedirs(d)
        self.state = {"php_version": "8.4", "php_port": 9000, "nginx_port": 80, "mariadb_port": 3307}
        self.running = {"php": False, "nginx": False, "mariadb": False}
        pub = sign_release.public_key_from_seed(SEED).hex()
        patches = [
            mock.patch.object(su, "BIN_DIR", self.bin), mock.patch.object(su, "CONF_DIR", self.conf),
            mock.patch.object(su, "DATA_DIR", self.data),
            mock.patch.object(updater, "RELEASE_PUBLIC_KEY", pub),
            mock.patch.object(core, "load_state", side_effect=lambda: dict(self.state)),
            mock.patch.object(core, "get_status", side_effect=lambda: {k: {"running": v} for k, v in self.running.items()}),
            mock.patch.object(core, "stop_service"), mock.patch.object(core, "start_service"),
            mock.patch.object(su, "_health_check"), mock.patch.object(su, "_mariadb_upgrade"),
        ]
        self.mocks = {}
        for p in patches:
            m = p.start()
            self.mocks[p.attribute] = m
            self.addCleanup(p.stop)

    def publish(self, services, serial=1, min_app="1.0.0", seed=SEED, blobs=None, tamper=False):
        """Arma {url: bytes} con lista, firma y paquetes."""
        manifest = {"serial": serial, "min_app_version": min_app, "services": services}
        raw = json.dumps(manifest).encode()
        sig = sign_manifest(raw, serial, seed)
        if tamper:
            raw = raw.replace(b'"serial": %d' % serial, b'"serial": %d' % serial) + b" "
        files = {su.MANIFEST_URL: raw, su.SIG_URL: sig}
        files.update(blobs or {})
        return files

    def fake_installed(self, **versions):
        base = {k: None for k in su.SERVICE_IDS}
        base.update(versions)
        return mock.patch.object(su, "installed_versions", return_value=base)

    def tree(self):
        out = []
        for root, _, files in os.walk(self.bin):
            out += [os.path.relpath(os.path.join(root, f), self.bin) for f in files]
        return sorted(out)


class CheckUpdatesTests(Base):
    def test_lista_valida_se_acepta(self):
        blob = make_zip("php-8.4", {"php.exe": "x"})
        files = self.publish({"php-8.4": entry("php-8.4", "8.4.28", blob),
                              "nginx": entry("nginx", "1.30.8", b"n")})
        with self.fake_installed(**{"php-8.4": "8.4.27", "nginx": "1.30.8"}):
            ups = su.check_updates(make_opener(files))
        self.assertEqual([u["id"] for u in ups], ["php-8.4"])
        u = ups[0]
        self.assertTrue(u["is_patch"])
        self.assertFalse(u["needs_confirm"])
        self.assertEqual((u["installed"], u["available"]), ("8.4.27", "8.4.28"))
        self.assertEqual(su._last_serial(), 1)

    def test_mariadb_pide_confirmacion(self):
        files = self.publish({"mariadb": entry("mariadb", "11.8.10", b"m")})
        with self.fake_installed(mariadb="11.8.9"):
            ups = su.check_updates(make_opener(files))
        self.assertTrue(ups[0]["needs_confirm"])

    def test_firma_de_otra_clave_se_rechaza(self):
        files = self.publish({"nginx": entry("nginx", "1.30.9", b"n")}, seed=OTHER_SEED)
        with self.fake_installed(nginx="1.30.8"):
            self.assertEqual(su.check_updates(make_opener(files)), [])
        self.assertEqual(su._last_serial(), 0)

    def test_lista_alterada_se_rechaza(self):
        files = self.publish({"nginx": entry("nginx", "1.30.9", b"n")}, tamper=True)
        with self.fake_installed(nginx="1.30.8"):
            self.assertEqual(su.check_updates(make_opener(files)), [])

    def test_serial_menor_se_rechaza(self):
        su._record_serial(5)
        files = self.publish({"nginx": entry("nginx", "1.30.9", b"n")}, serial=4)
        with self.fake_installed(nginx="1.30.8"):
            self.assertEqual(su.check_updates(make_opener(files)), [])
        self.assertEqual(su._last_serial(), 5)

    def test_url_ajena_se_ignora(self):
        e = entry("nginx", "1.30.9", b"n")
        e["url"] = "https://evil.example.com/nginx.zip"
        files = self.publish({"nginx": e})
        with self.fake_installed(nginx="1.30.8"):
            self.assertEqual(su.check_updates(make_opener(files)), [])

    def test_min_app_version_mayor_se_ignora(self):
        files = self.publish({"nginx": entry("nginx", "1.30.9", b"n")}, min_app="99.0.0")
        with self.fake_installed(nginx="1.30.8"):
            self.assertEqual(su.check_updates(make_opener(files)), [])

    def test_sin_red_devuelve_lista_vacia(self):
        self.assertEqual(su.check_updates(make_opener({})), [])


class AutoPatchTests(unittest.TestCase):
    def upd(self, sid, cur, new):
        return {"id": sid, "installed": cur, "available": new}

    def test_solo_parches_de_php_de_la_misma_rama(self):
        ups = [self.upd("php-8.4", "8.4.27", "8.4.28"), self.upd("php-8.4", "8.4.27", "8.5.1"),
               self.upd("nginx", "1.30.7", "1.30.8"), self.upd("mariadb", "11.8.9", "11.8.10"),
               self.upd("composer", "2.8.1", "2.8.2"), self.upd("heidisql", "12.1", "12.2")]
        got = su.auto_patch_candidates(ups)
        self.assertEqual([(u["id"], u["available"]) for u in got], [("php-8.4", "8.4.28")])


class InstallTests(Base):
    def setUp(self):
        super().setUp()
        self.php_dir = os.path.join(self.bin, "php", "php-8.4")
        os.makedirs(self.php_dir)
        for name, data in (("php.exe", "viejo"), ("php.ini", "memory_limit=999M")):
            with open(os.path.join(self.php_dir, name), "w") as f:
                f.write(data)

    def update_for(self, sid, files, version="8.4.28", **kw):
        blob = make_zip(sid, files)
        upd = dict(entry(sid, version, blob), id=sid, label=su.LABELS[sid], available=version,
                   installed="8.4.27", is_patch=True, needs_confirm=False)
        upd.update(kw)
        return upd, make_opener({upd["url"]: blob})

    def read(self, *parts):
        with open(os.path.join(self.bin, *parts)) as f:
            return f.read()

    def test_instala_conserva_php_ini_y_deja_copia(self):
        upd, opener = self.update_for("php-8.4", {"php.exe": "nuevo", "php.ini": "default"})
        phases = []
        got = su.install_update(upd, progress=lambda p, f: phases.append((p, f)), opener=opener)
        self.assertEqual(got, "8.4.28")
        self.assertEqual(self.read("php", "php-8.4", "php.exe"), "nuevo")
        self.assertEqual(self.read("php", "php-8.4", "php.ini"), "memory_limit=999M")
        self.assertEqual(self.read(".service-backup", "php-8.4", "php.exe"), "viejo")
        self.assertFalse(os.path.exists(os.path.join(self.bin, ".staging", "php-8.4")))
        names = [p for p, _ in phases]
        self.assertEqual([p for p in dict.fromkeys(names)],
                         ["downloading", "verifying", "installing", "starting", "done"])
        self.assertTrue(all(0 <= f <= 1 for _, f in phases))
        self.assertEqual(su._load_installed()["versions"]["php-8.4"], "8.4.28")

    def test_reinicia_php_activo(self):
        self.running["php"] = True
        upd, opener = self.update_for("php-8.4", {"php.exe": "nuevo"})
        su.install_update(upd, opener=opener)
        self.mocks["stop_service"].assert_called_once_with("php")
        self.mocks["start_service"].assert_called_once_with("php")

    def test_php_no_activo_no_toca_procesos(self):
        self.state["php_version"] = "8.5"
        self.running["php"] = True
        upd, opener = self.update_for("php-8.4", {"php.exe": "nuevo"})
        su.install_update(upd, opener=opener)
        self.mocks["stop_service"].assert_not_called()
        self.mocks["start_service"].assert_not_called()

    def test_falla_al_iniciar_revierte(self):
        self.running["php"] = True
        self.mocks["_health_check"].side_effect = su.ServicesUpdateError("no abrió el puerto")
        upd, opener = self.update_for("php-8.4", {"php.exe": "nuevo"})
        with self.assertRaises(su.ServicesUpdateError) as ctx:
            su.install_update(upd, opener=opener)
        self.assertIn("no abrió el puerto", str(ctx.exception))
        self.assertEqual(self.read("php", "php-8.4", "php.exe"), "viejo")
        self.assertEqual(self.read("php", "php-8.4", "php.ini"), "memory_limit=999M")
        self.assertEqual(self.mocks["start_service"].call_count, 2)  # nuevo + restaurado
        self.assertNotIn("php-8.4", su._load_installed().get("versions", {}))

    def test_sha256_distinto_no_toca_bin(self):
        upd, opener = self.update_for("php-8.4", {"php.exe": "nuevo"}, sha256="0" * 64)
        before = self.tree()
        with self.assertRaises(su.ServicesUpdateError):
            su.install_update(upd, opener=opener)
        self.assertEqual(self.tree(), before)

    def test_zip_con_punto_punto_se_rechaza(self):
        blob = make_zip("php-8.4", {"php.exe": "x"})
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("php-8.4/php.exe", "x")
            z.writestr("php-8.4/../../evil.txt", "mal")
        blob = buf.getvalue()
        upd = dict(entry("php-8.4", "8.4.28", blob), id="php-8.4", available="8.4.28")
        before = self.tree()
        with self.assertRaises(su.ServicesUpdateError):
            su.install_update(upd, opener=make_opener({upd["url"]: blob}))
        self.assertEqual(self.tree(), before)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "evil.txt")))

    def test_url_ajena_se_rechaza(self):
        upd, _ = self.update_for("php-8.4", {"php.exe": "x"}, url="https://evil.example.com/p.zip")
        with self.assertRaises(su.ServicesUpdateError):
            su.install_update(upd, opener=make_opener({}))

    def test_mariadb_sin_confirmacion_no_instala(self):
        upd, opener = self.update_for("mariadb", {"mariadbd.exe": "x"}, version="11.8.10")
        before = self.tree()
        for confirm in (None, lambda: False):
            with self.assertRaises(su.ServicesUpdateError) as ctx:
                su.install_update(upd, confirm=confirm, opener=opener)
            self.assertIn("cancelada", str(ctx.exception))
        self.assertEqual(self.tree(), before)
        self.mocks["stop_service"].assert_not_called()

    def test_mariadb_confirmado_copia_datos_y_actualiza(self):
        os.makedirs(os.path.join(self.bin, "mariadb"))
        with open(os.path.join(self.bin, "mariadb", "mariadbd.exe"), "w") as f:
            f.write("viejo")
        os.makedirs(os.path.join(self.data, "mariadb", "db1"))
        with open(os.path.join(self.data, "mariadb", "db1", "t.frm"), "w") as f:
            f.write("datos")
        self.running["mariadb"] = True
        upd, opener = self.update_for("mariadb", {"mariadbd.exe": "nuevo"}, version="11.8.10",
                                      needs_confirm=True)
        su.install_update(upd, confirm=lambda: True, opener=opener)
        self.assertEqual(self.read("mariadb", "mariadbd.exe"), "nuevo")
        self.assertEqual(self.read(".service-backup", "mariadb-data", "db1", "t.frm"), "datos")
        self.mocks["_mariadb_upgrade"].assert_called_once()

    def test_heidisql_conserva_configuracion(self):
        folder = os.path.join(self.bin, "heidisql")
        os.makedirs(os.path.join(folder, "Backups"))
        with open(os.path.join(folder, "portable_settings.txt"), "w") as f:
            f.write("mis ajustes")
        with open(os.path.join(folder, "Backups", "a.sql"), "w") as f:
            f.write("copia")
        upd, opener = self.update_for("heidisql", {"heidisql.exe": "nuevo", "portable_settings.txt": "def"},
                                      version="12.2")
        su.install_update(upd, opener=opener)
        self.assertEqual(self.read("heidisql", "portable_settings.txt"), "mis ajustes")
        self.assertEqual(self.read("heidisql", "Backups", "a.sql"), "copia")
        self.assertEqual(su._load_installed()["versions"]["heidisql"], "12.2")

    def test_nginx_recrea_temp_y_logs(self):
        """Las carpetas vacías no viajan en el zip: sin temp/ y logs/ Nginx no arranca y la instalación se revertiría."""
        folder = os.path.join(self.bin, "nginx")
        os.makedirs(os.path.join(folder, "conf"))
        with open(os.path.join(folder, "nginx.exe"), "w") as f:
            f.write("viejo")
        upd, opener = self.update_for("nginx", {"nginx.exe": "nuevo", "conf/mime.types": "x"}, version="1.30.9")
        su.install_update(upd, opener=opener)
        self.assertEqual(self.read("nginx", "nginx.exe"), "nuevo")
        self.assertTrue(os.path.isdir(os.path.join(folder, "temp")))
        self.assertTrue(os.path.isdir(os.path.join(folder, "logs")))


if __name__ == "__main__":
    unittest.main()
