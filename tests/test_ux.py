"""Pruebas de UX del dashboard (app.py).

Cubren la lógica pura (recorte de texto, estado real de servicios, textos ES/EN,
tokens neutros) en cualquier entorno Python, y las pruebas de layout/widgets reales
cuando CustomTkinter está instalado.
"""
import importlib
import importlib.util
import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

HAS_CTK = importlib.util.find_spec("customtkinter") is not None


def _import_app_module():
    """Importa app.py sin lanzar messagebox/sys.exit si falta customtkinter."""
    if "app" in sys.modules:
        return sys.modules["app"]
    if HAS_CTK:
        return importlib.import_module("app")

    stub = types.ModuleType("customtkinter")
    stub.set_appearance_mode = lambda *_a, **_k: None
    stub.set_default_color_theme = lambda *_a, **_k: None

    class _DummyCTk:
        pass

    stub.CTk = _DummyCTk
    with mock.patch.dict(sys.modules, {"customtkinter": stub}):
        return importlib.import_module("app")


app = _import_app_module()
import core  # noqa: E402
import i18n  # noqa: E402
import tray  # noqa: E402


class ElideTextTests(unittest.TestCase):
    def test_elide_text_conserva_cortos_y_recorta_largos(self):
        self.assertEqual(app.elide_text("hola", 10), "hola")
        self.assertEqual(app.elide_text("elcancernoesperaIA", 10), "elcancern…")
        self.assertEqual(app.elide_text("abcdef", 1), "…")
        self.assertEqual(app.elide_text("abcdef", 0), "")

    def test_elide_text_px_ajusta_al_ancho_disponible(self):
        measure = lambda s: len(s) * 8  # 8 px por carácter
        self.assertEqual(app.elide_text_px("http://a.local", measure, 200), "http://a.local")
        short = app.elide_text_px("http://elcancernoesperaIA.local", measure, 120)
        self.assertTrue(short.endswith("…"))
        self.assertLessEqual(measure(short), 120)
        self.assertEqual(app.elide_text_px("http://a.local", measure, 4), "")


class ServicesHeadingAndTokensTests(unittest.TestCase):
    def test_titulo_servicios_no_miente_cuando_todo_esta_detenido(self):
        stopped = {
            "nginx": {"running": False},
            "php": {"running": False},
            "mariadb": {"running": False},
        }
        txt_es, state_es = app.services_status_summary(stopped, lang="es")
        txt_en, state_en = app.services_status_summary(stopped, lang="en")
        self.assertEqual(state_es, "stopped")
        self.assertEqual(state_en, "stopped")
        self.assertEqual(txt_es, "Detenidos")
        self.assertEqual(txt_en, "Stopped")
        self.assertNotIn("Ejecución", app._ut("services_title", lang="es"))
        self.assertNotIn("Running", app._ut("services_title", lang="en"))

    def test_resumen_servicios_parcial_y_activo_en_es_y_en(self):
        partial = {
            "nginx": {"running": True},
            "php": {"running": False},
            "mariadb": {"running": True},
        }
        self.assertEqual(app.services_status_summary(partial, lang="es"), ("2/3 activos", "partial"))
        self.assertEqual(app.services_status_summary(partial, lang="en"), ("2/3 active", "partial"))

        running = {
            "nginx": {"running": True},
            "php": {"running": True},
            "mariadb": {"running": True},
        }
        self.assertEqual(app.services_status_summary(running, lang="es"), ("3/3 activos", "running"))
        self.assertEqual(app.services_status_summary(running, lang="en"), ("3/3 active", "running"))

    def test_textos_ux_tienen_paridad_es_y_en(self):
        self.assertEqual(set(app._UX_TEXTS["es"].keys()), set(app._UX_TEXTS["en"].keys()))
        for lang in ("es", "en"):
            for k, val in app._UX_TEXTS[lang].items():
                self.assertTrue(val.strip(), f"Texto vacío en {lang}.{k}")

    def test_colores_apagados_son_neutros_no_rojos(self):
        self.assertFalse(hasattr(app, "SWITCH_OFF_RED"))
        for hex_color in (app.SWITCH_OFF_NEUTRAL, app.DOT_OFF_NEUTRAL):
            r = int(hex_color[1:3], 16)
            g = int(hex_color[3:5], 16)
            b = int(hex_color[5:7], 16)
            # En un tono neutro (slate/gris), el rojo no domina sobre verde y azul
            self.assertLessEqual(r, b, f"{hex_color} parece rojizo")
            self.assertLess(abs(r - g), 40, f"{hex_color} no es neutro")


