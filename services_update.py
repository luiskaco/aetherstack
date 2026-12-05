"""
AetherStack - Actualizaciones de servicios (solo biblioteca estándar).

Consulta una lista firmada de versiones (PHP, Nginx, MariaDB, Composer, HeidiSQL), compara con
lo instalado en bin/ y, a pedido, descarga, verifica e instala un servicio con vuelta atrás.

Seguridad (ADR-001, ADR-006, RNF-05):
  * La lista va firmada con Ed25519 (la misma clave del release). La firma cubre el serial y el
    SHA256 de los bytes crudos de la lista: no sirve reponer una lista vieja ni alterarla.
  * Un serial menor que el último visto se rechaza (anti-rollback).
  * Cada paquete se verifica contra el SHA256 de la lista ANTES de extraerlo.
  * Solo se aceptan URLs del release `services-latest`; las redirecciones solo pueden ir a hosts
    de GitHub (el release las sirve desde githubusercontent.com) y siempre por HTTPS. La integridad
    la garantiza la firma + el SHA256, no el host final.
  * Rutas del zip con '..', absolutas o con letra de unidad se rechazan antes de escribir nada.
  * Si algo falla tras tocar bin/, se restaura la copia anterior y se reinicia el servicio.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile

import core
import sigverify
import updater

MANIFEST_URL = "https://github.com/luiskaco/aetherstack/releases/download/services-latest/AetherStack-services.json"
SIG_URL = MANIFEST_URL + ".sig"
ALLOWED_URL_PREFIX = "https://github.com/luiskaco/aetherstack/releases/download/services-latest/"

# Rutas base: constantes del módulo para poder parchearlas en las pruebas
BIN_DIR = core.BIN_DIR
CONF_DIR = core.CONF_DIR
DATA_DIR = core.DATA_DIR
INSTALLED_FILE_NAME = "services-installed.json"

PHP_IDS = ("php-8.2", "php-8.3", "php-8.4", "php-8.5")
SERVICE_IDS = PHP_IDS + ("nginx", "mariadb", "composer", "heidisql")
LABELS = {
    "php-8.2": "PHP 8.2", "php-8.3": "PHP 8.3", "php-8.4": "PHP 8.4", "php-8.5": "PHP 8.5",
    "nginx": "Nginx", "mariadb": "MariaDB", "composer": "Composer", "heidisql": "HeidiSQL",
}

MAX_MANIFEST_BYTES = 256 * 1024
MAX_SIG_BYTES = 4096
MAX_PACKAGE_BYTES = 400 * 1024 * 1024
MAX_UNPACKED_BYTES = 2 * 1024 * 1024 * 1024
PHASES = ("downloading", "verifying", "installing", "starting", "done")

# Configuraciones del usuario que pasan del servicio viejo al nuevo (rutas relativas a su carpeta)
USER_CONFIG_FILES = {
    "php": ("php.ini",),
    "nginx": ("conf/nginx.conf",),
    "heidisql": ("portable_settings.txt", "Backups", "Snippets"),
}

_VERSION_RE = re.compile(r"^\d+(?:\.\d+){1,3}$")
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_USER_AGENT = "AetherStack-Services"


class ServicesUpdateError(Exception):
    """Error esperado de una actualización de servicios (mensaje apto para el usuario)."""


def signing_message(serial, sha256_hex):
    """Debe coincidir con tools/: ata la firma a un serial y a un contenido de lista."""
    return f"aetherstack-services\nserial={serial}\nsha256={sha256_hex}\n".encode("ascii")


# ---------------------------------------------------------------- utilidades de rutas y estado

def _dest_dir(service_id):
    """Carpeta de destino de un servicio dentro de bin/."""
    if service_id in PHP_IDS:
        return os.path.join(BIN_DIR, "php", service_id)
    return os.path.join(BIN_DIR, service_id)


def _staging_dir():
    return os.path.join(BIN_DIR, ".staging")


def _backup_dir():
    return os.path.join(BIN_DIR, ".service-backup")


def _installed_file():
    return os.path.join(CONF_DIR, INSTALLED_FILE_NAME)


def _load_installed():
    try:
        with open(_installed_file(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_installed(data):
    os.makedirs(CONF_DIR, exist_ok=True)
    tmp = _installed_file() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, _installed_file())


def _last_serial():
    value = _load_installed().get("last_serial", 0)
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _record_serial(serial):
    data = _load_installed()
    data["last_serial"] = serial
    _save_installed(data)


def _record_version(service_id, version):
    data = _load_installed()
    versions = data.get("versions")
    if not isinstance(versions, dict):
        versions = {}
    versions[service_id] = version
    data["versions"] = versions
    _save_installed(data)


# ---------------------------------------------------------------- versiones

def _parse_version(text):
    """'8.4.27' -> (8, 4, 27). Devuelve () si no es una versión válida."""
    if not isinstance(text, str) or not _VERSION_RE.match(text):
        return ()
    return tuple(int(p) for p in text.split("."))


def _run(cmd, cwd=None, timeout=15):
    """Ejecuta un comando sin ventana y devuelve (código, salida). (None, '') si no se pudo."""
    try:
        res = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, timeout=timeout, text=True, errors="ignore",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return res.returncode, res.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return None, ""


def _first_version(pattern, text):
    m = re.search(pattern, text or "")
    return m.group(1) if m else None


def installed_versions():
    """Versión instalada de cada servicio (None si no está o no se pudo leer)."""
    out = {}
    for sid in PHP_IDS:
        exe = os.path.join(_dest_dir(sid), "php.exe")
        out[sid] = None
        if os.path.isfile(exe):
            _, text = _run([exe, "-v"], cwd=os.path.dirname(exe))
            out[sid] = _first_version(r"PHP (\d+\.\d+\.\d+)", text)

    exe = os.path.join(_dest_dir("nginx"), "nginx.exe")
    out["nginx"] = None
    if os.path.isfile(exe):
        _, text = _run([exe, "-v"], cwd=os.path.dirname(exe))
        out["nginx"] = _first_version(r"nginx/(\d+\.\d+\.\d+)", text)

    exe = os.path.join(_dest_dir("mariadb"), "mariadbd.exe")
    out["mariadb"] = None
    if os.path.isfile(exe):
        _, text = _run([exe, "--version"], cwd=os.path.dirname(exe))
        out["mariadb"] = _first_version(r"Ver (\d+\.\d+\.\d+)", text)

    out["composer"] = None
    phar = os.path.join(_dest_dir("composer"), "composer.phar")
    php = os.path.join(_dest_dir("php-8.4"), "php.exe")
    if os.path.isfile(phar) and os.path.isfile(php):
        # Se ignora el sufijo (-dev, +hash): solo cuenta la parte numérica
        _, text = _run([php, phar, "--version", "--no-ansi"], cwd=os.path.dirname(phar))
        out["composer"] = _first_version(r"Composer version (\d+\.\d+\.\d+)", text)

    heidi = _load_installed().get("versions", {})
    value = heidi.get("heidisql") if isinstance(heidi, dict) else None
    out["heidisql"] = value if _parse_version(value) else None
    return out


# ---------------------------------------------------------------- red

def _is_github_host(url):
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (host == "github.com" or host.endswith(".githubusercontent.com"))


def _check_url(url):
    if not isinstance(url, str) or not url.startswith(ALLOWED_URL_PREFIX):
        raise ServicesUpdateError("La dirección de descarga no es del repositorio oficial: no se usa.")


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Solo sigue redirecciones HTTPS hacia hosts de GitHub."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _is_github_host(newurl):
            raise ServicesUpdateError("La descarga fue redirigida a un sitio no permitido.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _default_open(req, timeout=30):
    return urllib.request.build_opener(_SafeRedirect()).open(req, timeout=timeout)


def _open(url, opener):
    _check_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    resp = (opener or _default_open)(req, timeout=30)
    final = getattr(resp, "geturl", None)
    if callable(final):
        final_url = final()
        if isinstance(final_url, str) and final_url != url and not _is_github_host(final_url):
            resp.close()
            raise ServicesUpdateError("La descarga fue redirigida a un sitio no permitido.")
    return resp


def _fetch_bytes(url, limit, opener):
    with _open(url, opener) as resp:
        data = resp.read(limit + 1)
    if len(data) > limit:
        raise ServicesUpdateError("La respuesta del servidor es más grande de lo esperado.")
    return data


def _download(url, dest, limit, opener, progress_cb=None):
    """Descarga a `dest` con tope de tamaño; informa bytes recibidos."""
    received = 0
    with _open(url, opener) as resp, open(dest, "wb") as out:
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            received += len(chunk)
            if received > limit:
                raise ServicesUpdateError("La descarga supera el tamaño publicado: se descartó.")
            out.write(chunk)
            if progress_cb:
                progress_cb(received)
    return received


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- lista firmada

def _verify_and_parse_manifest(raw, sig_b64):
    """Verifica firma y serial de la lista cruda y devuelve el dict. Lanza ServicesUpdateError."""
    try:
        signature = base64.b64decode(sig_b64.strip(), validate=True)
    except Exception:
        raise ServicesUpdateError("El archivo de firma de la lista no es válido.")
    try:
        data = json.loads(raw.decode("utf-8"))
        serial = data["serial"]
    except Exception:
        raise ServicesUpdateError("La lista de servicios no es válida.")
    if not isinstance(serial, int) or isinstance(serial, bool) or serial < 0:
        raise ServicesUpdateError("La lista de servicios no es válida.")
    digest = hashlib.sha256(raw).hexdigest()
    if not sigverify.verify(bytes.fromhex(updater.RELEASE_PUBLIC_KEY), signing_message(serial, digest), signature):
        raise ServicesUpdateError("La firma de la lista de servicios no es válida: se ignora.")
    if serial < _last_serial():
        raise ServicesUpdateError("La lista de servicios es más vieja que la última vista: se ignora.")
    if not isinstance(data.get("services"), dict):
        raise ServicesUpdateError("La lista de servicios no es válida.")
    return data


def _valid_entry(entry):
    """True si la entrada de la lista tiene el formato esperado y una URL permitida."""
    if not isinstance(entry, dict):
        return False
    size = entry.get("size")
    return (bool(_parse_version(entry.get("version")))
            and isinstance(entry.get("url"), str) and entry["url"].startswith(ALLOWED_URL_PREFIX)
            and isinstance(entry.get("sha256"), str) and bool(_SHA256_RE.match(entry["sha256"]))
            and isinstance(size, int) and not isinstance(size, bool) and 0 < size <= MAX_PACKAGE_BYTES)


def check_updates(opener=None):
    """
    Devuelve las actualizaciones disponibles. Nunca lanza: sin red, con firma mala o con
    cualquier fallo devuelve [] (RF-08).
    """
    try:
        raw = _fetch_bytes(MANIFEST_URL, MAX_MANIFEST_BYTES, opener)
        sig = _fetch_bytes(SIG_URL, MAX_SIG_BYTES, opener).decode("ascii", errors="ignore")
        data = _verify_and_parse_manifest(raw, sig)
        try:
            _record_serial(data["serial"])
        except OSError:
            pass

        min_app = _parse_version(data.get("min_app_version")) or (0,)
        if min_app > (_parse_version(core.VERSION) or (0,)):
            return []

        installed = installed_versions()
        updates = []
        for sid in SERVICE_IDS:
            entry = data["services"].get(sid)
            if not _valid_entry(entry):
                continue
            current = installed.get(sid)
            # HeidiSQL sin versión anotada se ofrece; el resto solo si está instalado
            if current is None and sid != "heidisql":
                continue
            avail_t, cur_t = _parse_version(entry["version"]), _parse_version(current)
            if cur_t and avail_t <= cur_t:
                continue
            updates.append({
                "id": sid, "label": LABELS[sid], "installed": current, "available": entry["version"],
                "url": entry["url"], "sha256": entry["sha256"].lower(), "size": entry["size"],
                "is_patch": bool(cur_t) and avail_t[:2] == cur_t[:2],
                "needs_confirm": sid == "mariadb",
            })
        return updates
    except Exception:
        return []


def auto_patch_candidates(updates):
    """Parches automáticos (RF-13): solo PHP, misma rama menor y versión mayor."""
    out = []
    for upd in updates or []:
        if upd.get("id") not in PHP_IDS:
            continue
        cur, new = _parse_version(upd.get("installed")), _parse_version(upd.get("available"))
        if cur and new and new[:2] == cur[:2] and new > cur:
            out.append(upd)
    return out


# ---------------------------------------------------------------- zip

def _safe_member_parts(name, service_id):
    """Partes de la ruta dentro de la carpeta raíz del servicio, o None si es la propia raíz."""
    norm = name.replace("\\", "/")
    parts = [p for p in norm.split("/") if p not in ("", ".")]
    if (norm.startswith("/") or ".." in parts or any(":" in p for p in parts)
            or re.match(r"^[A-Za-z]:", norm)):
        raise ServicesUpdateError(f"El paquete contiene una ruta no válida: {name}")
    if not parts or parts[0] != service_id:
        raise ServicesUpdateError("El paquete no tiene la estructura esperada.")
    return parts[1:] or None


def _plan_zip(zf, service_id):
    """Valida TODAS las rutas antes de extraer. Devuelve [(info, partes)] y el tamaño total."""
    plan, total = [], 0
    for info in zf.infolist():
        parts = _safe_member_parts(info.filename, service_id)
        if info.is_dir() or not parts:
            continue
        total += info.file_size
        plan.append((info, parts))
    if not plan:
        raise ServicesUpdateError("El paquete está vacío.")
    if total > MAX_UNPACKED_BYTES:
        raise ServicesUpdateError("El paquete ocupa demasiado al descomprimirse.")
    return plan, total


def _extract(zf, plan, target):
    base = os.path.realpath(target)
    for info, parts in plan:
        dest = os.path.realpath(os.path.join(base, *parts))
        if os.path.commonpath([base, dest]) != base:
            raise ServicesUpdateError(f"El paquete contiene una ruta no válida: {info.filename}")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with zf.open(info) as src, open(dest, "wb") as out:
            shutil.copyfileobj(src, out)


# ---------------------------------------------------------------- servicio

def _process_name(service_id):
    """Nombre del servicio para core (start/stop) o None si no tiene proceso."""
    if service_id in PHP_IDS:
        return "php"
    return service_id if service_id in ("nginx", "mariadb") else None


def _is_active(service_id, state):
    """True si ese servicio está corriendo ahora (php-X solo cuenta si es la versión activa)."""
    name = _process_name(service_id)
    if not name:
        return False
    if name == "php" and f"php-{state.get('php_version')}" != service_id:
        return False
    try:
        return bool(core.get_status()[name]["running"])
    except Exception:
        return False


def _affects_process(service_id, state):
    """Si hay que detener/iniciar un proceso para tocar este servicio."""
    name = _process_name(service_id)
    return bool(name) and (name != "php" or f"php-{state.get('php_version')}" == service_id)


def _wait_port(port, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        if core.is_port_in_use(port):
            return True
        time.sleep(0.5)
    return False


def _health_check(service_id, was_active, state):
    """Comprueba que el servicio nuevo responde. Lanza ServicesUpdateError si no."""
    folder = _dest_dir(service_id)
    if service_id in PHP_IDS:
        code, text = _run([os.path.join(folder, "php.exe"), "-v"], cwd=folder)
        if code != 0:
            raise ServicesUpdateError("PHP nuevo no responde a 'php -v'.")
        if was_active and not _wait_port(state["php_port"]):
            raise ServicesUpdateError("PHP nuevo no abrió su puerto.")
    elif service_id == "nginx":
        code, text = _run([os.path.join(folder, "nginx.exe"), "-t", "-p", folder], cwd=folder)
        if code != 0:
            raise ServicesUpdateError("La configuración de Nginx no es válida con la versión nueva.")
        if was_active and not _wait_port(state["nginx_port"]):
            raise ServicesUpdateError("Nginx nuevo no abrió su puerto.")
    elif service_id == "mariadb":
        if was_active and not _wait_port(state["mariadb_port"]):
            raise ServicesUpdateError("MariaDB nuevo no abrió su puerto.")
        if not was_active:
            code, _ = _run([os.path.join(folder, "mariadbd.exe"), "--version"], cwd=folder)
            if code != 0:
                raise ServicesUpdateError("MariaDB nuevo no responde.")
    elif service_id == "composer":
        php = os.path.join(_dest_dir("php-8.4"), "php.exe")
        code, _ = _run([php, os.path.join(folder, "composer.phar"), "--version", "--no-ansi"], cwd=folder)
        if code != 0:
            raise ServicesUpdateError("Composer nuevo no responde.")
    elif service_id == "heidisql":
        if not os.path.isfile(os.path.join(folder, "heidisql.exe")):
            raise ServicesUpdateError("El paquete de HeidiSQL no trae heidisql.exe.")


def _mariadb_upgrade(state):
    """Ejecuta mariadb-upgrade contra el servidor ya iniciado (RF-12)."""
    folder = _dest_dir("mariadb")
    exe = os.path.join(folder, "mariadb-upgrade.exe")
    if not os.path.isfile(exe):
        raise ServicesUpdateError("El paquete de MariaDB no trae mariadb-upgrade.")
    code, text = _run([exe, "-h", "127.0.0.1", "-P", str(state["mariadb_port"]), "-u", "root"],
                      cwd=folder, timeout=600)
    if code != 0:
        raise ServicesUpdateError("mariadb-upgrade falló: " + (text.strip().splitlines() or ["sin detalle"])[-1])


def _copy_user_config(service_id, old_dir, new_dir):
    key = "php" if service_id in PHP_IDS else service_id
    for rel in USER_CONFIG_FILES.get(key, ()):
        src = os.path.join(old_dir, *rel.split("/"))
        dst = os.path.join(new_dir, *rel.split("/"))
        if os.path.isdir(src):
            shutil.copytree(src, dst, dirs_exist_ok=True)
        elif os.path.isfile(src):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)


def _dir_size(path):
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def _validate_update(update):
    if not isinstance(update, dict) or update.get("id") not in SERVICE_IDS:
        raise ServicesUpdateError("Servicio desconocido.")
    _check_url(update.get("url"))
    if not isinstance(update.get("sha256"), str) or not _SHA256_RE.match(update["sha256"]):
        raise ServicesUpdateError("La actualización no trae un SHA256 válido.")
    size = update.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_PACKAGE_BYTES:
        raise ServicesUpdateError("La actualización no trae un tamaño válido.")
    if not _parse_version(update.get("available")):
        raise ServicesUpdateError("La actualización no trae una versión válida.")


def install_update(update, progress=None, confirm=None, opener=None):
    """
    Descarga, verifica e instala una actualización (RF-09 a RF-12). Devuelve la versión instalada.
    Si algo falla después de tocar bin/, restaura la copia anterior y lanza ServicesUpdateError.
    """
    def emit(phase, fraction):
        if progress:
            try:
                progress(phase, max(0.0, min(1.0, fraction)))
            except Exception:
                pass

    _validate_update(update)
    sid = update["id"]
    version = update["available"]
    label = LABELS[sid]

    if sid == "mariadb":
        if confirm is None or not confirm():
            raise ServicesUpdateError("Actualización de MariaDB cancelada: hace falta confirmarla.")

    os.makedirs(BIN_DIR, exist_ok=True)
    needed = update["size"] * 3 + (_dir_size(os.path.join(DATA_DIR, "mariadb")) if sid == "mariadb" else 0)
    if shutil.disk_usage(BIN_DIR).free < needed:
        raise ServicesUpdateError(f"No hay espacio libre suficiente en disco para actualizar {label}.")

    staging_root = _staging_dir()
    staging = os.path.join(staging_root, sid)
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging_root, exist_ok=True)
    tmp_dir = tempfile.mkdtemp(dir=staging_root, prefix="dl-")
    try:
        # 1. Descarga (no toca bin/ más que .staging)
        emit("downloading", 0.0)
        zip_path = os.path.join(tmp_dir, "package.zip")
        try:
            received = _download(update["url"], zip_path, update["size"], opener,
                                 lambda n: emit("downloading", n / update["size"]))
        except ServicesUpdateError:
            raise
        except Exception as exc:
            raise ServicesUpdateError(f"No se pudo descargar {label}: {exc}")
        emit("downloading", 1.0)

        # 2. Verificación del paquete y de sus rutas
        emit("verifying", 0.0)
        if received != update["size"] or _sha256_file(zip_path) != update["sha256"].lower():
            raise ServicesUpdateError(f"El paquete de {label} no coincide con la lista firmada: se descartó.")
        try:
            zf = zipfile.ZipFile(zip_path)
        except zipfile.BadZipFile:
            raise ServicesUpdateError(f"El paquete de {label} no es un zip válido.")
        with zf:
            plan, unpacked = _plan_zip(zf, sid)
            if shutil.disk_usage(BIN_DIR).free < unpacked * 2:
                raise ServicesUpdateError(f"No hay espacio libre suficiente en disco para instalar {label}.")
            _extract(zf, plan, staging)
        dest = _dest_dir(sid)
        _copy_user_config(sid, dest, staging)
        emit("verifying", 1.0)

        # 3. Instalación con vuelta atrás
        _swap_in(sid, version, staging, dest, update, emit)
        return version
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        shutil.rmtree(staging, ignore_errors=True)


def _swap_in(sid, version, staging, dest, update, emit):
    """Detiene, respalda, reemplaza, inicia y comprueba. Revierte ante cualquier fallo."""
    label = LABELS[sid]
    state = core.load_state()
    manage = _affects_process(sid, state)
    name = _process_name(sid)
    was_active = _is_active(sid, state)
    backup = os.path.join(_backup_dir(), sid)
    data_src = os.path.join(DATA_DIR, "mariadb")
    data_backup = os.path.join(_backup_dir(), "mariadb-data")
    moved_old = placed_new = copied_data = False

    def rollback(reason):
        problems = []
        try:
            if manage:
                core.stop_service(name)
        except Exception:
            pass
        try:
            if placed_new:
                shutil.rmtree(dest, ignore_errors=False)
            if moved_old:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.move(backup, dest)
            if copied_data and sid == "mariadb":
                shutil.rmtree(data_src, ignore_errors=True)
                shutil.copytree(data_backup, data_src)
        except Exception as exc:
            problems.append(str(exc))
        try:
            if was_active and manage:
                core.start_service(name)
        except Exception as exc:
            problems.append(str(exc))
        if problems:
            raise ServicesUpdateError(f"No se pudo actualizar {label} ({reason}) y la vuelta atrás tuvo "
                                      f"problemas: {'; '.join(problems)}. Copia en bin/.service-backup/.")
        raise ServicesUpdateError(f"No se pudo actualizar {label}: {reason}. Se restauró la versión anterior.")

    try:
        emit("installing", 0.0)
        if manage:
            core.stop_service(name)
        if sid == "mariadb" and os.path.isdir(data_src):
            shutil.rmtree(data_backup, ignore_errors=True)
            shutil.copytree(data_src, data_backup)
            copied_data = True
        os.makedirs(_backup_dir(), exist_ok=True)
        if os.path.isdir(dest):
            shutil.rmtree(backup, ignore_errors=True)  # solo se conserva la última copia
            shutil.move(dest, backup)
            moved_old = True
        emit("installing", 0.5)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.move(staging, dest)
        placed_new = True
        # Las carpetas vacías no viajan en un zip: Nginx necesita temp/ y logs/ para arrancar y para "nginx -t"
        if sid == "nginx":
            for runtime_dir in ("temp", "logs"):
                os.makedirs(os.path.join(dest, runtime_dir), exist_ok=True)
        emit("installing", 1.0)

        emit("starting", 0.0)
        if was_active and manage:
            core.start_service(name)
        if sid == "mariadb":
            if not was_active:
                core.start_service("mariadb")
            _health_check(sid, True, state)
            _mariadb_upgrade(state)
            if not was_active:
                core.stop_service("mariadb")
        else:
            _health_check(sid, was_active, state)
        emit("starting", 1.0)
        _record_version(sid, version)
    except ServicesUpdateError as exc:
        rollback(str(exc))
    except Exception as exc:
        rollback(str(exc) or exc.__class__.__name__)
    emit("done", 1.0)
