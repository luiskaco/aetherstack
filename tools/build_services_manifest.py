"""
AetherStack - Publicación de actualizaciones de servicios (solo para quien publica).

Uso:
    python tools/build_services_manifest.py pack php-8.4 8.4.12 C:/ruta/php-8.4.12 [--out dist/services]
    python tools/build_services_manifest.py build dist/services --serial 3 [--min-app-version 1.2.6] [--out dist]

`pack` crea AetherStack-svc-<id>-<version>.zip con UNA carpeta raíz = id, excluyendo estado
del usuario y escaneando datos personales. `build` lee esos zips, calcula SHA256 y tamaño,
escribe AetherStack-services.json y lo firma (AetherStack-services.json.sig, Ed25519 base64).

La firma cubre: "aetherstack-services\\nserial=<N>\\nsha256=<sha256 del json>\\n".
El verificador de la app (otro módulo) debe usar exactamente este mensaje.
"""
import argparse
import base64
import getpass
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import zipfile

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import updater  # clave pública esperada (RELEASE_PUBLIC_KEY)
import sign_release  # firma Ed25519 (clave privada fuera del repositorio)

VALID_IDS = ("php-8.2", "php-8.3", "php-8.4", "php-8.5", "nginx", "mariadb", "composer", "heidisql")
MANIFEST_NAME = "AetherStack-services.json"
RELEASE_TAG = "services-latest"
URL_PREFIX = "https://github.com/luiskaco/aetherstack/releases/download/services-latest/"
PKG_PREFIX = "AetherStack-svc-"

SKIP_DIR_NAMES = {"data", "logs", "__pycache__", ".git"}
SKIP_EXTS = {".log", ".pyc"}
SKIP_REL_PREFIXES = ("Backups/",)  # relativo a la carpeta origen (bin/heidisql/Backups/)
SKIP_FILE_NAMES = {"tabs.ini"}
MAX_SCAN_BYTES = 60_000_000
DRIVE_PATH_RE = re.compile(rb"(?<![A-Za-z0-9])[A-Za-z]:[\\/][^\s\"']{2,}")
VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]*$")


def fail(msg):
    sys.exit(f"ERROR: {msg}")


def validate_id(service_id):
    if service_id not in VALID_IDS:
        fail(f"id de servicio inválido '{service_id}'. Válidos: {', '.join(VALID_IDS)}")


def validate_version(version):
    if not VERSION_RE.match(version or ""):
        fail(f"versión inválida '{version}' (solo letras, números, '.', '_', '+', '-').")


def package_name(service_id, version):
    return f"{PKG_PREFIX}{service_id}-{version}.zip"


def positive_int(value):
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError(f"serial inválido '{value}': debe ser un entero positivo")
    if n < 1 or str(n) != str(value).strip().lstrip("+"):
        raise argparse.ArgumentTypeError(f"serial inválido '{value}': debe ser un entero positivo")
    return n


def run_git(*args):
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, cwd=BASE_DIR).stdout.strip()
    except OSError:
        return ""


def personal_needles():
    return {
        "usuario de Windows": getpass.getuser(),
        "email de git": run_git("config", "user.email"),
        "nombre del equipo": socket.gethostname(),
    }


def looks_binary(data):
    return b"\x00" in data[:8192]


def scan_bytes(name, data, needles):
    """Devuelve (problemas, avisos) para el contenido de un archivo de texto."""
    problems, warnings = [], []
    if looks_binary(data) or len(data) > MAX_SCAN_BYTES:
        return problems, warnings
    low = data.lower()
    for label, value in needles.items():
        if value and value.encode("utf-8", "ignore").lower() in low:
            problems.append(f"{label} dentro de {name}")
    if os.path.basename(name).lower().endswith((".ini", ".conf")):
        m = DRIVE_PATH_RE.search(data)
        if m:
            warnings.append(f"ruta con letra de unidad en {name}: {m.group(0)[:60].decode('utf-8', 'replace')}")
    return problems, warnings


def iter_source(src):
    for cur, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIR_NAMES)
        for name in sorted(files):
            if os.path.splitext(name)[1].lower() in SKIP_EXTS or name.lower() in SKIP_FILE_NAMES:
                continue
            abs_path = os.path.join(cur, name)
            rel = os.path.relpath(abs_path, src).replace("\\", "/")
            if rel.startswith(SKIP_REL_PREFIXES):
                continue
            yield abs_path, rel


def pack(service_id, version, src, out_dir):
    validate_id(service_id)
    validate_version(version)
    if not os.path.isdir(src):
        fail(f"la carpeta de origen no existe: {src}")
    needles = personal_needles()
    problems, warnings, entries = [], [], []
    for abs_path, rel in iter_source(src):
        entries.append((abs_path, rel))
        if os.path.getsize(abs_path) > MAX_SCAN_BYTES:
            continue
        with open(abs_path, "rb") as f:
            p, w = scan_bytes(rel, f.read(), needles)
        problems += p
        warnings += w
    if problems:
        print("EMPAQUETADO ABORTADO. Se encontró:")
        for p in problems:
            print("  -", p)
        sys.exit(1)
    if not entries:
        fail("la carpeta de origen no tiene archivos empaquetables.")
    for w in warnings:
        print("AVISO:", w, "(revisa que no sea del equipo de quien publica)")
    os.makedirs(out_dir, exist_ok=True)
    out_zip = os.path.join(out_dir, package_name(service_id, version))
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for abs_path, rel in entries:
            zf.write(abs_path, f"{service_id}/{rel}")
    print(f"OK: {out_zip}\n    {len(entries)} archivos, {os.path.getsize(out_zip) // 1024} KB")
    return out_zip


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_package_name(filename):
    """AetherStack-svc-<id>-<version>.zip -> (id, version). Aborta si el nombre no es válido."""
    if not (filename.startswith(PKG_PREFIX) and filename.endswith(".zip")):
        fail(f"nombre de paquete inesperado: {filename}")
    body = filename[len(PKG_PREFIX):-len(".zip")]
    for service_id in sorted(VALID_IDS, key=len, reverse=True):
        if body.startswith(service_id + "-"):
            version = body[len(service_id) + 1:]
            validate_version(version)
            return service_id, version
    fail(f"id de servicio inválido en '{filename}'. Válidos: {', '.join(VALID_IDS)}")


