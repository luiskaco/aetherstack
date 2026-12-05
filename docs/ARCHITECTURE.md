# Arquitectura: AetherStack

## Diseño del sistema


### 1. Arquitectura General
AetherStack sigue una arquitectura desacoplada y orientada a procesos portables sobre el sistema operativo Windows.

```
┌────────────────────────────────────────────────────────┐
│          AetherStack App (Material Design 3)          │
│                [app.py / CustomTkinter]                │
└───────────────────────────┬────────────────────────────┘
                            │
                            ▼
┌────────────────────────────────────────────────────────┐
│            Core Engine Orchestrator [core.py]          │
└───────┬───────────────────┼────────────────────┬───────┘
        │                   │                    │
        ▼                   ▼                    ▼
┌──────────────┐    ┌──────────────┐     ┌──────────────┐
│  Nginx 1.31  │    │  PHP FastCGI │     │ MariaDB 11.8 │
│  [Port: 80]  │    │ (8.4 / 8.5)  │     │ [Port: 3307] │
└───────┬──────┘    └───────┬──────┘     └───────┬──────┘
        │                   │                    │
        ▼                   ▼                    ▼
┌───────────────────────────────────────────────────────┐
│   Carpeta de Proyectos Local (configurable)          │
│          [Laravel Apps / WordPress Sites]             │
└───────────────────────────────────────────────────────┘
```

---

### 2. Componentes Clave

1. **`app.py`:** Interfaz gráfica nativa con tokens de diseño Material 3, hilos en segundo plano para evitar bloqueos y comunicación directa con el motor.
2. **`core.py`:** Administra el ciclo de vida de los procesos (`start`, `stop`, `switch_php`), la detección de puertos, la creación de Virtual Hosts Nginx y la gestión de bases de datos.
3. **`conf/nginx.conf`:** Enrutador maestro con directivas optimizadas para Laravel (`public/`) y WordPress (URLs amigables / permalinks).
4. **`conf/my.ini`:** Configuración de MariaDB con juego de caracteres `utf8mb4_unicode_ci` y puerto aislado `3307`.

## Especificaciones técnicas


### 1. Runtimes y Binarios

| Componente | Versión | Tipo / Compilación | Ruta Relativa |
|---|---|---|---|
| **Nginx** | 1.31.10 (mainline) | Windows x86/x64 | `bin/nginx/nginx.exe` |
| **PHP 8.4** | 8.4.28 | NTS Visual C++ 2022 x64 | `bin/php/php-8.4/php.exe` |
| **PHP 8.5** | 8.5.13 | NTS Visual C++ 2022 x64 | `bin/php/php-8.5/php.exe` |
| **MariaDB** | 11.8.10 | Win64 AMD64 | `bin/mariadb/mariadbd.exe` |
| **Composer** | 2.x | Phar Portable | `bin/composer/composer.phar` |

---

### 2. Puertos y Protocolos

- **Puerto HTTP Web:** `80` (personalizable en `state.json`)
- **Puerto PHP FastCGI:** `9000` (`127.0.0.1:9000`)
- **Puerto MariaDB (MySQL):** `3307` (`127.0.0.1:3307`)

---

### 3. Extensiones PHP Preactivadas
- `curl`, `mbstring`, `openssl`, `pdo_mysql`, `mysqli`
- `gd`, `intl`, `zip`, `fileinfo`, `exif`
- `pdo_sqlite`, `sqlite3`, `bz2`
- `Zend OPcache` (aceleración en memoria)

---

## Actualizaciones de servicios (RF-08 a RF-15)

Los binarios de `bin/` (PHP, Nginx, MariaDB, Composer, HeidiSQL) se actualizan por un canal propio, separado del actualizador de código. El actualizador de código nunca toca `bin/` (ADR-002) y no cambia.

```
 Autor (tu PC)                          GitHub Releases                 App del usuario
┌──────────────────────┐   gh release   ┌───────────────────────┐        ┌──────────────────┐
│ tools/build_services │ ─────────────▶ │ tag "services-latest" │ ◀───── │ services_update  │
│ _manifest.py         │   upload       │  AetherStack-services │  HTTPS │ .py              │
│ (paquetes + lista    │                │  .json + .json.sig    │        │ 1 consulta       │
│  firmada Ed25519)    │                │  AetherStack-svc-*.zip│        │ 2 verifica firma │
└──────────────────────┘                └───────────────────────┘        │ 3 descarga+SHA256│
                                                                         │ 4 instala/revierte│
                                                                         └────────┬─────────┘
                                                                                  ▼
                                                                    app.py (fila + barra de progreso)
```