@unittest.skipUnless(HAS_CTK, "customtkinter no instalado en este intérprete")
class DashboardLayoutUITests(unittest.TestCase):
    def setUp(self):
        self._orig_lang = i18n.get_lang()
        self._fake_status = {
            "nginx": {"running": False},
            "php": {"running": False, "version": "8.5"},
            "mariadb": {"running": False},
            "all_running": False,
            "config": {"mariadb_port": 3307},
        }
        self._fake_projects = [
            {
                "name": "proyecto-con-nombre-sumamente-largo-para-probar-recorte-total",
                "type": "WordPress",
                "vhost": "http://proyecto-con-nombre-sumamente-largo-para-probar-recorte-total.local",
                "path": os.path.join(ROOT, "projects", "p1"),
            },
            {
                "name": "elcancernoesperaIA",
                "type": "WordPress",
                "vhost": "http://elcancernoesperaIA.local",
                "path": os.path.join(ROOT, "projects", "p2"),
            },
            {
                "name": "api-laravel",
                "type": "Laravel",
                "vhost": "http://api-laravel.local",
                "path": os.path.join(ROOT, "projects", "p3"),
            },
        ]
        patches = [
            mock.patch.object(core, "load_state", return_value={"language": "es", "php_version": "8.5", "mariadb_port": 3307, "check_updates": False}),
            mock.patch.object(core, "get_status", side_effect=lambda: self._fake_status),
            mock.patch.object(core, "list_projects", side_effect=lambda: list(self._fake_projects)),
            mock.patch.object(core, "get_projects_root", return_value=r"D:\LabIA\web"),
            mock.patch.object(core, "get_installed_php_versions", return_value=["8.4", "8.5"]),
            mock.patch.object(core, "write_default_index", return_value=None),
            mock.patch.object(core, "check_for_update", return_value=None),
            mock.patch.object(core, "set_language", return_value=None),
            mock.patch.object(tray, "AVAILABLE", False),
            mock.patch.object(app.AetherDribbbleApp, "auto_refresh_loop", return_value=None),
            mock.patch.object(app.AetherDribbbleApp, "start_update_check", return_value=None),
            mock.patch.object(app.AetherDribbbleApp, "start_services_update_check", return_value=None),
            mock.patch.object(app.AetherDribbbleApp, "_poll_show_request", return_value=None),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

        self.win = app.AetherDribbbleApp()
        self.win.update()
        self.addCleanup(self._cleanup_win)

    def _cleanup_win(self):
        i18n.set_lang(self._orig_lang)
        try:
            self.win.destroy()
        except Exception:
            pass

    def test_fila_larga_no_aplasta_botones_y_borrar_va_al_final_separado(self):
        rows = self.win.scroll_table.winfo_children()
        self.assertEqual(len(rows), 3)
        first_row = rows[0]
        # Primer hijo de la fila es el contenedor de acciones (packeado primero a la derecha)
        actions = first_row.winfo_children()[0]
        children = actions.winfo_children()
        # [btn_web, btn_dir, btn_db, sep, btn_del]
        self.assertEqual(len(children), 5)
        btn_web, btn_dir, btn_db, sep, btn_del = children
        self.assertEqual(btn_web.cget("text"), "🌐")
        self.assertEqual(btn_dir.cget("text"), "📁")
        self.assertEqual(btn_db.cget("text"), "🗄")
        self.assertEqual(btn_del.cget("text"), "🗑")

        scale = btn_del._get_widget_scaling()
        expected_min = int(26 * scale)
        for btn in (btn_web, btn_dir, btn_db, btn_del):
            self.assertGreaterEqual(btn.winfo_width(), expected_min, f"Botón {btn.cget('text')} encogido")

        # Borrar es la última acción a la derecha y está separado más que los botones seguros entre sí
        gap_safe = btn_dir.winfo_x() - (btn_web.winfo_x() + btn_web.winfo_width())
        gap_del = btn_del.winfo_x() - (btn_db.winfo_x() + btn_db.winfo_width())
        self.assertGreater(btn_del.winfo_x(), btn_db.winfo_x())
        self.assertGreater(gap_del, gap_safe * 2)
        self.assertGreater(sep.winfo_x(), btn_db.winfo_x())
        self.assertLess(sep.winfo_x(), btn_del.winfo_x())

        # El texto largo del nombre y URL queda recortado con elipsis
        name_lbl = first_row.winfo_children()[2]
        vhost_wrap = first_row.winfo_children()[4]
        vhost_lbl = vhost_wrap.winfo_children()[0]
        self.assertTrue(name_lbl.cget("text").endswith("…"))
        self.assertTrue(vhost_lbl.cget("text").endswith("…"))

    def test_interruptores_y_puntos_apagados_son_neutros(self):
        for sw in (self.win.sw_nginx, self.win.sw_php, self.win.sw_db):
            self.assertEqual(sw.cget("fg_color"), app.SWITCH_OFF_NEUTRAL)
        for dot in (self.win.dot_nginx, self.win.dot_php, self.win.dot_db):
            self.assertEqual(dot.cget("text_color"), app.DOT_OFF_NEUTRAL)

    def test_cabecera_servicios_actualiza_estado_y_idioma(self):
        self.assertEqual(self.win.lbl_storage.cget("text"), "Servicios")
        self.assertIn("Detenidos", self.win.lbl_svc_state.cget("text"))

        self._fake_status["nginx"]["running"] = True
        self.win.refresh_status()
        self.assertIn("1/3 activos", self.win.lbl_svc_state.cget("text"))
        self.assertEqual(self.win.badge_stack_status.cget("text"), "PARCIAL")

        self.win.toggle_language()
        self.assertEqual(self.win.lbl_storage.cget("text"), "Services")
        self.assertIn("1/3 active", self.win.lbl_svc_state.cget("text"))
        self.assertEqual(self.win.badge_stack_status.cget("text"), "PARTIAL")

    def test_tooltips_en_barra_lateral_y_filas_bilingues(self):
        rail_btns = (self.win.btn_rail_logo, self.win.btn_rail_dash,
                     self.win.btn_rail_proj, self.win.btn_rail_cfg)
        for btn in rail_btns:
            self.assertTrue(hasattr(btn, "_tooltip"))
            self.assertTrue(btn._tooltip.get_text())

        first_actions = self.win.scroll_table.winfo_children()[0].winfo_children()[0]
        btn_web, btn_dir, btn_db, _sep, btn_del = first_actions.winfo_children()
        es_tips = [b._tooltip.get_text() for b in (btn_web, btn_dir, btn_db, btn_del)]
        self.assertTrue(all(es_tips))

        self.win.toggle_language()
        self.win.update()
        en_tips = [b._tooltip.get_text() for b in (self.win.btn_rail_dash, self.win.btn_rail_cfg)]
        self.assertEqual(en_tips, ["Dashboard", "General settings"])

        # Mostrar y ocultar un tooltip real en una fila de proyecto y verificar su posición (incluso con zoom HiDPI)
        row_btn_db = self.win.scroll_table.winfo_children()[0].winfo_children()[0].winfo_children()[2]
        row_btn_db._tooltip._show()
        self.win.update()
        tip_win = row_btn_db._tooltip._win
        self.assertIsNotNone(tip_win)
        btn_cx = row_btn_db.winfo_rootx() + row_btn_db.winfo_width() // 2
        tip_cx = tip_win.winfo_rootx() + tip_win.winfo_width() // 2
        self.assertLess(abs(tip_cx - btn_cx), 120)
        self.assertLess(tip_win.winfo_rooty(), row_btn_db.winfo_rooty())
        self.assertGreater(tip_win.winfo_rooty() + tip_win.winfo_height(), row_btn_db.winfo_rooty() - 60)
        row_btn_db._tooltip.hide()
        self.assertIsNone(row_btn_db._tooltip._win)

    def test_sin_repeticion_de_ruta_ni_abrir_carpeta_y_conserva_funciones(self):
        self.assertFalse(hasattr(self.win, "lbl_path_display"))
        self.assertFalse(hasattr(self.win, "btn_open_folder"))
        self.assertFalse(hasattr(self.win, "lbl_act_folder"))
        # El panel derecho conserva ruta, explorar y cambiar
        self.assertEqual(self.win.lbl_active_folder.cget("text"), r"D:\LabIA\web")
        self.assertTrue(hasattr(self.win, "btn_side_explore"))
        self.assertTrue(hasattr(self.win, "btn_side_change"))

    def test_lista_proyectos_crece_con_el_alto_de_la_ventana(self):
        base_h = self.win.scroll_table._parent_frame.winfo_height()
        self.win.geometry("1040x820")
        self.win.update()
        grown_h = self.win.scroll_table._parent_frame.winfo_height()
        self.assertGreater(grown_h, base_h + 60)


if __name__ == "__main__":
    unittest.main()