def check_zip_root(path, service_id):
    try:
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n]
    except zipfile.BadZipFile:
        fail(f"{os.path.basename(path)} no es un zip válido.")
    files = [n for n in names if not n.endswith("/")]
    if not files:
        fail(f"{os.path.basename(path)} está vacío.")
    for n in names:
        parts = n.replace("\\", "/").split("/")
        if n.startswith(("/", "\\")) or ".." in parts or (len(parts[0]) == 2 and parts[0][1] == ":"):
            fail(f"{os.path.basename(path)} contiene una ruta insegura: {n}")
        if parts[0] != service_id:
            fail(f"{os.path.basename(path)} debe tener una única carpeta raíz '{service_id}/' (hay '{n}').")


def load_seed_checked():
    """Carga la clave y exige que coincida con RELEASE_PUBLIC_KEY de updater.py."""
    seed = sign_release.load_seed()
    if sign_release.public_key_from_seed(seed).hex() != updater.RELEASE_PUBLIC_KEY:
        sys.exit("La clave de firma no coincide con RELEASE_PUBLIC_KEY de updater.py.")
    return seed


def signing_message(serial, sha256_hex):
    return f"aetherstack-services\nserial={serial}\nsha256={sha256_hex}\n".encode("ascii")


def default_min_app_version():
    with open(os.path.join(BASE_DIR, "core.py"), "r", encoding="utf-8") as f:
        m = re.search(r'^VERSION\s*=\s*"([^"]+)"', f.read(), re.M)
    if not m:
        fail("no se pudo leer VERSION de core.py; indica --min-app-version.")
    return m.group(1)


def build(zips_dir, serial, min_app_version, out_dir):
    if not os.path.isdir(zips_dir):
        fail(f"la carpeta de zips no existe: {zips_dir}")
    services = {}
    zip_files = []
    for filename in sorted(os.listdir(zips_dir)):
        if not (filename.startswith(PKG_PREFIX) and filename.endswith(".zip")):
            continue
        service_id, version = parse_package_name(filename)
        if service_id in services:
            fail(f"hay más de un zip para '{service_id}'; deja solo uno en la carpeta.")
        path = os.path.join(zips_dir, filename)
        check_zip_root(path, service_id)
        services[service_id] = {
            "version": version,
            "url": URL_PREFIX + filename,
            "sha256": sha256_file(path),
            "size": os.path.getsize(path),
        }
        zip_files.append(path)
    if not services:
        fail(f"no hay zips {PKG_PREFIX}<id>-<version>.zip en {zips_dir}")
    seed = load_seed_checked()
    manifest = {"serial": serial, "min_app_version": min_app_version, "services": services}
    os.makedirs(out_dir, exist_ok=True)
    manifest_path = os.path.join(out_dir, MANIFEST_NAME)
    with open(manifest_path, "wb") as f:
        f.write((json.dumps(manifest, indent=2, ensure_ascii=True) + "\n").encode("ascii"))
    # El hash se calcula sobre los bytes tal cual quedaron en disco (los que se publican)
    signature = sign_release.sign(seed, signing_message(serial, sha256_file(manifest_path)))
    sig_path = manifest_path + ".sig"
    with open(sig_path, "w", encoding="ascii", newline="\n") as f:
        f.write(base64.b64encode(signature).decode("ascii") + "\n")
    print(f"OK: {manifest_path}\n    firma: {sig_path}\n    serial {serial}, {len(services)} servicio(s):")
    for sid, info in sorted(services.items()):
        print(f"      {sid} {info['version']}  {info['size'] // 1024} KB")
    to_upload = " ".join(f'"{p}"' for p in zip_files + [manifest_path, sig_path])
    print("\nPrimera vez (crea el release SIN marcarlo como latest):")
    print(f'  gh release create {RELEASE_TAG} --latest=false --title "Servicios" '
          f'--notes "Paquetes de servicios de AetherStack"')
    print("Subir o actualizar los archivos:")
    print(f"  gh release upload {RELEASE_TAG} {to_upload} --clobber")
    return manifest_path, sig_path


def main(argv=None):
    parser = argparse.ArgumentParser(description="Publicación de actualizaciones de servicios de AetherStack")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_pack = sub.add_parser("pack", help="empaqueta la carpeta de un servicio")
    p_pack.add_argument("id")
    p_pack.add_argument("version")
    p_pack.add_argument("source")
    p_pack.add_argument("--out", default=os.path.join("dist", "services"))
    p_build = sub.add_parser("build", help="genera y firma la lista de servicios")
    p_build.add_argument("zips_dir")
    p_build.add_argument("--serial", type=positive_int, required=True)
    p_build.add_argument("--min-app-version", default=None)
    p_build.add_argument("--out", default="dist")
    args = parser.parse_args(argv)
    if args.cmd == "pack":
        pack(args.id, args.version, args.source, args.out)
    else:
        build(args.zips_dir, args.serial, args.min_app_version or default_min_app_version(), args.out)


if __name__ == "__main__":
    main()
