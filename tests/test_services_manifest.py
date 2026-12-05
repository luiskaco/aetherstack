"""Pruebas de tools/build_services_manifest.py (sin red, con clave temporal)."""
import base64
import hashlib
import json
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, "tools"))
import sigverify  # noqa: E402
import updater  # noqa: E402
import sign_release  # noqa: E402
import build_services_manifest as bsm  # noqa: E402


def make_zip(path, entries):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)


class ServicesManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        self.seed = bytes(range(32))
        key_file = os.path.join(self.root, "release.key")
        with open(key_file, "w", encoding="ascii") as f:
            f.write(self.seed.hex() + "\n")
        self.pub = sign_release.public_key_from_seed(self.seed)
        for p in (mock.patch.dict(os.environ, {"AETHERSTACK_SIGNING_KEY": key_file}),
                  mock.patch.object(updater, "RELEASE_PUBLIC_KEY", self.pub.hex()),
                  mock.patch.object(bsm, "personal_needles", lambda: {"usuario de Windows": "zz-user-test"})):
            p.start()
            self.addCleanup(p.stop)
        self.zips = os.path.join(self.root, "zips")
        os.makedirs(self.zips)
        make_zip(os.path.join(self.zips, "AetherStack-svc-php-8.4-8.4.12.zip"), {"php-8.4/php.exe": b"x"})
        make_zip(os.path.join(self.zips, "AetherStack-svc-nginx-1.28.0.zip"), {"nginx/nginx.exe": b"y"})
        self.out = os.path.join(self.root, "out")

    def build(self, serial=3):
        return bsm.build(self.zips, serial, "1.2.6", self.out)

    def test_manifest_and_signature_valid(self):
        manifest_path, sig_path = self.build(7)
        with open(manifest_path, "rb") as f:
            raw = f.read()
        data = json.loads(raw)
        self.assertEqual(data["serial"], 7)
        self.assertEqual(data["min_app_version"], "1.2.6")
        self.assertEqual(set(data["services"]), {"php-8.4", "nginx"})
        svc = data["services"]["php-8.4"]
        self.assertEqual(svc["version"], "8.4.12")
        self.assertEqual(svc["url"], bsm.URL_PREFIX + "AetherStack-svc-php-8.4-8.4.12.zip")
        zpath = os.path.join(self.zips, "AetherStack-svc-php-8.4-8.4.12.zip")
        with open(zpath, "rb") as f:
            self.assertEqual(svc["sha256"], hashlib.sha256(f.read()).hexdigest())
        self.assertEqual(svc["size"], os.path.getsize(zpath))
        with open(sig_path, "r", encoding="ascii") as f:
            sig = base64.b64decode(f.read().strip())
        msg = f"aetherstack-services\nserial=7\nsha256={hashlib.sha256(raw).hexdigest()}\n".encode("ascii")
        self.assertEqual(bsm.signing_message(7, hashlib.sha256(raw).hexdigest()), msg)
        self.assertTrue(sigverify.verify(self.pub, msg, sig))

    def test_tampered_byte_invalidates(self):
        manifest_path, sig_path = self.build(2)
        with open(manifest_path, "rb") as f:
            raw = bytearray(f.read())
        raw[10] ^= 0x01
        with open(sig_path, "r", encoding="ascii") as f:
            sig = base64.b64decode(f.read().strip())
        msg = bsm.signing_message(2, hashlib.sha256(bytes(raw)).hexdigest())
        self.assertFalse(sigverify.verify(self.pub, msg, sig))

    def test_invalid_id_fails(self):
        make_zip(os.path.join(self.zips, "AetherStack-svc-redis-7.0.zip"), {"redis/redis.exe": b"z"})
        with self.assertRaises(SystemExit):
            self.build()

    def test_wrong_root_folder_fails(self):
        make_zip(os.path.join(self.zips, "AetherStack-svc-nginx-1.28.0.zip"), {"otra/nginx.exe": b"y"})
        with self.assertRaises(SystemExit):
            self.build()

    def test_key_mismatch_fails(self):
        with mock.patch.object(updater, "RELEASE_PUBLIC_KEY", "00" * 32):
            with self.assertRaises(SystemExit):
                self.build()

    def test_invalid_serial_fails(self):
        for bad in ("0", "-1", "abc", "1.5", ""):
            with self.assertRaises(SystemExit, msg=bad):
                bsm.main(["build", self.zips, "--serial", bad, "--out", self.out])

    def make_source(self):
        src = os.path.join(self.root, "src")
        for rel, data in {
            "php.exe": b"MZ",
            "php.ini": b"memory_limit=256M\n",
            "data/db.sql": b"secreto",
            "logs/error.log": b"log",
            "app.log": b"log",
            "mod.pyc": b"pyc",
            "Backups/old.sql": b"bk",
            "tabs.ini": b"t",
            "ext/x.dll": b"dll",
        }.items():
            path = os.path.join(src, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        return src

    def test_pack_excludes_state_and_uses_root_folder(self):
        src = self.make_source()
        out = os.path.join(self.root, "pk")
        zpath = bsm.pack("php-8.4", "8.4.12", src, out)
        with zipfile.ZipFile(zpath) as z:
            names = set(z.namelist())
        self.assertEqual(names, {"php-8.4/php.exe", "php-8.4/php.ini", "php-8.4/ext/x.dll"})

    def test_pack_fails_with_personal_data(self):
        src = self.make_source()
        with open(os.path.join(src, "php.ini"), "w") as f:
            f.write("error_log=C:/Users/zz-user-test/php.log\n")
        with self.assertRaises(SystemExit):
            bsm.pack("php-8.4", "8.4.12", src, os.path.join(self.root, "pk"))
        self.assertFalse(os.path.exists(os.path.join(self.root, "pk", "AetherStack-svc-php-8.4-8.4.12.zip")))

    def test_pack_invalid_id_fails(self):
        with self.assertRaises(SystemExit):
            bsm.pack("php-7.4", "7.4.0", self.make_source(), os.path.join(self.root, "pk"))


if __name__ == "__main__":
    unittest.main()