### Componentes
| Parte | Qué hace | Requisitos |
|---|---|---|
| `tools/build_services_manifest.py` | Toma una carpeta de zips, calcula tamaño y SHA256, arma la lista con un número de serie creciente y la firma con la clave del release. Deja `AetherStack-services.json` y `.json.sig` en `dist/`. | RF-14 |
| Release `services-latest` (GitHub) | Un release fijo cuyos archivos se reemplazan con `gh release upload --clobber`. URL estable, sin llamar a la API. | RF-08, RF-14 |
| `services_update.py` (módulo nuevo, solo biblioteca estándar) | Consulta la lista, verifica firma y serie, compara con lo instalado, descarga con progreso, instala y revierte. Reutiliza `sigverify.py` y `downloads.py`. | RF-08 a RF-13 |
| `core.py` | Ya sabe iniciar y detener cada servicio por separado (`start_service` / `stop_service`) y leer la versión instalada. Suma la opción `auto_php_patches` (apagada) en `state.json`. | RF-10, RF-13 |
| `app.py` | Indicador discreto "Actualizaciones" y, bajo cada fila de servicio, botón "Actualizar" y la barra fina de progreso. Casilla de parches automáticos en Configuración. | RF-08, RF-10, RF-13, RF-15 |
| `RUNBOOK.md` | Sección nueva "Publicar actualizaciones de servicios". | RF-14 |

### Formato de la lista (`AetherStack-services.json`)
```json
{
  "serial": 3,
  "min_app_version": "1.2.7",
  "services": {
    "php-8.4":  {"version": "8.4.28", "url": "https://github.com/luiskaco/aetherstack/releases/download/services-latest/AetherStack-svc-php-8.4.28.zip", "sha256": "…", "size": 31457280},
    "nginx":    {"version": "1.30.8",  "url": "…", "sha256": "…", "size": 2775867},
    "mariadb":  {"version": "11.8.10", "url": "…", "sha256": "…", "size": 90000000}
  }
}
```
La firma cubre `aetherstack-services`, el `serial` y el SHA256 de la lista. Un `serial` menor que el último visto se rechaza: nadie puede reponer una lista vieja para forzar una versión con fallos. Cada paquete es un zip con la carpeta del servicio ya armada, igual que en `bin/`.

### Flujo de una actualización (RF-09 a RF-11)
1. Descarga el zip a una carpeta temporal y comprueba tamaño y SHA256. No sigue si no coincide.
2. Revisa las rutas del zip (sin `..`, sin rutas absolutas) y que haya espacio en disco.
3. Extrae a `bin/.staging/<servicio>/` y copia ahí las configuraciones del usuario (`php.ini`; `nginx.conf` se regenera sola).
4. Detiene solo ese servicio. Mueve `bin/<servicio>` a `bin/.service-backup/<servicio>/` y pone la carpeta nueva en su lugar.
5. Inicia el servicio y comprueba que responde (puerto abierto, `php -v`, `nginx -t`).
6. Si algo falla en los pasos 4 o 5, restaura la copia, reinicia y muestra el motivo (RF-11). Se conserva solo la última copia de cada servicio.

MariaDB suma, antes del paso 4, la confirmación explícita y la copia de `data/mariadb`, y, después del paso 5, `mariadb-upgrade` (RF-12). Nunca corre sola.

### Parches automáticos de PHP (RF-13)
Con la casilla activa, al arrancar la app y con el stack detenido, aplica solo parches de la misma rama menor (8.4.27 a 8.4.28). Nunca cambia de rama ni toca Nginx o MariaDB.

### Animación (RF-15)
Barra de 4 px bajo la fila del servicio, con el porcentaje y la fase en texto pequeño. Avanza con suavizado entre porcentajes y pulsa levemente mientras instala. Al terminar muestra "Listo" en verde y se oculta a los 3 segundos; si falla, queda en rojo con el motivo.

### Compatibilidad y riesgos
- **Versiones ya instaladas (ADR-002):** los archivos nuevos llevan el prefijo `AetherStack-services-`, distinto de `AetherStack-update-`. Las versiones antiguas no los ven y no pueden romperse. El módulo nuevo entra por el actualizador de código, que ya acepta módulos nuevos en la raíz; `test_compat.py` lo comprueba.
- **Archivos en uso en Windows:** si un antivirus o un proceso bloquea la carpeta, el paso 4 falla y se revierte (RF-11).
- **HeidiSQL:** su ejecutable no trae número de versión. La versión instalada se anota en `conf/services-installed.json` al instalar.
- **Clave de firma:** es la misma de los releases (ADR-001). Si se filtra, afecta a ambos canales.
- **Datos:** `data/` y `conf/` nunca se sobrescriben, salvo la copia de MariaDB que el flujo hace a propósito.
