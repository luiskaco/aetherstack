"""
AetherStack - Dribbble SaaS Dashboard Theme (Modo Oscuro Puro y Estable)
Diseño sólido, sin parpadeos ni conmutaciones involuntarias de tema.
"""
import os
import sys
import math
import subprocess
import threading
import webbrowser
try:
    import customtkinter as ctk
except ImportError:
    # Con pythonw.exe no hay consola: sin este aviso la app se cerraría sin explicación
    import tkinter
    from tkinter import messagebox
    _root = tkinter.Tk()
    _root.withdraw()
    messagebox.showerror(
        "AetherStack",
        "Falta instalar las dependencias de Python.\n"
        "Missing Python dependencies.\n\n"
        "Abre una terminal en la carpeta de AetherStack y ejecuta / "
        "Open a terminal in the AetherStack folder and run:\n\n"
        "python -m pip install -r requirements.txt")
    sys.exit(1)
import tkinter as tk
from tkinter import filedialog, font as tkfont
import core
import updater
import vhosts
import tray
import single_instance
import i18n
from i18n import t
try:
    import services_update
except ImportError:  # el módulo de actualización de servicios puede no estar; la app arranca igual
    services_update = None

# Fijar Modo Oscuro estricto a nivel de toolkit para evitar que Windows o callbacks re-rendericen en blanco
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

# Tokens exactos de la imagen adaptados a Modo Oscuro de alto contraste
BG_MAIN = "#0B0F19"             # Fondo principal oscuro profundo
BG_SIDEBAR = "#111827"          # Panel derecho (Sidebar de detalles)
BG_RAIL = "#1E293B"             # Rail lateral izquierdo
RAIL_ACTIVE = "#2563EB"         # Azul vibrante activo en rail
RAIL_ICON_MUTED = "#94A3B8"     # Iconos inactivos del rail
BG_CARD = "#161F30"             # Tarjetas principales (Surface elevada)
BG_CARD_HIGHLIGHT = "#1D4ED8"   # Tarjeta Nginx destacada
BG_ROW = "#111827"              # Filas de proyectos
BORDER = "#1E293B"              # Bordes sutiles
TEXT_DARK = "#F8FAFC"           # Títulos en blanco suave
TEXT_MUTED = "#94A3B8"          # Texto secundario
SEARCH_BG = "#161F30"           # Fondo de buscador
BTN_SEC_BG = "#1E293B"          # Botones secundarios
BTN_SEC_HOVER = "#334155"
BTN_SEC_TEXT = "#F8FAFC"
PROGRESS_BG = "#1E293B"

GREEN_SUCCESS = "#10B981"
RED_ERROR = "#EF4444"
AMBER_WARN = "#F59E0B"
SWITCH_OFF_NEUTRAL = "#475569"   # Riel neutro del interruptor apagado
DOT_OFF_NEUTRAL = "#64748B"      # Punto de estado neutro cuando está detenido
ACCENT_BLUE = "#2563EB"
ACCENT_TEXT = "#60A5FA"          # Azul claro para texto sobre fondos oscuros (contraste 7:1)
TEXT_STATUS_OFF = "#CBD5E1"     # Texto de badges apagados (contraste 12:1)
TOOLTIP_BG = "#0F172A"
TOOLTIP_BORDER = "#334155"

# Textos bilingües de UX del dashboard (ES/EN, en línea con i18n)
_UX_TEXTS = {
    "es": {
        "dashboard_title": "Panel Principal",
        "services_title": "Servicios",
        "services_state_stopped": "Detenidos",
        "services_state_partial": "{running}/{total} activos",
        "services_state_running": "{running}/{total} activos",
        "status_partial": "PARCIAL",
        "tip_rail_logo": "AetherStack — Panel principal",
        "tip_rail_dash": "Panel principal",
        "tip_rail_proj": "Abrir carpeta de proyectos",
        "tip_rail_cfg": "Configuración general",
        "tip_lang_switch": "Cambiar idioma a inglés",
        "tip_proj_web": "Abrir sitio en el navegador ({url})",
        "tip_proj_dir": "Abrir carpeta del proyecto",
        "tip_proj_db": "Abrir base de datos ({db})",
        "tip_proj_del": "Eliminar proyecto",
        "tip_service_switch": "Iniciar o detener {service}",
        "tip_service_restart": "Reiniciar {service}",
    },
    "en": {
        "dashboard_title": "Dashboard",
        "services_title": "Services",
        "services_state_stopped": "Stopped",
        "services_state_partial": "{running}/{total} active",
        "services_state_running": "{running}/{total} active",
        "status_partial": "PARTIAL",
        "tip_rail_logo": "AetherStack — Dashboard",
        "tip_rail_dash": "Dashboard",
        "tip_rail_proj": "Open projects folder",
        "tip_rail_cfg": "General settings",
        "tip_lang_switch": "Switch language to Spanish",
        "tip_proj_web": "Open site in browser ({url})",
        "tip_proj_dir": "Open project folder",
        "tip_proj_db": "Open database ({db})",
        "tip_proj_del": "Delete project",
        "tip_service_switch": "Start or stop {service}",
        "tip_service_restart": "Restart {service}",
    },
}


def _ut(key, lang=None, **kwargs):
    """Devuelve texto localizado de UX en el idioma activo (o indicado)."""
    code = lang or i18n.get_lang()
    text = _UX_TEXTS.get(code, _UX_TEXTS["es"]).get(key)
    if text is None:
        text = _UX_TEXTS["es"].get(key, key)
    return text.format(**kwargs) if kwargs else text


def elide_text(text, max_chars):
    """Recorta texto largo con elipsis ('…') sin superar max_chars."""
    text = str(text or "")
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    if max_chars == 1:
        return "…"
    return text[: max_chars - 1].rstrip() + "…"


def elide_text_px(text, measure_fn, max_px):
    """Recorta texto para que quepa en max_px píxeles usando measure_fn(str) -> int."""
    text = str(text or "")
    if not text or max_px <= 0:
        return ""
    if measure_fn(text) <= max_px:
        return text
    ellipsis = "…"
    if measure_fn(ellipsis) > max_px:
        return ""
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if measure_fn(text[:mid].rstrip() + ellipsis) <= max_px:
            lo = mid
        else:
            hi = mid - 1
    return (text[:lo].rstrip() + ellipsis) if lo > 0 else ellipsis


def services_status_summary(status, lang=None):
    """Devuelve (texto_estado, clave_estado) para la cabecera de Servicios."""
    running = sum(1 for k in ("nginx", "php", "mariadb") if status.get(k, {}).get("running"))
    total = 3
    if running == 0:
        return _ut("services_state_stopped", lang=lang), "stopped"
    if running == total:
        return _ut("services_state_running", lang=lang, running=running, total=total), "running"
    return _ut("services_state_partial", lang=lang, running=running, total=total), "partial"


class _Tooltip:
    """Tooltip ligero en modo oscuro para widgets CustomTkinter/Tk sin dependencias externas."""

    def __init__(self, widget, text_or_fn, side="bottom", delay_ms=350):
        self.widget = widget
        self._text_or_fn = text_or_fn
        self.side = side
        self.delay_ms = delay_ms
        self._after_id = None
        self._win = None
        widget._tooltip = self
        widget.bind("<Enter>", self._on_enter, add="+")
        widget.bind("<Leave>", self._on_leave, add="+")
        widget.bind("<ButtonPress>", self._on_hide, add="+")
        widget.bind("<Destroy>", self._on_hide, add="+")

    def get_text(self):
        val = self._text_or_fn() if callable(self._text_or_fn) else self._text_or_fn
        return str(val or "").strip()

    def _on_enter(self, _event=None):
        self._cancel()
        if not self.get_text():
            return
        try:
            self._after_id = self.widget.after(self.delay_ms, self._show)
        except Exception:
            self._after_id = None

    def _on_leave(self, event=None):
        # Evitar parpadeo al pasar entre subwidgets internos de un CTkButton
        if event is not None:
            try:
                wx = self.widget.winfo_rootx()
                wy = self.widget.winfo_rooty()
                ww = self.widget.winfo_width()
                wh = self.widget.winfo_height()
                if wx <= event.x_root < wx + ww and wy <= event.y_root < wy + wh:
                    return
            except Exception:
                pass
        self._on_hide()

    def _on_hide(self, _event=None):
        self._cancel()
        self.hide()

    def _cancel(self):
        if self._after_id is not None:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def _show(self):
        self._after_id = None
        text = self.get_text()
        if not text:
            return
        try:
            if not self.widget.winfo_exists() or not self.widget.winfo_viewable():
                return
        except Exception:
            return
        self.hide()
        try:
            try:
                top = self.widget.winfo_toplevel()
                scale = top._get_window_scaling() if hasattr(top, "_get_window_scaling") else self.widget._get_widget_scaling()
            except Exception:
                scale = 1.0

            win = tk.Toplevel(self.widget)
            win.withdraw()  # oculto hasta ubicarlo: si no, puede aparecer un instante en la esquina de la pantalla
            win.wm_overrideredirect(True)
            win.wm_attributes("-topmost", True)
            border_px = max(1, round(scale))
            frame = tk.Frame(win, bg=TOOLTIP_BORDER, bd=0, padx=border_px, pady=border_px)
            frame.pack()
            lbl = tk.Label(frame, text=text, bg=TOOLTIP_BG, fg=TEXT_DARK,
                           font=("Segoe UI", -max(11, round(11 * scale))),
                           padx=round(8 * scale), pady=round(4 * scale), justify="left")
            lbl.pack()
            win.update_idletasks()

            wx = self.widget.winfo_rootx()
            wy = self.widget.winfo_rooty()
            ww = self.widget.winfo_width()
            wh = self.widget.winfo_height()
            tw = win.winfo_reqwidth()
            th = win.winfo_reqheight()

            gap = round(6 * scale)
            margin = round(8 * scale)

            if self.side == "right":
                x = wx + ww + gap
                y = wy + (wh - th) // 2
            elif self.side == "left":
                x = wx - tw - gap
                y = wy + (wh - th) // 2
            elif self.side == "top":
                x = wx + (ww - tw) // 2
                y = wy - th - gap
                if y < self.widget.winfo_toplevel().winfo_rooty() + margin:
                    y = wy + wh + gap
            else:
                x = wx + (ww - tw) // 2
                y = wy + wh + gap
                if y + th > self.widget.winfo_toplevel().winfo_rooty() + self.widget.winfo_toplevel().winfo_height() - margin:
                    y = wy - th - gap

            # Se limita a la ventana de la app: así funciona en cualquier monitor
            app = self.widget.winfo_toplevel()
            left, ventana_top = app.winfo_rootx(), app.winfo_rooty()
            x = max(left + margin, min(x, left + app.winfo_width() - tw - margin))
            y = max(ventana_top + margin, min(y, ventana_top + app.winfo_height() - th - margin))
            win.wm_geometry(f"+{x}+{y}")
            win.deiconify()
            win.lift()
            self._win = win
        except Exception:
            self.hide()

    def hide(self):
        if self._win is not None:
            try:
                self._win.destroy()
            except Exception:
                pass
            self._win = None


def attach_tooltip(widget, text_or_fn, side="bottom"):
    """Asocia un tooltip a un widget y devuelve la instancia."""
    return _Tooltip(widget, text_or_fn, side=side)

class AetherDribbbleApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title(f"AetherStack v{core.VERSION} - Local Dev Suite")
        self.geometry("1040x700")
        self.minsize(980, 600)
        self.configure(fg_color=BG_MAIN)

        self.icon_path = os.path.join(os.path.dirname(__file__), "icon.ico")
        if os.path.exists(self.icon_path):
            self.iconbitmap(self.icon_path)

        self.state_data = core.load_state()
        i18n.set_lang(self.state_data.get("language", "es"))
        self.php_var = ctk.StringVar(value=self.state_data.get("php_version", "8.4"))
        self.active_tab = "dashboard"
        # Actualizaciones de servicios: pendientes, animaciones en curso y servicios ocupados
        self._svc_busy = set()
        self._svc_updates = {}
        self._svc_anim = {}
        self._svc_hide_jobs = {}
        self._svc_ui = {}
        # Reinicio por servicio, creación y borrado de proyectos, y buscador
        self._svc_running = {}
        self._restart_btns = {}
        self._creating = None
        self._deleting = set()
        self._delete_lock = threading.Lock()  # dos borrados a la vez escribirían vhosts y hosts juntos
        self._rows = []
        self._no_match = None
        self._search_job = None

        self.build_dribbble_layout()
        self.refresh_status()
        self.auto_refresh_loop()
        self.start_update_check()
        self.start_services_update_check()
        self.setup_tray()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(500, self._poll_show_request)

    # ----------------- Icono de la bandeja y ciclo de vida de la ventana -----------------
    def setup_tray(self):
        self.tray = None
        self._tray_notified = False
        if not tray.AVAILABLE:
            return
        try:
            self.tray = tray.TrayIcon(
                f"AetherStack v{core.VERSION}",
                on_open=lambda: self.after(0, self.show_window),
                on_toggle=lambda: self.after(0, self.toggle_services),
                on_quit=lambda: self.after(0, self.request_quit))
            self.tray.start()
            self.update_tray(core.get_status())
        except Exception:
            self.tray = None

    def update_tray(self, status):
        if not getattr(self, "tray", None):
            return
        state = tray.stack_state(status)
        text = t("tray_status_" + state)
        self.tray.set_state(state, {
            "open": t("tray_open"), "quit": t("tray_quit"),
            "toggle": t("tray_start") if state == tray.STOPPED else t("tray_stop"),
            "status": text, "tooltip": f"AetherStack - {text}"})

    def show_window(self):
        self.deiconify()
        self.lift()
        self.focus_force()

    def _poll_show_request(self):
        # Otra copia de la app (acceso directo) pide mostrar esta ventana
        try:
            if single_instance.consume_show_request(core.CONF_DIR):
                self.show_window()
            self.after(500, self._poll_show_request)
        except Exception:
            pass  # la ventana ya se cerró

    def on_close(self):
        """La X no apaga los servicios: si siguen activos, la app se oculta en la bandeja."""
        running = tray.stack_state(core.get_status()) != tray.STOPPED
        if getattr(self, "tray", None) and running and core.load_state().get("close_to_tray", True):
            self.withdraw()
            if not self._tray_notified:
                self._tray_notified = True
                self.tray.notify(t("tray_bg_title"), t("tray_bg_msg"))
        else:
            self.destroy()

    def request_quit(self):
        """Salir de verdad. Si el stack sigue activo se pregunta, para no dejarlo corriendo sin icono."""
        if tray.stack_state(core.get_status()) == tray.STOPPED:
            self.destroy()
            return
        self.show_window()
        self.show_dark_confirm(t("exit_confirm_title"), t("exit_confirm_msg"),
                               confirm_text=t("exit_confirm_btn"), on_confirm=self.stop_and_quit)

    def stop_and_quit(self):
        def run():
            core.stop_services()
            self.after(0, self.destroy)
        threading.Thread(target=run, daemon=True).start()

    def destroy(self):
        if getattr(self, "tray", None):
            self.tray.stop()
            self.tray = None
        single_instance.release(getattr(self, "_instance_handle", None))
        self._instance_handle = None
        super().destroy()

    def start_update_check(self):
        """Busca una versión nueva en segundo plano para no bloquear la interfaz."""
        def worker():
            info = core.check_for_update()
            if info:
                try:
                    self.after(0, lambda: self.show_update_banner(info))
                except Exception:
                    pass
        threading.Thread(target=worker, daemon=True).start()

    def show_update_banner(self, info):
        self.update_info = info
        banner = ctk.CTkFrame(self.center_content, fg_color="#1E3A8A", corner_radius=12,
                              border_width=1, border_color=ACCENT_BLUE)
        self.lbl_update = ctk.CTkLabel(banner, text=t("update_available", version=info["version"]),
                                       font=ctk.CTkFont(size=12, weight="bold"), text_color="#FFFFFF")
        self.lbl_update.pack(side="left", padx=(14, 8), pady=8)
        self.one_click_update = bool(info.get("code_url") and info.get("sig_url"))
        self.btn_update = ctk.CTkButton(banner, text=self._update_btn_text(), width=130, height=28, corner_radius=8,
                                        font=ctk.CTkFont(size=11, weight="bold"),
                                        fg_color=ACCENT_BLUE, hover_color="#3B82F6", text_color="#FFFFFF",
                                        command=self.confirm_update if self.one_click_update
                                        else (lambda: webbrowser.open(info["url"])))
        self.btn_update.pack(side="right", padx=(8, 10), pady=8)
        if self.one_click_update:
            ctk.CTkButton(banner, text=t("update_download"), width=100, height=28, corner_radius=8,
                          font=ctk.CTkFont(size=11), fg_color="transparent", hover_color="#1E40AF",
                          text_color="#CBD5E1", command=lambda: webbrowser.open(info["url"])
                          ).pack(side="right", pady=8)
        banner.pack(fill="x", pady=(0, 12), before=self.view_container)

    def _update_btn_text(self):
        return t("update_now") if getattr(self, "one_click_update", False) else t("update_download")

    def confirm_update(self):
        info = self.update_info
        self.show_dark_confirm(t("update_confirm_title"),
                               t("update_confirm_msg", version=info["version"]),
                               confirm_text=t("update_now"), on_confirm=self.run_update, danger=False)

    def run_update(self):
        """Descarga y aplica la actualización en segundo plano; reinicia la app al terminar."""
        info = self.update_info
        self.btn_update.configure(state="disabled", text=t("update_downloading"))

        def worker():
            try:
                updater.download_and_apply(info["code_url"], info["sig_url"], info["version"])
                self.after(0, self._update_done)
            except Exception as exc:
                msg = str(exc) if isinstance(exc, updater.UpdateError) else f"{exc}"
                self.after(0, lambda: self._update_failed(msg))
        threading.Thread(target=worker, daemon=True).start()

    def _update_done(self):
        def restart():
            updater.restart_app()
            self.destroy()
        self.show_dark_alert(t("update_done_title"), t("update_done_msg", version=self.update_info["version"]),
                             "success", callback=restart)

    def _update_failed(self, msg):
        self.btn_update.configure(state="normal", text=self._update_btn_text())
        self.show_dark_alert(t("update_error_title"), t("update_error_msg", detail=msg), "error")

    def build_dribbble_layout(self):
        self.root_frame = ctk.CTkFrame(self, fg_color=BG_MAIN, corner_radius=0)
        self.root_frame.pack(fill="both", expand=True)

        # ----------------- 1. LEFT RAIL (Iconos de la app) -----------------
        self.left_rail = ctk.CTkFrame(self.root_frame, width=64, fg_color=BG_RAIL, corner_radius=0)
        self.left_rail.pack(side="left", fill="y")
        self.left_rail.pack_propagate(False)

        # Logo superior en el rail
        self.btn_rail_logo = ctk.CTkButton(self.left_rail, text="⚡", width=44, height=44, corner_radius=14,
                                           fg_color=ACCENT_BLUE, text_color="#FFFFFF",
                                           font=ctk.CTkFont(size=20, weight="bold"),
                                           hover_color="#3B82F6", command=lambda: self.switch_view("dashboard"))
        self.btn_rail_logo.pack(pady=(16, 20))
        attach_tooltip(self.btn_rail_logo, lambda: _ut("tip_rail_logo"), side="right")

        # Iconos de navegación
        self.btn_rail_dash = ctk.CTkButton(self.left_rail, text="📊", width=44, height=44, corner_radius=12,
                                           fg_color=RAIL_ACTIVE, text_color="#FFFFFF", font=ctk.CTkFont(size=18),
                                           hover_color=RAIL_ACTIVE, command=lambda: self.switch_view("dashboard"))
        self.btn_rail_dash.pack(pady=4)
        attach_tooltip(self.btn_rail_dash, lambda: _ut("tip_rail_dash"), side="right")

        self.btn_rail_proj = ctk.CTkButton(self.left_rail, text="📁", width=44, height=44, corner_radius=12,
                                           fg_color="transparent", text_color=RAIL_ICON_MUTED, font=ctk.CTkFont(size=18),
                                           hover_color="#334155", command=self.open_projects_dir)
        self.btn_rail_proj.pack(pady=4)
        attach_tooltip(self.btn_rail_proj, lambda: _ut("tip_rail_proj"), side="right")

        # Configuración abajo en el rail
        self.btn_rail_cfg = ctk.CTkButton(self.left_rail, text="⚙", width=44, height=44, corner_radius=12,
                                          fg_color="transparent", text_color=RAIL_ICON_MUTED, font=ctk.CTkFont(size=18),
                                          hover_color="#334155", command=self.open_settings_modal)
        self.btn_rail_cfg.pack(side="bottom", pady=16)
        attach_tooltip(self.btn_rail_cfg, lambda: _ut("tip_rail_cfg"), side="right")

        # ----------------- 2. RIGHT PANEL (Packeado primero a la derecha para no ser recortado) -----------------
        self.right_panel = ctk.CTkFrame(self.root_frame, width=265, fg_color=BG_SIDEBAR, corner_radius=18,
                                        border_width=1, border_color=BORDER)
        self.right_panel.pack(side="right", fill="y", padx=(0, 16), pady=12)
        self.right_panel.pack_propagate(False)

        self.build_right_sidebar()

        # ----------------- 3. MAIN CENTER CONTENT -----------------
        self.center_content = ctk.CTkFrame(self.root_frame, fg_color=BG_MAIN, corner_radius=0)
        self.center_content.pack(side="left", fill="both", expand=True, padx=(16, 16), pady=12)

        # Top Bar (compacta; la ruta de proyectos y sus acciones viven en el panel derecho)
        top_bar = ctk.CTkFrame(self.center_content, fg_color="transparent", height=38)
        top_bar.pack(fill="x", pady=(0, 10))

        self.lbl_dash_title = ctk.CTkLabel(top_bar, text=_ut("dashboard_title"),
                                           font=ctk.CTkFont(size=18, weight="bold"), text_color=TEXT_DARK)
        self.lbl_dash_title.pack(side="left", anchor="w")

        # Botón Maestro Iniciar/Detener
        self.btn_master = ctk.CTkButton(top_bar, text=t("btn_start_stack"), font=ctk.CTkFont(size=12, weight="bold"),
                                        fg_color=GREEN_SUCCESS, hover_color="#059669", text_color="#FFFFFF",
                                        height=36, corner_radius=12, command=self.toggle_services)
        self.btn_master.pack(side="right", padx=(10, 0))

        # Botón Toggle Idioma EN/ES (Barra Superior)
        cur_lang = i18n.get_lang()
        btn_lang_txt = "🌐 EN" if cur_lang == "es" else "🌐 ES"
        self.btn_lang = ctk.CTkButton(top_bar, text=btn_lang_txt, font=ctk.CTkFont(size=11, weight="bold"),
                                      fg_color=BTN_SEC_BG, hover_color=BTN_SEC_HOVER, text_color=TEXT_DARK,
                                      border_width=1, border_color=BORDER, width=64, height=36, corner_radius=12,
                                      command=self.toggle_language)
        self.btn_lang.pack(side="right", padx=(10, 0))
        attach_tooltip(self.btn_lang, lambda: _ut("tip_lang_switch"), side="bottom")

        self.view_container = ctk.CTkFrame(self.center_content, fg_color="transparent")
        self.view_container.pack(fill="both", expand=True)

        self.build_dashboard_cards()
        self.build_quick_actions()
        self.build_projects_table()

    def build_dashboard_cards(self):
        svc_head = ctk.CTkFrame(self.view_container, fg_color="transparent")
        svc_head.pack(fill="x", pady=(0, 6))
        self.lbl_storage = ctk.CTkLabel(svc_head, text=_ut("services_title"),
                                        font=ctk.CTkFont(size=14, weight="bold"), text_color=TEXT_DARK)
        self.lbl_storage.pack(side="left")
        self.lbl_svc_state = ctk.CTkLabel(svc_head, text=f"· {_ut('services_state_stopped')}",
                                          font=ctk.CTkFont(size=11, weight="bold"), text_color=TEXT_MUTED)
        self.lbl_svc_state.pack(side="left", padx=(8, 0))
        # Indicador discreto: solo se muestra cuando hay actualizaciones de servicios
        self.btn_svc_updates = ctk.CTkButton(svc_head, text="", height=20, width=10, corner_radius=8,
                                             fg_color="transparent", hover_color=BTN_SEC_BG,
                                             text_color=ACCENT_TEXT, font=ctk.CTkFont(size=10, weight="bold"),
                                             command=self.show_service_updates)
        self._svc_indicator_shown = False

        self.cards_row = ctk.CTkFrame(self.view_container, fg_color="transparent")
        self.cards_row.pack(fill="x", pady=(0, 10))

        # Tres filas finas e iguales: icono, punto de estado, nombre, detalle y, a la derecha, el interruptor
        self.card_nginx, self.dot_nginx, self.title_nginx, self.port_nginx_lbl, row = self._service_card(
            "🌐", "nginx", "Nginx Web Server", t("nginx_card_sub"))

        self.card_php, self.dot_php, self.label_php_title, self.port_php_lbl, row = self._service_card(
            "🐘", "php", "PHP FastCGI (8.4)", t("php_card_sub"))
        php_versions = core.get_installed_php_versions() or ["8.2", "8.3", "8.4", "8.5"]
        self.php_menu = ctk.CTkOptionMenu(row, values=php_versions, variable=self.php_var,
                                          command=self.on_switch_php,
                                          width=80, height=24, corner_radius=8,
                                          fg_color=BG_MAIN, button_color=ACCENT_BLUE,
                                          button_hover_color="#1D4ED8", text_color=TEXT_DARK,
                                          dropdown_fg_color=BG_CARD, dropdown_text_color=TEXT_DARK,
                                          dropdown_hover_color=BTN_SEC_HOVER, font=ctk.CTkFont(size=11, weight="bold"))
        self.php_menu.pack(side="right", padx=(0, 8))

        db_p = self.state_data.get("mariadb_port", 3307)
        self.card_db, self.dot_db, self.title_db, self.port_db_lbl, row = self._service_card(
            "🐬", "mariadb", "MariaDB Server", t("mariadb_card_sub", port=db_p))

    def _service_card(self, icon, name, title, subtitle):
        """Fila de servicio: icono, punto de estado, nombre, detalle e interruptor."""
        card = ctk.CTkFrame(self.cards_row, fg_color=BG_CARD, corner_radius=12,
                            border_width=1, border_color=BORDER)
        card.pack(fill="x", pady=2)
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(row, text=icon, font=ctk.CTkFont(size=17), width=26).pack(side="left", padx=(0, 8))
        sw = self._make_service_switch(row, name, title)
        setattr(self, {"nginx": "sw_nginx", "php": "sw_php", "mariadb": "sw_db"}[name], sw)
        restart = ctk.CTkButton(row, text="⟳", width=24, height=24, corner_radius=8,
                                fg_color=BTN_SEC_BG, hover_color=BTN_SEC_HOVER, text_color=BTN_SEC_TEXT,
                                border_width=1, border_color=BORDER, font=ctk.CTkFont(size=16, weight="bold"),
                                state="disabled", command=lambda: self.restart_service(name))
        restart.pack(side="right", padx=(0, 8))
        attach_tooltip(restart, lambda s=title: _ut("tip_service_restart", service=s), side="left")
        self._restart_btns[name] = restart
        dot = ctk.CTkLabel(row, text="●", font=ctk.CTkFont(size=10), text_color=DOT_OFF_NEUTRAL, width=12)
        dot.pack(side="left", padx=(0, 6))
        title_lbl = ctk.CTkLabel(row, text=title, font=ctk.CTkFont(size=12, weight="bold"), text_color=TEXT_DARK)
        title_lbl.pack(side="left")
        sub = ctk.CTkLabel(row, text=subtitle, font=ctk.CTkFont(size=10), text_color=TEXT_MUTED)
        sub.pack(side="left", padx=(12, 0))
        self._build_service_update_widgets(name, card, row)
        return card, dot, title_lbl, sub, row

    def _build_service_update_widgets(self, name, card, row):
        """Botón "Actualizar" (oculto hasta que haya novedad) y barra fina de progreso bajo la fila."""
        btn = ctk.CTkButton(row, text="", height=24, width=10, corner_radius=8,
                            fg_color=BTN_SEC_BG, hover_color=BTN_SEC_HOVER, text_color=BTN_SEC_TEXT,
                            border_width=1, border_color=BORDER, font=ctk.CTkFont(size=10, weight="bold"),
                            command=lambda: self.on_service_update_click(name))
        box = ctk.CTkFrame(card, fg_color="transparent")
        bar = ctk.CTkProgressBar(box, height=4, corner_radius=2, fg_color=BORDER, progress_color=GREEN_SUCCESS)
        bar.set(0)
        bar.pack(fill="x", padx=2)
        label = ctk.CTkLabel(box, text="", font=ctk.CTkFont(size=10), text_color=TEXT_MUTED, anchor="w", height=14)
        label.pack(fill="x", padx=2, pady=(4, 0))
        self._svc_ui[name] = {"btn": btn, "btn_shown": False, "box": box, "bar": bar, "label": label}

    def _paint_service_card(self, card, dot, running):
        """Estado visual sin borde de color: verde activo, neutro cuando está detenido."""
        card.configure(border_color=BORDER)
        dot.configure(text_color=GREEN_SUCCESS if running else DOT_OFF_NEUTRAL)

    def _make_service_switch(self, parent, name, service_label=""):
        """Interruptor para iniciar o detener un servicio por separado."""
        sw = ctk.CTkSwitch(parent, text="", width=36, switch_width=36, switch_height=18,
                           progress_color=GREEN_SUCCESS, button_color="#FFFFFF",
                           button_hover_color="#E2E8F0", fg_color=SWITCH_OFF_NEUTRAL,
                           command=lambda: self.toggle_service(name))
        sw.pack(side="right")
        if service_label:
            attach_tooltip(sw, lambda s=service_label: _ut("tip_service_switch", service=s), side="left")
        return sw

    def _service_switch(self, name):
        return {"nginx": self.sw_nginx, "php": self.sw_php, "mariadb": self.sw_db}[name]

    def _paint_service_switch(self, name, running):
        if name in getattr(self, "_svc_busy", set()):
            return
        sw = self._service_switch(name)
        if running:
            sw.select()
        else:
            sw.deselect()

    def toggle_service(self, name):
        """Aplica lo que marcó el interruptor: iniciar o detener solo ese servicio."""
        if not hasattr(self, "_svc_busy"):
            self._svc_busy = set()
        sw = self._service_switch(name)
        if name in self._svc_busy or getattr(self, "_master_busy", False):
            self.refresh_status()  # devuelve el interruptor a su estado real
            return
        want_on = bool(sw.get())
        self._run_service_action(name, core.start_service if want_on else core.stop_service)

    def restart_service(self, name):
        """Detiene y vuelve a iniciar un servicio que está en marcha."""
        if name in self._svc_busy or getattr(self, "_master_busy", False) or not self._svc_running.get(name):
            return
        self._run_service_action(name, core.restart_service)

    def _paint_restart(self, name):
        """Reiniciar solo se ofrece con el servicio en marcha y sin otra operación encima."""
        button = self._restart_btns.get(name)
        if button is None:
            return
        ready = (self._svc_running.get(name) and name not in self._svc_busy
                 and not getattr(self, "_master_busy", False))
        state = "normal" if ready else "disabled"
        if button.cget("state") != state:
            button.configure(state=state)

    def _run_service_action(self, name, action):
        """Ejecuta una operación del servicio en un hilo, con sus controles bloqueados hasta terminar."""
        sw = self._service_switch(name)
        self._svc_busy.add(name)
        sw.configure(state="disabled")
        self._paint_restart(name)

        def finish():
            self._svc_busy.discard(name)
            sw.configure(state="normal")
            self.refresh_status()

        def run():
            try:
                action(name)
            finally:
                self.after(100, finish)

        threading.Thread(target=run, daemon=True).start()

    # ----------------- Actualizaciones de servicios (RF-08, RF-10, RF-13, RF-15) -----------------
    def _svc_update_id(self, name):
        """Id del servicio en la lista de actualizaciones para la fila visible."""
        return {"nginx": "nginx", "mariadb": "mariadb"}.get(name) or f"php-{self.php_var.get()}"

    @staticmethod
    def _svc_row_for(update_id):
        """Fila donde se anima una actualización (todas las versiones de PHP comparten la fila de PHP)."""
        update_id = str(update_id or "")
        if update_id in ("nginx", "mariadb"):
            return update_id
        return "php" if update_id.startswith("php-") else None

    def start_services_update_check(self):
        """Busca novedades de servicios en segundo plano; nunca bloquea la interfaz."""
        if services_update is None or not self.state_data.get("check_updates", True):
            return

        def worker():
            try:
                found = services_update.check_updates() or []
            except Exception:
                found = []
            try:
                self.after(0, lambda: self._on_service_updates(found))
            except Exception:
                pass
        threading.Thread(target=worker, daemon=True).start()

    def _on_service_updates(self, found):
        self._svc_updates = {u["id"]: u for u in found if isinstance(u, dict) and u.get("id")}
        self._sync_update_ui()
        self._maybe_auto_patch()

    def _sync_update_ui(self):
        """Muestra u oculta el indicador general y los botones de cada fila según lo pendiente."""
        if not self._svc_ui:
            return
        count = len(self._svc_updates)
        if count:
            self.btn_svc_updates.configure(text="● " + t("svc_updates_indicator", count=count))
            if not self._svc_indicator_shown:
                self.btn_svc_updates.pack(side="left", padx=(12, 0))
                self._svc_indicator_shown = True
        elif self._svc_indicator_shown:
            self.btn_svc_updates.pack_forget()
            self._svc_indicator_shown = False
        for name, ui in self._svc_ui.items():
            upd = self._svc_updates.get(self._svc_update_id(name))
            if upd and name not in self._svc_busy:
                text = t("svc_update_btn", version=str(upd.get("available", "")).lstrip("v"))
                if ui["btn"].cget("text") != text:
                    ui["btn"].configure(text=text)
                if not ui["btn_shown"]:
                    ui["btn"].pack(side="right", padx=(0, 10))
                    ui["btn_shown"] = True
            elif ui["btn_shown"]:
                ui["btn"].pack_forget()
                ui["btn_shown"] = False

    def show_service_updates(self):
        """Lista breve de las novedades pendientes, con el botón para instalarlas."""
        if not self._svc_updates:
            return
        lines = [f"•  {u.get('label', u['id'])}:  {u.get('installed', '?')}  →  {u.get('available', '?')}"
                 for u in self._svc_updates.values()]
        self.show_dark_confirm(t("svc_updates_title"), "\n".join(lines),
                               confirm_text=t("svc_update_all"), danger=False,
                               on_confirm=self.update_all_services,
                               height=200 + 16 * max(0, len(lines) - 4))

    def update_all_services(self):
        """Instala las novedades de las filas visibles; MariaDB va al final porque pide su propia confirmación."""
        for name in ("nginx", "php", "mariadb"):
            if self._svc_updates.get(self._svc_update_id(name)):
                self.on_service_update_click(name)

    def on_service_update_click(self, name):
        upd = self._svc_updates.get(self._svc_update_id(name))
        if not upd or name in self._svc_busy or getattr(self, "_master_busy", False):
            return
        if upd.get("needs_confirm"):
            label = upd.get("label", upd["id"])
            key = "svc_confirm_mariadb_msg" if upd["id"] == "mariadb" else "svc_confirm_msg"
            msg = t(key, label=label, installed=upd.get("installed", "?"), available=upd.get("available", "?"))
            self.show_dark_confirm(t("svc_confirm_title", label=label), msg,
                                   confirm_text=t("svc_confirm_btn"), danger=False,
                                   on_confirm=lambda: self._run_service_update(name, upd),
                                   height=210 + (40 if key == "svc_confirm_mariadb_msg" else 0))
        else:
            self._run_service_update(name, upd)

    def _maybe_auto_patch(self):
        """Parches de PHP automáticos: solo con el stack detenido; si algo corre, no se toca nada."""
        if services_update is None or not core.load_state().get("auto_php_patches", False):
            return
        try:
            candidates = services_update.auto_patch_candidates(list(self._svc_updates.values())) or []
        except Exception:
            return
        queue = [u for u in candidates if self._svc_row_for(u.get("id")) == "php"]
        self._run_auto_queue(queue)

    def _run_auto_queue(self, queue):
        """Instala los parches de a uno, con la misma animación; se detiene al primer error."""
        if not queue or "php" in self._svc_busy:
            return
        status = core.get_status()
        if status["all_running"] or any(status[k]["running"] for k in ("nginx", "php", "mariadb")):
            return
        upd = queue.pop(0)
        self._run_service_update("php", upd, on_done=lambda ok: self._run_auto_queue(queue) if ok else None)

    def _lock_master(self, locked):
        """El botón general queda deshabilitado mientras algún servicio se actualiza."""
        if locked:
            self.btn_master.configure(state="disabled", text_color_disabled="#FFFFFF")
        elif not self._svc_busy and not getattr(self, "_master_busy", False):
            self.btn_master.configure(state="normal")

    def _run_service_update(self, name, update, on_done=None):
        """Instala en un hilo y anima la barra de la fila; el hilo solo escribe valores simples."""
        if services_update is None or name in self._svc_busy:
            return
        self._svc_busy.add(name)
        self._service_switch(name).configure(state="disabled")
        self._paint_restart(name)
        self._lock_master(True)
        job = self._svc_hide_jobs.pop(name, None)
        if job:
            self.after_cancel(job)
        ui = self._svc_ui[name]
        ui["btn"].pack_forget()
        ui["btn_shown"] = False
        ui["bar"].configure(progress_color=GREEN_SUCCESS)
        ui["bar"].set(0)
        ui["label"].configure(text_color=TEXT_MUTED, text=t("svc_phase_downloading", pct=0))
        ui["box"].pack(fill="x", padx=14, pady=(0, 8))
        anim = {"phase": "downloading", "frac": 0.0, "cur": 0.0, "step": 0, "phase_step": 0,
                "last_phase": "downloading", "final": None, "error": ""}
        self._svc_anim[name] = anim

        def progress(phase, fraction=None):
            anim["phase"] = phase
            if fraction is not None:
                try:
                    anim["frac"] = max(0.0, min(1.0, float(fraction)))
                except (TypeError, ValueError):
                    pass

        def worker():
            try:
                services_update.install_update(update, progress=progress, confirm=lambda *a, **k: True)
                anim["final"] = "ok"
            except Exception as exc:
                anim["error"] = str(exc) or t("svc_error_generic")
                anim["final"] = "error"
        threading.Thread(target=worker, daemon=True).start()
        self._tick_service_anim(name, update, on_done)

    # Tramo de la barra por fase: la descarga ocupa el 70 %; el resto avanza por fases
    _SVC_PHASE_TARGET = {"verifying": 0.72, "installing": 0.85, "starting": 0.96, "done": 1.0}

    def _tick_service_anim(self, name, update, on_done):
        """Un fotograma (~30 ms): acerca la barra a su objetivo sin saltos y hace pulsar el color."""
        anim = self._svc_anim.get(name)
        if anim is None:
            return
        ui = self._svc_ui[name]
        anim["step"] += 1
        phase = "done" if anim["final"] == "ok" else anim["phase"]
        if phase != anim["last_phase"]:
            anim["last_phase"], anim["phase_step"] = phase, 0
        anim["phase_step"] += 1

        if anim["final"] == "error":
            ui["bar"].configure(progress_color=RED_ERROR)
            msg = " ".join(anim["error"].split())
            ui["label"].configure(text_color=RED_ERROR, text=msg if len(msg) <= 90 else msg[:87] + "...")
            self._finish_service_update(name, update, False, 8000, on_done)
            return

        if phase == "downloading":
            target = 0.7 * anim["frac"]
            ui["bar"].configure(progress_color=GREEN_SUCCESS)
            ui["label"].configure(text=t("svc_phase_downloading", pct=int(anim["frac"] * 100)))
        else:
            target = self._SVC_PHASE_TARGET.get(phase, 0.85)
            if phase in ("installing", "verifying"):  # avance lento para que nunca parezca detenida
                target = min(target + 0.0004 * anim["phase_step"], target + 0.09)
            if phase == "done":
                ui["bar"].configure(progress_color=GREEN_SUCCESS)
            else:
                wave = 0.5 + 0.5 * math.sin(anim["step"] * 0.2)  # pulso leve del color
                ui["bar"].configure(progress_color=self._blend(GREEN_SUCCESS, "#A7F3D0", 0.55 * wave))
                dots = "." * ((anim["step"] // 8) % 4)
                key = f"svc_phase_{phase}" if phase in ("verifying", "installing", "starting") else "svc_phase_installing"
                ui["label"].configure(text=t(key) + dots)
        cur = anim["cur"]
        if target > cur:
            cur = min(target, cur + max((target - cur) * 0.12, 0.002))
        anim["cur"] = cur
        ui["bar"].set(cur)

        if phase == "done" and cur >= 0.995:
            ui["bar"].set(1)
            ui["label"].configure(text_color=GREEN_SUCCESS, text=t("svc_phase_done"))
            self._finish_service_update(name, update, True, 3000, on_done)
            return
        self.after(30, lambda: self._tick_service_anim(name, update, on_done))

    def _finish_service_update(self, name, update, ok, hide_ms, on_done):
        """Cierra la animación: libera el servicio, programa ocultar la barra y refresca el estado."""
        self._svc_hide_jobs[name] = self.after(hide_ms, lambda: self._hide_service_progress(name))
        self._svc_anim.pop(name, None)
        self._svc_busy.discard(name)
        self._service_switch(name).configure(state="normal")
        self._lock_master(False)
        if ok:
            self._svc_updates.pop(update.get("id"), None)
        self._sync_update_ui()
        self.refresh_status()
        if on_done:
            on_done(ok)

    def _hide_service_progress(self, name):
        self._svc_hide_jobs.pop(name, None)
        if name in self._svc_busy:
            return
        ui = self._svc_ui[name]
        ui["box"].pack_forget()
        ui["bar"].configure(progress_color=GREEN_SUCCESS)

    def build_quick_actions(self):
        self.lbl_quick = ctk.CTkLabel(self.view_container, text=t("quick_actions_title"),
                                      font=ctk.CTkFont(size=14, weight="bold"), text_color=TEXT_DARK)
        self.lbl_quick.pack(anchor="w", pady=(0, 6))

        q_row = ctk.CTkFrame(self.view_container, fg_color="transparent")
        q_row.pack(fill="x", pady=(0, 10))

        self.btn_act_lar = self.create_compact_action_btn(
            q_row, "⚡", t("action_laravel"), "#271E22", "#FCA5A5",
            lambda: self.prompt_project("laravel"))
        self.btn_act_lar.pack(side="left", padx=(0, 8))

        self.btn_act_wp = self.create_compact_action_btn(
            q_row, "🚀", t("action_wordpress"), "#162838", "#7DD3FC",
            lambda: self.prompt_project("wordpress"))
        self.btn_act_wp.pack(side="left", padx=(0, 8))

        self.btn_act_local = self.create_compact_action_btn(
            q_row, "🌐", t("action_localhost"), "#1E2238", "#A5B4FC",
            self.open_localhost)
        self.btn_act_local.pack(side="left", padx=(0, 8))

        self.btn_act_terminal = self.create_compact_action_btn(
            q_row, "💻", t("action_terminal"), "#162B24", "#6EE7B7",
            self.open_terminal)
        self.btn_act_terminal.pack(side="left", padx=(0, 8))

        self.btn_act_db = self.create_compact_action_btn(
            q_row, "🗄", t("action_database"), "#261C3B", "#D8B4FE",
            lambda: self.open_db_manager())
        self.btn_act_db.pack(side="left")

    def create_compact_action_btn(self, parent, icon, text, bg_color, fg_color, command):
        btn = ctk.CTkButton(parent, text=f"{icon}  {text}", height=34, width=10, corner_radius=10,
                            fg_color=bg_color, hover_color="#334155",
                            text_color=fg_color, font=ctk.CTkFont(size=11, weight="bold"),
                            border_width=1, border_color=BORDER, command=command)
        return btn

    def build_projects_table(self):
        t_head = ctk.CTkFrame(self.view_container, fg_color="transparent")
        t_head.pack(fill="x", pady=(0, 6))

        self.lbl_files = ctk.CTkLabel(t_head, text=t("projects_table_title"),
                                      font=ctk.CTkFont(size=14, weight="bold"), text_color=TEXT_DARK)
        self.lbl_files.pack(side="left")

        self.btn_reload = ctk.CTkButton(t_head, text=t("reload_list"), font=ctk.CTkFont(size=11, weight="bold"),
                                        fg_color="transparent", text_color=ACCENT_TEXT,
                                        hover_color="#1E293B", width=90, height=24, command=self.load_projects_list)
        self.btn_reload.pack(side="right")

        self.search_entry = ctk.CTkEntry(t_head, width=190, height=24, corner_radius=8, border_width=1,
                                         fg_color=SEARCH_BG, border_color=BORDER, text_color=TEXT_DARK,
                                         placeholder_text=t("search_placeholder"),
                                         placeholder_text_color=TEXT_MUTED, font=ctk.CTkFont(size=11))
        self.search_entry.pack(side="right", padx=(0, 8))
        for event in ("<KeyRelease>", "<<Paste>>", "<<Cut>>"):
            self.search_entry.bind(event, self._schedule_filter)
        self.search_entry.bind("<Escape>", self._clear_search)

        # Solo se muestra mientras se crea un proyecto; se empaqueta al final para no empujar a los demás
        self.lbl_creating = ctk.CTkLabel(t_head, text="", height=24, font=ctk.CTkFont(size=11, weight="bold"),
                                         text_color=ACCENT_TEXT)

        self.scroll_table = ctk.CTkScrollableFrame(self.view_container, fg_color=BG_CARD, corner_radius=12,
                                                  border_width=1, border_color=BORDER, height=120)
        self.scroll_table.pack(fill="both", expand=True)

        self.load_projects_list()

    @staticmethod
    def _measure_label_text(lbl, fallback_font):
        """Mide texto en píxeles físicos reales del label (respeta zoom/DPI)."""
        try:
            inner = getattr(lbl, "_label", None)
            if inner is not None:
                f = tkfont.Font(font=inner.cget("font"))
                return f.measure
        except Exception:
            pass
        return fallback_font.measure

    def _schedule_filter(self, _event=None):
        """Filtra cuando se deja de escribir, no en cada tecla."""
        if self._search_job is not None:
            self.after_cancel(self._search_job)
        self._search_job = self.after(200, self.apply_project_filter)

    def _clear_search(self, _event=None):
        self.search_entry.delete(0, "end")
        self.apply_project_filter()

    def apply_project_filter(self):
        """Muestra u oculta las filas ya creadas según el nombre o la dirección; no lee el disco."""
        if self._search_job is not None:
            self.after_cancel(self._search_job)
            self._search_job = None
        query = self.search_entry.get().strip().lower()
        changed = False
        after_row = None  # siguiente fila visible: la que reaparece va delante de ella
        for row in reversed(self._rows):
            want = not query or query in row["name"].lower() or query in row["url"].lower()
            if want != row["shown"]:
                changed = True
                row["shown"] = want
                if want:
                    row["frame"].pack(fill="x", padx=4, pady=3)
                    if after_row is not None:
                        # Directo en Tk: CustomTkinter recordaría "before" y fallaría al cambiar la escala
                        tk.Pack.pack_configure(row["frame"], before=after_row)
                else:
                    row["frame"].pack_forget()
            if want:
                after_row = row["frame"]

        if self._rows and after_row is None:
            if self._no_match is None:
                self._no_match = ctk.CTkLabel(self.scroll_table, font=ctk.CTkFont(size=12), text_color=TEXT_MUTED)
                self._no_match.pack(pady=40)
                changed = True
            self._no_match.configure(text=t("search_no_matches"))
        elif self._no_match is not None:
            self._no_match.destroy()
            self._no_match = None
        if changed:
            self.scroll_table._parent_canvas.yview_moveto(0)

    def _paint_deleting(self, row):
        row["badge"].configure(text=f" {t('project_deleting')} ", text_color=AMBER_WARN)
        for button in row["buttons"]:
            button.configure(state="disabled")

    def load_projects_list(self):
        core.write_default_index()
        for w in self.scroll_table.winfo_children():
            w.destroy()
        self._rows = []
        self._no_match = None

        projects = core.list_projects()
        self._last_project_names = [p["name"] for p in projects]

        if not projects:
            empty = ctk.CTkLabel(self.scroll_table, text=t("no_projects_found"),
                                 font=ctk.CTkFont(size=12), text_color=TEXT_MUTED)
            empty.pack(pady=40)
            return

        name_font = ctk.CTkFont(size=12, weight="bold")
        vhost_font = ctk.CTkFont(size=10, family="Consolas")

        for p in projects:
            row = ctk.CTkFrame(self.scroll_table, fg_color=BG_ROW, corner_radius=10, height=42)
            row.pack(fill="x", padx=4, pady=3)
            row.pack_propagate(False)

            # 1. Acciones empaquetadas PRIMERO a la derecha: nunca se encogen aunque el texto sea largo.
            # Orden de izquierda a derecha: abrir web, abrir carpeta, abrir BD | separador | eliminar (al final).
            actions = ctk.CTkFrame(row, fg_color="transparent")
            actions.pack(side="right", padx=(8, 8), pady=6)

            btn_web = ctk.CTkButton(actions, text="🌐", width=28, height=28, corner_radius=8,
                                    fg_color=BTN_SEC_BG, hover_color=BTN_SEC_HOVER, text_color=BTN_SEC_TEXT,
                                    border_width=1, border_color=BORDER,
                                    command=lambda url=p["vhost"]: webbrowser.open(url))
            btn_web.pack(side="left", padx=(0, 4))
            attach_tooltip(btn_web, lambda url=p["vhost"]: _ut("tip_proj_web", url=url), side="top")

            btn_dir = ctk.CTkButton(actions, text="📁", width=28, height=28, corner_radius=8,
                                    fg_color=BTN_SEC_BG, hover_color=BTN_SEC_HOVER, text_color=BTN_SEC_TEXT,
                                    border_width=1, border_color=BORDER,
                                    command=lambda path=p["path"]: self.open_folder(path))
            btn_dir.pack(side="left", padx=(0, 4))
            attach_tooltip(btn_dir, lambda: _ut("tip_proj_dir"), side="top")

            db_target = core.db_name_for(p["name"])
            btn_db = ctk.CTkButton(actions, text="🗄", width=28, height=28, corner_radius=8,
                                   fg_color=BTN_SEC_BG, hover_color="#2E1065", text_color="#C084FC",
                                   border_width=1, border_color=BORDER,
                                   command=lambda d=db_target: self.open_db_manager(d))
            btn_db.pack(side="left")
            attach_tooltip(btn_db, lambda d=db_target: _ut("tip_proj_db", db=d), side="top")

            sep = ctk.CTkFrame(actions, width=1, height=18, fg_color=BORDER)
            sep.pack(side="left", padx=(10, 10))

            btn_del = ctk.CTkButton(actions, text="🗑", width=28, height=28, corner_radius=8,
                                    fg_color=BTN_SEC_BG, hover_color="#7F1D1D", text_color="#F87171",
                                    border_width=1, border_color=BORDER,
                                    command=lambda name=p["name"]: self.delete_project_modal(name))
            btn_del.pack(side="left")
            attach_tooltip(btn_del, lambda: _ut("tip_proj_del"), side="top")

            # 2. Metadatos a la izquierda con recorte limpio para nunca desplazar las acciones
            is_lar = p["type"] == "Laravel"
            icon_char = "⚡" if is_lar else "🚀"
            b_color = "#EF4444" if is_lar else "#38BDF8"

            f_icon = ctk.CTkLabel(row, text=icon_char, font=ctk.CTkFont(size=14), width=28)
            f_icon.pack(side="left", padx=(10, 4))

            full_name = p["name"]
            short_name = elide_text_px(full_name, name_font.measure, 134)
            p_name = ctk.CTkLabel(row, text=short_name, font=name_font,
                                  text_color=TEXT_DARK, width=140, anchor="w")
            p_name.pack(side="left", padx=4)
            attach_tooltip(p_name, lambda full=full_name, lbl=p_name: full if lbl.cget("text") != full else "",
                           side="top")

            badge = ctk.CTkLabel(row, text=f" {p['type']} ", font=ctk.CTkFont(size=9, weight="bold"),
                                 fg_color=BG_CARD, text_color=b_color, corner_radius=6,
                                 border_width=1, border_color=BORDER)
            badge.pack(side="left", padx=(6, 6))

            # Contenedor elástico de URL: no propaga su tamaño hacia afuera y recorta el texto al ancho real
            full_url = p["vhost"]
            vhost_wrap = ctk.CTkFrame(row, fg_color="transparent", height=28, width=10)
            vhost_wrap.pack_propagate(False)
            vhost_wrap.pack(side="left", fill="x", expand=True, padx=(4, 4))

            v_host = ctk.CTkLabel(vhost_wrap, text=elide_text_px(full_url, vhost_font.measure, 150),
                                  font=vhost_font, text_color=TEXT_MUTED, anchor="w")
            v_host.pack(side="left", fill="x", expand=True)
            attach_tooltip(v_host, lambda full=full_url, lbl=v_host: full if lbl.cget("text") != full else "",
                           side="top")

            def _fit_vhost(event, lbl=v_host, full=full_url, fnt=vhost_font):
                avail = max(0, event.width - 8)
                measure = self._measure_label_text(lbl, fnt)
                fitted = elide_text_px(full, measure, avail)
                if lbl.cget("text") != fitted:
                    lbl.configure(text=fitted)

            vhost_wrap.bind("<Configure>", _fit_vhost, add="+")

            entry = {"name": full_name, "url": full_url, "frame": row, "shown": True, "badge": badge,
                     "buttons": (btn_web, btn_dir, btn_db, btn_del)}
            self._rows.append(entry)
            if full_name in self._deleting:
                self._paint_deleting(entry)

        self.apply_project_filter()

    def get_system_ram_load(self):
        try:
            import ctypes
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ('dwLength', ctypes.c_ulong),
                    ('dwMemoryLoad', ctypes.c_ulong),
                    ('ullTotalPhys', ctypes.c_ulonglong),
                    ('ullAvailPhys', ctypes.c_ulonglong),
                    ('ullTotalPageFile', ctypes.c_ulonglong),
                    ('ullAvailPageFile', ctypes.c_ulonglong),
                    ('ullTotalVirtual', ctypes.c_ulonglong),
                    ('ullAvailVirtual', ctypes.c_ulonglong),
                    ('sullAvailExtendedVirtual', ctypes.c_ulonglong),
                ]
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return stat.dwMemoryLoad
        except Exception:
            return 30

    def build_right_sidebar(self):
        pad_box = ctk.CTkFrame(self.right_panel, fg_color="transparent")
        pad_box.pack(fill="both", expand=True, padx=14, pady=16)

        # 1. Cabecera con título e indicador
        head_box = ctk.CTkFrame(pad_box, fg_color="transparent")
        head_box.pack(fill="x", pady=(0, 12))

        self.lbl_side_title = ctk.CTkLabel(head_box, text=t("sidebar_title"), font=ctk.CTkFont(size=14, weight="bold"),
                                          text_color=TEXT_DARK)
        self.lbl_side_title.pack(side="left")

        self.badge_stack_status = ctk.CTkLabel(head_box, text=t("status_standby"), font=ctk.CTkFont(size=9, weight="bold"),
                                              fg_color="#1E293B", text_color=TEXT_STATUS_OFF, corner_radius=6, padx=6, pady=2)
        self.badge_stack_status.pack(side="right")

        # 2. Tarjeta: Rendimiento del Sistema (RAM)
        card_ram = ctk.CTkFrame(pad_box, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        card_ram.pack(fill="x", pady=(0, 10))

        c_ram_pad = ctk.CTkFrame(card_ram, fg_color="transparent")
        c_ram_pad.pack(fill="x", padx=12, pady=10)

        ram_head = ctk.CTkFrame(c_ram_pad, fg_color="transparent")
        ram_head.pack(fill="x")
        self.lbl_side_ram_title = ctk.CTkLabel(ram_head, text=t("system_memory"), font=ctk.CTkFont(size=11, weight="bold"),
                                              text_color=TEXT_DARK)
        self.lbl_side_ram_title.pack(side="left")
        self.lbl_ram_pct = ctk.CTkLabel(ram_head, text="35%", font=ctk.CTkFont(size=11, weight="bold"),
                                       text_color=ACCENT_TEXT)
        self.lbl_ram_pct.pack(side="right")

        self.progress_bar = ctk.CTkProgressBar(c_ram_pad, height=6, corner_radius=3, fg_color=PROGRESS_BG, progress_color=ACCENT_BLUE)
        self.progress_bar.pack(fill="x", pady=(6, 4))
        self.progress_bar.set(0.35)

        self.ram_lbl = ctk.CTkLabel(c_ram_pad, text=t("ram_stack_active"), font=ctk.CTkFont(size=10),
                                    text_color=TEXT_MUTED)
        self.ram_lbl.pack(anchor="w")

        # 3. Tarjeta: Base de Datos MariaDB
        card_db = ctk.CTkFrame(pad_box, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        card_db.pack(fill="x", pady=(0, 10))

        c_db_pad = ctk.CTkFrame(card_db, fg_color="transparent")
        c_db_pad.pack(fill="x", padx=12, pady=10)

        db_head = ctk.CTkFrame(c_db_pad, fg_color="transparent")
        db_head.pack(fill="x", pady=(0, 6))
        ctk.CTkLabel(db_head, text="🐬 MariaDB Server", font=ctk.CTkFont(size=11, weight="bold"),
                     text_color=TEXT_DARK).pack(side="left")
        db_p = self.state_data.get('mariadb_port', 3307)
        port_db_txt = f"Puerto {db_p}" if i18n.get_lang() == "es" else f"Port {db_p}"
        self.lbl_side_db_port = ctk.CTkLabel(db_head, text=port_db_txt,
                                             font=ctk.CTkFont(size=9, weight="bold"),
                                             fg_color="#064E3B", text_color="#34D399", corner_radius=6, padx=5, pady=1)
        self.lbl_side_db_port.pack(side="right")

        r1 = ctk.CTkFrame(c_db_pad, fg_color="transparent")
        r1.pack(fill="x", pady=1)
        ctk.CTkLabel(r1, text="Host:", font=ctk.CTkFont(size=10), text_color=TEXT_MUTED).pack(side="left")
        ctk.CTkLabel(r1, text="127.0.0.1", font=ctk.CTkFont(size=10, family="Consolas", weight="bold"), text_color=TEXT_DARK).pack(side="right")

        r2 = ctk.CTkFrame(c_db_pad, fg_color="transparent")
        r2.pack(fill="x", pady=1)
        self.lbl_db_user_tag = ctk.CTkLabel(r2, text=t("db_user_label"), font=ctk.CTkFont(size=10), text_color=TEXT_MUTED)
        self.lbl_db_user_tag.pack(side="left")
        ctk.CTkLabel(r2, text="root", font=ctk.CTkFont(size=10, family="Consolas", weight="bold"), text_color=TEXT_DARK).pack(side="right")

        r3 = ctk.CTkFrame(c_db_pad, fg_color="transparent")
        r3.pack(fill="x", pady=1)
        self.lbl_db_pass_tag = ctk.CTkLabel(r3, text=t("db_pass_label"), font=ctk.CTkFont(size=10), text_color=TEXT_MUTED)
        self.lbl_db_pass_tag.pack(side="left")
        self.lbl_db_pass_val = ctk.CTkLabel(r3, text=t("db_no_pass"), font=ctk.CTkFont(size=10, family="Consolas", weight="bold"), text_color=TEXT_DARK)
        self.lbl_db_pass_val.pack(side="right")

        self.btn_copy_db = ctk.CTkButton(c_db_pad, text=t("btn_copy_conn"), font=ctk.CTkFont(size=10, weight="bold"),
                                         fg_color=BTN_SEC_BG, hover_color=BTN_SEC_HOVER, text_color=BTN_SEC_TEXT,
                                         height=24, corner_radius=6, border_width=1, border_color=BORDER,
                                         command=self.copy_db_connection)
        self.btn_copy_db.pack(fill="x", pady=(6, 0))

        self.btn_open_db = ctk.CTkButton(c_db_pad, text=t("btn_open_db_web"), font=ctk.CTkFont(size=10, weight="bold"),
                                         fg_color=BTN_SEC_BG, hover_color=BTN_SEC_HOVER, text_color="#C084FC",
                                         height=24, corner_radius=6, border_width=1, border_color=BORDER,
                                         command=lambda: self.open_db_manager())
        self.btn_open_db.pack(fill="x", pady=(4, 0))

        # 4. Tarjeta: Carpeta Activa de Proyectos
        card_dir = ctk.CTkFrame(pad_box, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        card_dir.pack(fill="x", pady=(0, 10))

        c_dir_pad = ctk.CTkFrame(card_dir, fg_color="transparent")
        c_dir_pad.pack(fill="x", padx=12, pady=10)

        self.lbl_side_dir_title = ctk.CTkLabel(c_dir_pad, text=t("projects_folder_card"), font=ctk.CTkFont(size=11, weight="bold"),
                                              text_color=TEXT_DARK)
        self.lbl_side_dir_title.pack(anchor="w", pady=(0, 4))

        p_chip = ctk.CTkFrame(c_dir_pad, fg_color=BG_ROW, corner_radius=8, border_width=1, border_color=BORDER)
        p_chip.pack(fill="x", pady=(0, 8))
        self.lbl_active_folder = ctk.CTkLabel(p_chip, text=core.get_projects_root(),
                                              font=ctk.CTkFont(size=10, family="Consolas", weight="bold"),
                                              text_color=ACCENT_TEXT, padx=8, pady=4, wraplength=210, justify="left")
        self.lbl_active_folder.pack(fill="x")

        dir_btns = ctk.CTkFrame(c_dir_pad, fg_color="transparent")
        dir_btns.pack(fill="x")

        self.btn_side_explore = ctk.CTkButton(dir_btns, text=t("explore"), font=ctk.CTkFont(size=10, weight="bold"),
                                              fg_color=BTN_SEC_BG, hover_color=BTN_SEC_HOVER, text_color=BTN_SEC_TEXT,
                                              height=26, corner_radius=8, border_width=1, border_color=BORDER,
                                              command=self.open_projects_dir)
        self.btn_side_explore.pack(side="left", fill="x", expand=True, padx=(0, 3))

        self.btn_side_change = ctk.CTkButton(dir_btns, text=t("change"), font=ctk.CTkFont(size=10, weight="bold"),
                                             fg_color=BTN_SEC_BG, hover_color=BTN_SEC_HOVER, text_color=BTN_SEC_TEXT,
                                             height=26, corner_radius=8, border_width=1, border_color=BORDER,
                                             command=self.open_settings_modal)
        self.btn_side_change.pack(side="right", fill="x", expand=True, padx=(3, 0))

        # 5. Botón inferior de Logs
        self.btn_side_logs = ctk.CTkButton(pad_box, text=t("btn_view_logs"), font=ctk.CTkFont(size=11, weight="bold"),
                                           fg_color=BTN_SEC_BG, hover_color=BTN_SEC_HOVER, text_color=BTN_SEC_TEXT,
                                           border_width=1, border_color=BORDER, height=32, corner_radius=10,
                                           command=self.open_logs_dir)
        self.btn_side_logs.pack(fill="x", side="bottom", pady=4)

    def switch_view(self, view_name):
        self.active_tab = view_name
        if view_name == "dashboard":
            self.btn_rail_dash.configure(fg_color=RAIL_ACTIVE, text_color="#FFFFFF")
            self.btn_rail_proj.configure(fg_color="transparent", text_color=RAIL_ICON_MUTED)
        else:
            self.btn_rail_dash.configure(fg_color="transparent", text_color=RAIL_ICON_MUTED)
            self.btn_rail_proj.configure(fg_color=RAIL_ACTIVE, text_color="#FFFFFF")
            self.load_projects_list()

    def refresh_status(self):
        status = core.get_status()

        self._paint_service_card(self.card_nginx, self.dot_nginx, status["nginx"]["running"])
        self._paint_service_card(self.card_php, self.dot_php, status["php"]["running"])
        self._paint_service_card(self.card_db, self.dot_db, status["mariadb"]["running"])

        self._paint_service_switch("nginx", status["nginx"]["running"])
        self._paint_service_switch("php", status["php"]["running"])
        self._paint_service_switch("mariadb", status["mariadb"]["running"])

        for name in ("nginx", "php", "mariadb"):
            self._svc_running[name] = status[name]["running"]
            self._paint_restart(name)

        php_v = status["php"]["version"]
        self.label_php_title.configure(text=f"PHP FastCGI ({php_v})")
        if self.php_var.get() != php_v:
            self.php_var.set(php_v)

        svc_text, svc_state = services_status_summary(status)
        if hasattr(self, "lbl_storage"):
            self.lbl_storage.configure(text=_ut("services_title"))
        if hasattr(self, "lbl_svc_state"):
            state_color = GREEN_SUCCESS if svc_state == "running" else (AMBER_WARN if svc_state == "partial" else TEXT_MUTED)
            self.lbl_svc_state.configure(text=f"· {svc_text}", text_color=state_color)

        busy = getattr(self, "_master_busy", False)
        if status["all_running"]:
            if not busy:
                self.btn_master.configure(text=t("btn_stop_stack"), fg_color=RED_ERROR, hover_color="#DC2626")
            if hasattr(self, "badge_stack_status"):
                self.badge_stack_status.configure(text=t("status_online"), fg_color="#064E3B", text_color="#34D399")
            if hasattr(self, "ram_lbl"):
                self.ram_lbl.configure(text=t("ram_stack_active"))
        else:
            if not busy:
                self.btn_master.configure(text=t("btn_start_stack"), fg_color=GREEN_SUCCESS, hover_color="#059669")
            if hasattr(self, "badge_stack_status"):
                if svc_state == "partial":
                    self.badge_stack_status.configure(text=_ut("status_partial"), fg_color="#453210", text_color="#FBBF24")
                else:
                    self.badge_stack_status.configure(text=t("status_standby"), fg_color="#1E293B", text_color=TEXT_STATUS_OFF)
            if hasattr(self, "ram_lbl"):
                self.ram_lbl.configure(text=t("ram_stack_active") if svc_state == "partial" else t("ram_stack_stopped"))

        ram_load = self.get_system_ram_load()
        if hasattr(self, "progress_bar"):
            self.progress_bar.set(ram_load / 100.0)
        if hasattr(self, "lbl_ram_pct"):
            self.lbl_ram_pct.configure(text=f"{ram_load}%")

        cur_dir = core.get_projects_root()
        self.lbl_active_folder.configure(text=cur_dir)

        db_port = status["config"].get("mariadb_port", 3307)
        if hasattr(self, "lbl_side_db_port"):
            port_lbl = f"Puerto {db_port}" if i18n.get_lang() == "es" else f"Port {db_port}"
            self.lbl_side_db_port.configure(text=port_lbl)
        if hasattr(self, "port_db_lbl"):
            self.port_db_lbl.configure(text=t("mariadb_card_sub", port=db_port))

        self._sync_update_ui()
        self.update_tray(status)

    def toggle_language(self):
        new_lang = "en" if i18n.get_lang() == "es" else "es"
        i18n.set_lang(new_lang)
        core.set_language(new_lang)
        self.state_data["language"] = new_lang
        self.apply_language()

    def apply_language(self):
        cur_lang = i18n.get_lang()
        self.btn_lang.configure(text="🌐 EN" if cur_lang == "es" else "🌐 ES")
        
        # 1. Top bar
        if hasattr(self, "lbl_dash_title"):
            self.lbl_dash_title.configure(text=_ut("dashboard_title"))

        # 2. Tarjetas de servicios
        if hasattr(self, "lbl_storage"):
            self.lbl_storage.configure(text=_ut("services_title"))
        if hasattr(self, "port_nginx_lbl"):
            self.port_nginx_lbl.configure(text=t("nginx_card_sub"))
        if hasattr(self, "port_php_lbl"):
            self.port_php_lbl.configure(text=t("php_card_sub"))

        # 3. Acceso rápido
        if hasattr(self, "lbl_quick"):
            self.lbl_quick.configure(text=t("quick_actions_title"))
        if hasattr(self, "btn_act_lar"):
            self.btn_act_lar.configure(text=f"⚡  {t('action_laravel')}")
        if hasattr(self, "btn_act_wp"):
            self.btn_act_wp.configure(text=f"🚀  {t('action_wordpress')}")
        if hasattr(self, "btn_act_local"):
            self.btn_act_local.configure(text=f"🌐  {t('action_localhost')}")
        if hasattr(self, "btn_act_terminal"):
            self.btn_act_terminal.configure(text=f"💻  {t('action_terminal')}")
        if hasattr(self, "btn_act_db"):
            self.btn_act_db.configure(text=f"🗄  {t('action_database')}")

        # 4. Tabla de proyectos
        if hasattr(self, "lbl_files"):
            self.lbl_files.configure(text=t("projects_table_title"))
        if hasattr(self, "btn_reload"):
            self.btn_reload.configure(text=t("reload_list"))
        if hasattr(self, "search_entry"):
            self.search_entry.configure(placeholder_text=t("search_placeholder"))
            self._paint_creating()

        # 5. Right Sidebar
        if hasattr(self, "lbl_side_title"):
            self.lbl_side_title.configure(text=t("sidebar_title"))
        if hasattr(self, "lbl_side_ram_title"):
            self.lbl_side_ram_title.configure(text=t("system_memory"))
        if hasattr(self, "lbl_db_user_tag"):
            self.lbl_db_user_tag.configure(text=t("db_user_label"))
        if hasattr(self, "lbl_db_pass_tag"):
            self.lbl_db_pass_tag.configure(text=t("db_pass_label"))
        if hasattr(self, "lbl_db_pass_val"):
            self.lbl_db_pass_val.configure(text=t("db_no_pass"))
        if hasattr(self, "btn_copy_db"):
            self.btn_copy_db.configure(text=t("btn_copy_conn"))
        if hasattr(self, "btn_open_db"):
            self.btn_open_db.configure(text=t("btn_open_db_web"))
        if hasattr(self, "lbl_side_dir_title"):
            self.lbl_side_dir_title.configure(text=t("projects_folder_card"))
        if hasattr(self, "btn_side_explore"):
            self.btn_side_explore.configure(text=t("explore"))
        if hasattr(self, "btn_side_change"):
            self.btn_side_change.configure(text=t("change"))
        if hasattr(self, "btn_side_logs"):
            self.btn_side_logs.configure(text=t("btn_view_logs"))

        # Aviso de actualización
        if hasattr(self, "lbl_update"):
            self.lbl_update.configure(text=t("update_available", version=self.update_info["version"]))
            if str(self.btn_update.cget("state")) != "disabled":
                self.btn_update.configure(text=self._update_btn_text())

        self._sync_update_ui()

        # 6. Refrescar estado y lista de proyectos
        self.refresh_status()
        self.load_projects_list()

    def auto_refresh_loop(self):
        try:
            self.refresh_status()
            # Detección y recarga automática si los proyectos en disco cambiaron
            try:
                current_projects = [p["name"] for p in core.list_projects()]
                if getattr(self, "_last_project_names", None) is not None:
                    if self._last_project_names != current_projects:
                        self._last_project_names = current_projects
                        self.load_projects_list()
                else:
                    self._last_project_names = current_projects
            except Exception:
                pass
        finally:
            # El ciclo sigue aunque el refresco falle; el error sube a Tk, que lo informa como siempre
            self.after(3000, self.auto_refresh_loop)

    @staticmethod
    def _blend(c1, c2, f):
        """Mezcla dos colores #RRGGBB: f=0 devuelve c1, f=1 devuelve c2."""
        a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
        return "#" + "".join(f"{round(x + (y - x) * f):02X}" for x, y in zip(a, b))

    def _animate_master(self, base, step=0):
        """Anima el botón principal mientras trabaja: puntos que avanzan y color que pulsa."""
        if not getattr(self, "_master_busy", False):
            return
        dots = "." * (step % 4)
        wave = abs(((step % 16) / 8) - 1)  # 1 -> 0 -> 1: sube y baja suave
        self.btn_master.configure(text=t("processing").rstrip(".") + dots,
                                  fg_color=self._blend(base, "#000000", 0.35 * wave))
        self.after(120, lambda: self._animate_master(base, step + 1))

    def toggle_services(self):
        if getattr(self, "_master_busy", False) or getattr(self, "_svc_busy", None):
            return
        status = core.get_status()
        base = RED_ERROR if status["all_running"] else GREEN_SUCCESS
        self._master_busy = True
        self.btn_master.configure(state="disabled", text_color_disabled="#FFFFFF")
        for name in self._restart_btns:
            self._paint_restart(name)
        self._animate_master(base)

        def finish():
            self._master_busy = False
            self.btn_master.configure(state="normal")
            self.refresh_status()

        def run():
            try:
                if status["all_running"]:
                    core.stop_services()
                else:
                    core.start_services(self.php_var.get())
            finally:
                self.after(100, finish)

        threading.Thread(target=run, daemon=True).start()

    def on_switch_php(self, ver):
        def run():
            core.switch_php(ver)
            self.after(100, self.refresh_status)

        threading.Thread(target=run, daemon=True).start()

    def center_modal(self, modal, width, height):
        """Centra el diálogo sobre la ventana principal.

        CustomTkinter escala el tamaño con el zoom de Windows pero no la posición,
        por eso se centra con el tamaño real en píxeles y se mantiene dentro de la pantalla.
        """
        modal.update_idletasks()
        self.update_idletasks()
        try:
            scale = modal._get_window_scaling()
        except Exception:
            scale = 1.0
        real_w, real_h = int(width * scale), int(height * scale)
        # La posición del diálogo incluye su barra de título: se compensa igual que en la ventana principal
        bar = max(0, self.winfo_rooty() - self.winfo_y())
        x = self.winfo_x() + (self.winfo_width() - real_w) // 2
        y = self.winfo_y() + (self.winfo_height() + bar - (real_h + bar)) // 2
        # winfo_screen* viene en unidades lógicas; las posiciones, en píxeles reales
        screen_w = int(self.winfo_screenwidth() * scale)
        screen_h = int(self.winfo_screenheight() * scale)
        x = max(0, min(x, screen_w - real_w))
        y = max(0, min(y, screen_h - real_h))
        modal.geometry(f"{width}x{height}+{x}+{y}")
        self._apply_window_icon(modal)

    def _apply_window_icon(self, win):
        if hasattr(self, "icon_path") and self.icon_path and os.path.exists(self.icon_path):
            try:
                win.after(80, lambda: win.iconbitmap(self.icon_path) if win.winfo_exists() else None)
            except Exception:
                pass

    def show_dark_alert(self, title, message, alert_type="info", callback=None, height=210):
        win = ctk.CTkToplevel(self)
        win.title("AetherStack")
        win.resizable(False, False)
        win.configure(fg_color=BG_CARD)
        win.attributes("-topmost", True)
        win.transient(self)

        self.center_modal(win, 440, height)

        pad = ctk.CTkFrame(win, fg_color="transparent")
        pad.pack(fill="both", expand=True, padx=22, pady=18)

        head = ctk.CTkFrame(pad, fg_color="transparent")
        head.pack(fill="x", pady=(0, 8))

        icon_char ="✓" if alert_type == "success" else ("✕" if alert_type == "error" else ("⚠" if alert_type == "warning" else "ℹ"))
        icon_bg = "#064E3B" if alert_type == "success" else ("#451A1A" if alert_type == "error" else ("#453210" if alert_type == "warning" else "#1E293B"))
        icon_fg = "#10B981" if alert_type == "success" else ("#EF4444" if alert_type == "error" else ("#F59E0B" if alert_type == "warning" else "#38BDF8"))

        badge = ctk.CTkLabel(head, text=icon_char, width=32, height=32, corner_radius=16,
                             fg_color=icon_bg, text_color=icon_fg, font=ctk.CTkFont(size=16, weight="bold"))
        badge.pack(side="left", padx=(0, 10))

        ctk.CTkLabel(head, text=title, font=ctk.CTkFont(size=14, weight="bold"),
                     text_color=TEXT_DARK).pack(side="left", anchor="w")

        ctk.CTkLabel(pad, text=message, font=ctk.CTkFont(size=11), text_color=TEXT_MUTED,
                     wraplength=380, justify="left").pack(anchor="w", pady=(0, 16))

        def close():
            win.destroy()
            if callback:
                callback()

        btn = ctk.CTkButton(pad, text=t("understood"), height=32, corner_radius=10,
                            fg_color=ACCENT_BLUE, hover_color="#1D4ED8", text_color="#FFFFFF",
                            font=ctk.CTkFont(size=11, weight="bold"), command=close)
        btn.pack(fill="x")

        win.bind("<Return>", lambda e: close())
        win.bind("<Escape>", lambda e: close())
        win.grab_set()
        win.after(80, btn.focus)
        return win

    def show_dark_confirm(self, title, message, confirm_text="Eliminar", on_confirm=None, danger=True, require_text=None, height=210):
        win = ctk.CTkToplevel(self)
        win.title("AetherStack")
        win.resizable(False, False)
        win.configure(fg_color=BG_CARD)
        win.attributes("-topmost", True)
        win.transient(self)

        self.center_modal(win, 440, height)

        pad = ctk.CTkFrame(win, fg_color="transparent")
        pad.pack(fill="both", expand=True, padx=22, pady=18)

        head = ctk.CTkFrame(pad, fg_color="transparent")
        head.pack(fill="x", pady=(0, 8))

        badge = ctk.CTkLabel(head, text="🗑" if danger else "⬆", width=32, height=32, corner_radius=16,
                             fg_color="#451A1A" if danger else "#1E3A8A",
                             text_color="#EF4444" if danger else ACCENT_TEXT, font=ctk.CTkFont(size=16))
        badge.pack(side="left", padx=(0, 10))

        ctk.CTkLabel(head, text=title, font=ctk.CTkFont(size=14, weight="bold"),
                     text_color=TEXT_DARK).pack(side="left", anchor="w")

        ctk.CTkLabel(pad, text=message, font=ctk.CTkFont(size=11), text_color=TEXT_MUTED,
                     wraplength=380, justify="left").pack(anchor="w", pady=(0, 16 if not require_text else 8))

        entry_confirm = None
        if require_text:
            ctk.CTkLabel(pad, text=t("modal_delete_type", name=require_text), font=ctk.CTkFont(size=11),
                         text_color=TEXT_DARK, wraplength=380, justify="left").pack(anchor="w", pady=(0, 4))
            entry_confirm = ctk.CTkEntry(pad, fg_color=BG_ROW, text_color=TEXT_DARK,
                                         border_color=BORDER, corner_radius=10)
            entry_confirm.pack(fill="x", pady=(0, 14))
            entry_confirm.focus_set()

        btn_row = ctk.CTkFrame(pad, fg_color="transparent")
        btn_row.pack(fill="x")

        def close():
            win.destroy()

        def confirm():
            if require_text and entry_confirm.get() != require_text:
                return
            win.destroy()
            if on_confirm:
                on_confirm()

        btn_cancel = ctk.CTkButton(btn_row, text=t("cancel"), height=32, corner_radius=10,
                                   fg_color=BTN_SEC_BG, hover_color=BTN_SEC_HOVER, text_color=BTN_SEC_TEXT,
                                   border_width=1, border_color=BORDER, command=close)
        btn_cancel.pack(side="left", fill="x", expand=True, padx=(0, 6))

        btn_del = ctk.CTkButton(btn_row, text=confirm_text, height=32, corner_radius=10,
                                fg_color="#DC2626" if danger else ACCENT_BLUE,
                                hover_color="#B91C1C" if danger else "#1D4ED8", text_color="#FFFFFF",
                                font=ctk.CTkFont(size=11, weight="bold"), command=confirm)
        btn_del.pack(side="right", fill="x", expand=True, padx=(6, 0))

        if require_text:
            btn_del.configure(state="disabled")

            def check_text(_e=None):
                ok = entry_confirm.get() == require_text
                btn_del.configure(state="normal" if ok else "disabled")

            entry_confirm.bind("<KeyRelease>", check_text)
            entry_confirm.bind("<Return>", lambda e: confirm())

        win.bind("<Escape>", lambda e: close())
        win.grab_set()
        win.after(80, btn_cancel.focus)
        return win

    def _paint_creating(self):
        """Aviso en la tarjeta de proyectos y botones de crear bloqueados mientras hay una creación."""
        if self._creating:
            text = t("creating_project", name=elide_text(self._creating, 24))
            self.lbl_creating.configure(text=text.replace("……", "…"))  # nombre recortado: un solo "…"
            self.lbl_creating.pack(side="left", padx=(10, 0))
        else:
            self.lbl_creating.pack_forget()
        for button in (self.btn_act_lar, self.btn_act_wp):
            button.configure(state="disabled" if self._creating else "normal")

    def _create_project(self, ptype, name):
        if self._creating:
            return
        self._creating = name
        self._paint_creating()

        def run():
            try:
                create = core.create_project_laravel if ptype == "laravel" else core.create_project_wordpress
                success, msg = create(name)
            except Exception as exc:
                success, msg = False, str(exc) or type(exc).__name__
            self.after(0, lambda: self._create_done(ptype, name, success, msg))

        threading.Thread(target=run, daemon=True).start()

    def _create_done(self, ptype, name, success, msg):
        self._creating = None
        self._paint_creating()
        self.load_projects_list()
        self.refresh_status()
        if not success:
            self.after(50, lambda: self.show_dark_alert(t("alert_create_error_title"), msg, alert_type="error"))
            return
        db_p = self.state_data.get("mariadb_port", 3307)
        self.after(50, lambda: self.show_dark_alert(
            t("alert_project_created_title"),
            t("alert_project_created_msg", type=ptype.capitalize(), name=name, port=db_p),
            alert_type="success"
        ))
        if "Aviso:" in msg:
            note = msg[msg.index("Aviso:"):]
            self.after(400, lambda: self.show_dark_alert(
                t("alert_project_created_title"), note, alert_type="warning"))

    def prompt_project(self, ptype):
        if self._creating:
            return
        status = core.get_status()
        if not status["all_running"]:
            self.show_dark_alert(
                t("alert_services_stopped_title"),
                t("alert_services_stopped_msg"),
                alert_type="warning"
            )
            return

        win = ctk.CTkToplevel(self)
        is_lar = ptype.lower() == "laravel"
        title_txt = t("modal_create_laravel_title") if is_lar else t("modal_create_wp_title")
        icon_char = "⚡" if is_lar else "🚀"

        win.title(title_txt)
        win.resizable(False, False)
        win.configure(fg_color=BG_CARD)
        win.attributes('-topmost', True)
        win.transient(self)
        self.center_modal(win, 420, 220)

        pad = ctk.CTkFrame(win, fg_color="transparent")
        pad.pack(fill="both", expand=True, padx=22, pady=18)

        # Cabecera con icono y título
        head = ctk.CTkFrame(pad, fg_color="transparent")
        head.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(head, text=icon_char, font=ctk.CTkFont(size=18)).pack(side="left", padx=(0, 8))
        ctk.CTkLabel(head, text=title_txt, font=ctk.CTkFont(size=14, weight="bold"),
                     text_color=TEXT_DARK).pack(side="left")

        ctk.CTkLabel(pad, text=t("modal_create_name_lbl"),
                     font=ctk.CTkFont(size=11), text_color=TEXT_MUTED).pack(anchor="w", pady=(0, 6))

        entry_name = ctk.CTkEntry(pad, placeholder_text=t("modal_create_placeholder"),
                                  fg_color=BG_ROW, border_color=BORDER, text_color=TEXT_DARK,
                                  height=34, corner_radius=10, font=ctk.CTkFont(size=12))
        entry_name.pack(fill="x", pady=(0, 16))
        win.after(80, entry_name.focus)

        def on_confirm():
            name = entry_name.get().strip()
            if not name:
                return
            if not core.is_valid_project_name(name):
                self.show_dark_alert(t("alert_create_error_title"), t("alert_invalid_name_msg"), alert_type="error")
                return

            status = core.get_status()
            if not status["all_running"]:
                win.destroy()
                self.show_dark_alert(
                    t("alert_services_stopped_title"),
                    t("alert_services_stopped_msg"),
                    alert_type="warning"
                )
                return

            win.destroy()
            self._create_project(ptype, name)

        def on_cancel():
            win.destroy()

        entry_name.bind("<Return>", lambda e: on_confirm())
        win.bind("<Escape>", lambda e: on_cancel())

        btn_row = ctk.CTkFrame(pad, fg_color="transparent")
        btn_row.pack(fill="x")

        btn_cancel = ctk.CTkButton(btn_row, text=t("cancel"), height=32, corner_radius=10,
                                   fg_color=BTN_SEC_BG, hover_color=BTN_SEC_HOVER, text_color=BTN_SEC_TEXT,
                                   border_width=1, border_color=BORDER, command=on_cancel)
        btn_cancel.pack(side="left", fill="x", expand=True, padx=(0, 6))

        btn_ok = ctk.CTkButton(btn_row, text=t("modal_create_btn"), height=32, corner_radius=10,
                               fg_color=ACCENT_BLUE, hover_color="#1D4ED8", text_color="#FFFFFF",
                               font=ctk.CTkFont(size=11, weight="bold"), command=on_confirm)
        btn_ok.pack(side="right", fill="x", expand=True, padx=(6, 0))

        win.grab_set()

    def _delete_project(self, name):
        if name in self._deleting:
            return
        self._deleting.add(name)
        for row in self._rows:
            if row["name"] == name:
                self._paint_deleting(row)

        def run():
            try:
                with self._delete_lock:
                    success, msg = core.delete_project(name, delete_db=True)
            except Exception as exc:
                success, msg = False, str(exc) or type(exc).__name__
            try:
                self.after(0, lambda: self._delete_done(name, success, msg))
            except (RuntimeError, tk.TclError):
                pass  # la ventana se cerró mientras se borraba

        # Sin daemon: cerrar la app no deja el borrado a medias
        threading.Thread(target=run, daemon=False).start()

    def _delete_done(self, name, success, msg):
        self._deleting.discard(name)
        self.load_projects_list()
        self.refresh_status()
        if not success:
            self.after(50, lambda: self.show_dark_alert(t("alert_delete_error_title"), msg, alert_type="error"))

    def delete_project_modal(self, name):
        if name in self._deleting:
            return
        db_name = core.db_name_for(name)
        self.show_dark_confirm(
            t("modal_delete_title"),
            t("modal_delete_msg", name=name, db_name=db_name),
            confirm_text=t("modal_delete_btn"),
            on_confirm=lambda: self._delete_project(name),
            require_text=name
        )

    def open_settings_modal(self):
        win = ctk.CTkToplevel(self)
        win.title(t("settings_title"))
        win.resizable(False, False)
        win.configure(fg_color=BG_CARD)
        win.attributes('-topmost', True)
        win.transient(self)
        self.center_modal(win, 450, 470)

        ctk.CTkLabel(win, text=t("settings_title"), font=ctk.CTkFont(size=16, weight="bold"),
                     text_color=TEXT_DARK).pack(anchor="w", padx=22, pady=(18, 4))
        ctk.CTkLabel(win, text="Personaliza la ubicación de tus proyectos y puertos locales." if i18n.get_lang() == "es" else "Customize your projects folder and local service ports.",
                     font=ctk.CTkFont(size=11), text_color=TEXT_MUTED).pack(anchor="w", padx=22, pady=(0, 14))

        f_box = ctk.CTkFrame(win, fg_color="transparent")
        f_box.pack(fill="x", padx=22, pady=4)
        ctk.CTkLabel(f_box, text=t("settings_folder_lbl"), font=ctk.CTkFont(size=11, weight="bold"),
                     text_color=TEXT_DARK).pack(anchor="w")

        dir_row = ctk.CTkFrame(f_box, fg_color="transparent")
        dir_row.pack(fill="x", pady=4)

        entry_dir = ctk.CTkEntry(dir_row, fg_color=BG_ROW, text_color=TEXT_DARK,
                                 border_color=BORDER, corner_radius=10)
        entry_dir.insert(0, core.get_projects_root())
        entry_dir.pack(side="left", fill="x", expand=True, padx=(0, 6))

        def browse():
            f = filedialog.askdirectory(title=t("settings_folder_lbl"))
            if f:
                entry_dir.delete(0, "end")
                entry_dir.insert(0, f)

        ctk.CTkButton(dir_row, text=t("browse"), width=80, fg_color=BTN_SEC_BG,
                      hover_color=BTN_SEC_HOVER, text_color=BTN_SEC_TEXT, corner_radius=10,
                      border_width=1, border_color=BORDER, command=browse).pack(side="right")

        p_row = ctk.CTkFrame(win, fg_color="transparent")
        p_row.pack(fill="x", padx=22, pady=6)

        c1 = ctk.CTkFrame(p_row, fg_color="transparent")
        c1.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkLabel(c1, text="Puerto Nginx" if i18n.get_lang() == "es" else "Nginx Port", font=ctk.CTkFont(size=11, weight="bold"), text_color=TEXT_DARK).pack(anchor="w")
        entry_nginx = ctk.CTkEntry(c1, fg_color=BG_ROW, text_color=TEXT_DARK, border_color=BORDER, corner_radius=10)
        entry_nginx.insert(0, str(self.state_data.get("nginx_port", 80)))
        entry_nginx.pack(fill="x", pady=4)

        c2 = ctk.CTkFrame(p_row, fg_color="transparent")
        c2.pack(side="right", fill="x", expand=True, padx=(6, 0))
        ctk.CTkLabel(c2, text=t("settings_port_lbl"), font=ctk.CTkFont(size=11, weight="bold"), text_color=TEXT_DARK).pack(anchor="w")
        entry_db = ctk.CTkEntry(c2, fg_color=BG_ROW, text_color=TEXT_DARK, border_color=BORDER, corner_radius=10)
        entry_db.insert(0, str(self.state_data.get("mariadb_port", 3307)))
        entry_db.pack(fill="x", pady=4)

        t_row = ctk.CTkFrame(win, fg_color="transparent")
        t_row.pack(fill="x", padx=22, pady=6)
        c3 = ctk.CTkFrame(t_row, fg_color="transparent")
        c3.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkLabel(c3, text=t("settings_tld_lbl"), font=ctk.CTkFont(size=11, weight="bold"),
                     text_color=TEXT_DARK).pack(anchor="w")
        entry_tld = ctk.CTkEntry(c3, fg_color=BG_ROW, text_color=TEXT_DARK, border_color=BORDER, corner_radius=10)
        entry_tld.insert(0, vhosts.normalize_tld(self.state_data.get("vhost_tld")))
        entry_tld.pack(fill="x", pady=4)
        c4 = ctk.CTkFrame(t_row, fg_color="transparent")
        c4.pack(side="right", fill="x", expand=True, padx=(6, 0))
        ctk.CTkLabel(c4, text=" ", font=ctk.CTkFont(size=11)).pack(anchor="w")
        btn_sync = ctk.CTkButton(c4, text=t("btn_import_sync"), height=28, corner_radius=10,
                                 fg_color=BTN_SEC_BG, hover_color=BTN_SEC_HOVER, text_color=BTN_SEC_TEXT,
                                 border_width=1, border_color=BORDER, font=ctk.CTkFont(size=11, weight="bold"))
        btn_sync.configure(command=lambda: self.import_and_sync(entry_tld.get(), btn_sync))
        btn_sync.pack(fill="x", pady=4)
        ctk.CTkLabel(win, text=t("settings_hosts_hint"), font=ctk.CTkFont(size=10), text_color=TEXT_MUTED,
                     wraplength=400, justify="left").pack(anchor="w", padx=22, pady=(0, 2))

        auto_php_var = ctk.BooleanVar(value=bool(self.state_data.get("auto_php_patches", False)))
        ctk.CTkCheckBox(win, text=t("settings_auto_php"), variable=auto_php_var,
                        font=ctk.CTkFont(size=11), text_color=TEXT_DARK,
                        fg_color=ACCENT_BLUE, hover_color="#1D4ED8", border_color=BTN_SEC_HOVER,
                        checkmark_color="#FFFFFF", checkbox_width=18, checkbox_height=18,
                        corner_radius=5).pack(anchor="w", padx=22, pady=(12, 0))

        def save():
            projects_dir = entry_dir.get().strip()
            try:
                nginx_port = int(entry_nginx.get())
                db_port = int(entry_db.get())
            except ValueError:
                self.show_dark_alert(t("settings_title"), t("alert_invalid_settings_msg"), alert_type="error")
                return
            valid_ports = all(1 <= p_ <= 65535 for p_ in (nginx_port, db_port)) and nginx_port != db_port
            if not valid_ports or not core.is_safe_projects_dir(projects_dir):
                self.show_dark_alert(t("settings_title"), t("alert_invalid_settings_msg"), alert_type="error")
                return
            new_conf = {
                "projects_dir": projects_dir,
                "nginx_port": nginx_port,
                "mariadb_port": db_port,
                "auto_php_patches": bool(auto_php_var.get())
            }
            core.update_global_config(new_conf)
            self.state_data = core.load_state()
            self.refresh_status()
            win.destroy()
            self.show_dark_alert(t("settings_title"), t("settings_saved"), alert_type="success")

        ctk.CTkButton(win, text=t("save_changes"), fg_color=ACCENT_BLUE, hover_color="#1D4ED8",
                      text_color="#FFFFFF", height=38, corner_radius=12,
                      command=save).pack(fill="x", padx=22, pady=(16, 0))

    def import_and_sync(self, tld, btn):
        """Adopta los proyectos que ya están en la carpeta y actualiza el archivo hosts (pide permiso a Windows)."""
        core.update_global_config({"vhost_tld": vhosts.normalize_tld(tld)})
        self.state_data = core.load_state()
        btn.configure(state="disabled", text=t("sync_running"))

        def run():
            try:
                adopted = core.adopt_existing_projects()
                result = core.sync_hosts()
            except Exception:
                adopted, result = [], "error"
            self.after(0, lambda: self._sync_done(btn, len(adopted), result))
        threading.Thread(target=run, daemon=True).start()

    def _sync_done(self, btn, count, result):
        try:
            btn.configure(state="normal", text=t("btn_import_sync"))
        except Exception:
            pass  # el modal ya se cerró
        kind = "success" if result in ("updated", "unchanged") else ("warning" if result == "cancelled" else "error")
        self.show_dark_alert(t("settings_title"), t("sync_" + result, count=count), alert_type=kind)
        self.load_projects_list()

    def open_localhost(self):
        port = self.state_data.get("nginx_port", 80)
        url = f"http://localhost:{port}" if port != 80 else "http://localhost"
        webbrowser.open(url)

    def open_folder(self, path):
        """Abre una carpeta en el Explorador sin pasar por el shell."""
        if os.path.isdir(path):
            os.startfile(path)

    def open_projects_dir(self):
        self.open_folder(core.get_projects_root())

    def copy_db_connection(self):
        port = self.state_data.get("mariadb_port", 3307)
        conn_str = f"mysql -h 127.0.0.1 -P {port} -u root"
        self.clipboard_clear()
        self.clipboard_append(conn_str)
        self.update()
        self.show_dark_alert("MariaDB Server", f"{t('alert_conn_copied_msg')}\n\n{conn_str}", alert_type="info")

    def open_logs_dir(self):
        logs_dir = os.path.join(core.BASE_DIR, "logs")
        os.makedirs(logs_dir, exist_ok=True)
        self.open_folder(logs_dir)

    def open_terminal(self):
        ver = self.php_var.get()
        if ver not in core.get_installed_php_versions():
            return
        p_dir = core.get_projects_root()
        php_dir = os.path.join(core.BIN_DIR, "php", f"php-{ver}")
        mariadb_bin = os.path.join(core.BIN_DIR, "mariadb")
        composer_dir = os.path.join(core.BIN_DIR, "composer")
        env = os.environ.copy()
        env["PATH"] = os.pathsep.join([php_dir, composer_dir, mariadb_bin, env.get("PATH", "")])
        subprocess.Popen(["cmd.exe", "/k", f"echo AetherStack Dev Shell (PHP {ver})"],
                         cwd=p_dir, env=env, creationflags=subprocess.CREATE_NEW_CONSOLE)

    def open_db_manager(self, db_name=None):
        status = core.get_status()
        if not status["all_running"]:
            self.show_dark_alert(
                t("action_database"),
                t("alert_db_offline_msg"),
                alert_type="warning"
            )
            return
        core.open_db_manager(db_name)

if __name__ == "__main__":
    # Una sola copia: si ya hay una (quizá oculta en la bandeja), se le pide que se muestre
    _handle, _first = single_instance.acquire(wait_seconds=4)
    if not _first:
        single_instance.request_show(core.CONF_DIR)
        sys.exit(0)
    app = AetherDribbbleApp()
    app._instance_handle = _handle
    app.mainloop()
