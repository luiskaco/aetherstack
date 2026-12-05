# Requisitos (PRD): AetherStack

## 1. Visión del Producto
AetherStack es un entorno de desarrollo local ultraligero, 100% libre y portable para Windows, diseñado para desarrolladores PHP que buscan reemplazar herramientas lentas o con modelos de licencia invasivos (como Laragon o XAMPP).

---

## 2. Requisitos Funcionales (RF)

| ID | Requisito | Criterios de Aceptación |
|---|---|---|
| **RF-01** | Stack Web Completo | Nginx Web Server, PHP 8.4, PHP 8.5 y MariaDB portables sin instalación invasiva. |
| **RF-02** | Selector PHP en Caliente | Alternar entre PHP 8.4 y 8.5 de forma instantánea sin reiniciar manualmente los servicios. |
| **RF-03** | Creador Rápido de Laravel | Creación de proyecto vía Composer, configuración automática de base de datos en MariaDB y generación de `.env` y virtual host local. |
| **RF-04** | Creador Rápido de WordPress | Descarga y descompresión del núcleo oficial de WordPress, creación de base de datos y configuración automática de `wp-config.php`. |
| **RF-05** | Filtro Estricto de Proyectos | La pestaña "Mis Proyectos" solo lista aplicaciones verificadas de Laravel y WordPress, omitiendo carpetas o utilidades genéricas. |
| **RF-06** | Eliminación Integral | Opción de eliminar un proyecto borrando los archivos en disco, la base de datos asociada en MariaDB y su archivo Virtual Host. |
| **RF-07** | Configuración Global | Modal para cambiar la carpeta de proyectos raíz y los puertos de escucha de Nginx y MariaDB. |
| **RF-08** | Aviso de actualizaciones de servicios | CUANDO la app arranca y hay conexión, EL SISTEMA DEBE consultar la lista firmada de versiones de servicios (PHP, Nginx, MariaDB, Composer, HeidiSQL) y mostrar cuáles tienen versión nueva, con la versión instalada y la nueva. SI no hay conexión o falla la consulta, ENTONCES EL SISTEMA DEBE seguir funcionando sin mostrar error. |
| **RF-09** | Verificación de la lista y de cada paquete | EL SISTEMA DEBE rechazar una lista cuya firma Ed25519 no valide con la clave pública del release (ADR-001), y un paquete cuyo SHA256 no coincida con el de la lista. CUANDO algo se rechaza, ENTONCES EL SISTEMA NO DEBE modificar `bin/` y DEBE avisar al usuario. |
| **RF-10** | Instalación de un servicio con un clic | CUANDO el usuario confirma la actualización de un servicio, EL SISTEMA DEBE detener solo ese servicio, guardar una copia de su carpeta en `bin/.service-backup/`, instalar la versión nueva conservando las configuraciones del usuario (`php.ini`, `nginx.conf`, `my.ini`) y volver a iniciarlo si estaba activo. |
| **RF-11** | Vuelta atrás automática | SI la instalación falla o el servicio no inicia con la versión nueva, ENTONCES EL SISTEMA DEBE restaurar la copia anterior, volver a iniciar el servicio y mostrar el motivo. |
| **RF-12** | MariaDB siempre con confirmación y copia de datos | CUANDO se actualiza MariaDB, EL SISTEMA DEBE pedir confirmación explícita, copiar `data/mariadb` antes de instalar y ejecutar `mariadb-upgrade` después. EL SISTEMA NO DEBE actualizar MariaDB de forma automática. |
| **RF-13** | Parches de PHP automáticos (opcional) | CUANDO el usuario activa "instalar parches de PHP automáticamente" y la lista trae un parche de la misma rama (por ejemplo 8.4.27 a 8.4.28), EL SISTEMA DEBE instalarlo con el mismo proceso de RF-10 y RF-11 cuando el stack esté detenido. EL SISTEMA NO DEBE saltar de rama (8.4 a 8.5) ni de rama de Nginx de forma automática. La opción viene desactivada. |
| **RF-14** | Publicación de la lista por el autor | EL SISTEMA DEBE incluir una herramienta (`tools/`) que genere la lista de servicios a partir de una carpeta de paquetes, calcule los SHA256 y la firme con la clave del release, y una sección en `RUNBOOK.md` que explique cómo publicarla. |
| **RF-15** | Animación de descarga minimalista | CUANDO se descarga o instala un servicio, EL SISTEMA DEBE mostrar bajo la fila de ese servicio una barra fina con el porcentaje y la fase actual (Descargando, Verificando, Instalando, Listo), con movimiento suave. SI falla, ENTONCES la barra DEBE cambiar a rojo con el motivo en una línea. El resto de la interfaz DEBE seguir usable. |


---

## 3. Requisitos No Funcionales (RNF)

| ID | Requisito | Criterios de Aceptación |
|---|---|---|
| **RNF-01** | Cero Licencias / Mensajes | 100% código abierto y libre. Sin avisos de donación, licencias ni telemetría. |
| **RNF-02** | Rendimiento y Portabilidad | Todos los binarios residen en `bin/`. Consumo de RAM inferior a 120 MB en reposo. |
| **RNF-03** | Interfaz Material Design 3 | UI nativa basada en especificaciones de Material You / M3 en modo oscuro. |
| **RNF-04** | Compatibilidad de Puertos | MariaDB por defecto en puerto `3307` para evitar colisiones con Docker Desktop o WSL. |
| **RNF-05** | Actualizaciones de servicios seguras | Solo se instala lo firmado por el autor del release. La lista no incluye URLs fuera de `github.com/luiskaco/aetherstack/releases/download/`. Una instalación hecha con versiones anteriores de la app sigue funcionando (ADR-002). |
