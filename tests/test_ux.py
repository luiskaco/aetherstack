"""Pruebas de UX del dashboard (app.py).

Cubren la lógica pura (recorte de texto, estado real de servicios, textos ES/EN,
tokens neutros) en cualquier entorno Python, y las pruebas de layout/widgets reales
cuando CustomTkinter está instalado.
"""
import importlib
import importlib.util
import os
import sys
import time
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

REAL_AUTO_REFRESH = app.AetherDribbbleApp.auto_refresh_loop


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


class ExtrasUITests(unittest.TestCase):
    """Buscador, reinicio por servicio, creación, borrado y mensajes de ayuda, con el motor simulado."""
    setUp = DashboardLayoutUITests.setUp
    _cleanup_win = DashboardLayoutUITests._cleanup_win

    def _engine(self, **results):
        """Sustituye las operaciones del motor: nada toca procesos, disco, hosts ni el navegador."""
        mocks = {}
        for name in ("start_service", "stop_service", "restart_service", "start_services", "stop_services",
                     "delete_project", "create_project_wordpress", "create_project_laravel"):
            patcher = mock.patch.object(core, name, return_value=results.get(name, (True, "")))
            mocks[name] = patcher.start()
            self.addCleanup(patcher.stop)
        return mocks

    def _held_thread(self, action):
        """Ejecuta la acción sin lanzar su hilo y devuelve (trabajo pendiente, daemon)."""
        held = []

        def fake(target=None, daemon=None, **_kwargs):
            held.append((target, daemon))
            return mock.Mock()

        with mock.patch.object(app.threading, "Thread", side_effect=fake):
            action()
        return held[0] if held else (None, None)

    def _wait(self, condition, seconds=3.0):
        limit = time.monotonic() + seconds
        while not condition():
            self.assertLess(time.monotonic(), limit, "la condición no se cumplió a tiempo")
            self.win.update()
            time.sleep(0.01)

    def _visible(self):
        self.win.update()
        frames = self.win.scroll_table.pack_slaves()
        return [row["name"] for frame in frames for row in self.win._rows if row["frame"] is frame]

    def _key(self, keysym, release=False):
        """Pulsa una tecla en el buscador; otra ventana puede haberle quitado el foco justo antes."""
        entry = self.win.search_entry._entry
        if entry.focus_get() is not entry:
            entry.focus_force()
            self.win.update()  # sin procesar el cambio de foco, la tecla se pierde
        entry.event_generate("<KeyPress>", keysym=keysym)
        if release:
            entry.event_generate("<KeyRelease>", keysym=keysym)

    def _type(self, text):
        entry = self.win.search_entry
        entry.delete(0, "end")
        entry.insert(0, text)
        self.win.apply_project_filter()

    # ----- Buscador -----
    def test_busca_por_nombre_y_direccion_sin_leer_disco_ni_recrear_filas(self):
        frames = [row["frame"] for row in self.win._rows]
        names = [row["name"] for row in self.win._rows]
        core.list_projects.reset_mock()
        core.write_default_index.reset_mock()
        self._type("ELCANCER")
        self.assertEqual(self._visible(), ["elcancernoesperaIA"])
        self._type("laravel.local")
        self.assertEqual(self._visible(), ["api-laravel"])
        self._type("")
        self.assertEqual(self._visible(), names)  # mismo orden
        self.assertEqual([row["frame"] for row in self.win._rows], frames)
        core.list_projects.assert_not_called()
        core.write_default_index.assert_not_called()

    def test_sin_coincidencias_lo_dice_en_es_y_en(self):
        self._type("zzz")
        self.assertEqual(self._visible(), [])
        self.assertIn("Ningún proyecto", self.win._no_match.cget("text"))
        self.win.toggle_language()
        self.assertEqual(self.win.search_entry.get(), "zzz")  # recargar la lista no borra lo escrito
        self.assertEqual(self._visible(), [])
        self.assertIn("No project", self.win._no_match.cget("text"))
        self._type("api")
        self.assertIsNone(self.win._no_match)

    def test_espera_a_que_se_deje_de_escribir_y_escape_limpia(self):
        self.win.focus_force()
        self.win.update()
        for char in "api":
            self._key(char, release=True)
        self.assertEqual(len(self._visible()), 3)  # todavía no filtró
        self._wait(lambda: self._visible() == ["api-laravel"])
        self.win.refresh_status()
        self.assertEqual(self.win.search_entry.get(), "api")
        self._key("Escape")
        self.assertEqual(self.win.search_entry.get(), "")
        self.assertEqual(len(self._visible()), 3)

    def test_cambiar_la_escala_tras_filtrar_no_rompe_el_orden(self):
        names = [row["name"] for row in self.win._rows]
        self._type("elcancer")
        self._type("")
        errors = []
        self.win.report_callback_exception = lambda *args: errors.append(args)
        app.ctk.set_widget_scaling(1.25)
        try:
            self.assertEqual(self._visible(), names)
        finally:
            app.ctk.set_widget_scaling(1.0)
        self.assertEqual(self._visible(), names)
        self.assertEqual(errors, [])

    # ----- Reiniciar cada servicio -----
    def test_reiniciar_solo_con_el_servicio_en_marcha_y_libre(self):
        buttons = self.win._restart_btns
        state = lambda name: buttons[name].cget("state")
        self.assertEqual([state(n) for n in buttons], ["disabled"] * 3)
        self._fake_status["nginx"]["running"] = True
        self.win.refresh_status()
        self.assertEqual((state("nginx"), state("php")), ("normal", "disabled"))
        self.win._master_busy = True
        self.win.refresh_status()
        self.assertEqual(state("nginx"), "disabled")
        self.win._master_busy = False
        self.win._svc_busy.add("nginx")  # actualizándose
        self.win.refresh_status()
        self.assertEqual(state("nginx"), "disabled")

    def test_reiniciar_bloquea_lo_mismo_que_el_interruptor(self):
        engine = self._engine()
        self._fake_status["mariadb"]["running"] = True
        self.win.refresh_status()
        run, _daemon = self._held_thread(self.win._restart_btns["mariadb"].invoke)
        self.assertEqual(self.win.sw_db.cget("state"), "disabled")
        self.assertEqual(self.win._restart_btns["mariadb"].cget("state"), "disabled")
        self.assertEqual(self._held_thread(self.win.toggle_services), (None, None))
        self.assertEqual(self._held_thread(lambda: self.win.restart_service("mariadb")), (None, None))
        run()
        self._wait(lambda: self.win.sw_db.cget("state") == "normal")
        engine["restart_service"].assert_called_once_with("mariadb")
        self.assertEqual(self.win._restart_btns["mariadb"].cget("state"), "normal")

    def test_ayuda_de_reiniciar_en_es_y_en(self):
        tip = self.win._restart_btns["nginx"]._tooltip
        self.assertEqual(tip.get_text(), "Reiniciar Nginx Web Server")
        self.win.toggle_language()
        self.assertEqual(tip.get_text(), "Restart Nginx Web Server")

    # ----- Crear proyecto -----
    def test_crear_avisa_y_no_admite_otra_creacion(self):
        engine = self._engine()
        run, _daemon = self._held_thread(lambda: self.win._create_project("wordpress", "mi-sitio"))
        self.win.update()
        self.assertTrue(self.win.lbl_creating.winfo_ismapped())
        self.assertEqual(self.win.lbl_creating.cget("text"), "Creando mi-sitio…")
        for button in (self.win.btn_act_lar, self.win.btn_act_wp):
            self.assertEqual(button.cget("state"), "disabled")
        self.assertIsNone(self.win.prompt_project("laravel"))
        self.assertEqual(self._held_thread(lambda: self.win._create_project("laravel", "otro")), (None, None))
        self.win.toggle_language()
        self.assertEqual(self.win.lbl_creating.cget("text"), "Creating mi-sitio…")
        with mock.patch.object(self.win, "show_dark_alert") as alert:
            run()
            self._wait(lambda: alert.called)
        engine["create_project_wordpress"].assert_called_once_with("mi-sitio")
        engine["create_project_laravel"].assert_not_called()
        self.assertFalse(self.win.lbl_creating.winfo_ismapped())
        self.assertEqual(self.win.btn_act_wp.cget("state"), "normal")

    def test_un_error_inesperado_al_crear_avisa_y_libera(self):
        self._engine()["create_project_laravel"].side_effect = OSError("sin red")
        run, _daemon = self._held_thread(lambda: self.win._create_project("laravel", "api"))
        with mock.patch.object(self.win, "show_dark_alert") as alert:
            run()
            self._wait(lambda: alert.called)
        self.assertIn("sin red", alert.call_args.args[1])
        self.assertIsNone(self.win._creating)
        self.assertEqual(self.win.btn_act_lar.cget("state"), "normal")

    # ----- Eliminar proyecto -----
    def test_borrar_exige_el_nombre_y_marca_la_fila_mientras_trabaja(self):
        engine = self._engine()
        with mock.patch.object(self.win, "show_dark_confirm") as confirm:
            self.win.delete_project_modal("api-laravel")
        self.assertEqual(confirm.call_args.kwargs["require_text"], "api-laravel")
        run, daemon = self._held_thread(confirm.call_args.kwargs["on_confirm"])
        self.assertFalse(daemon)

        def row():
            return next(r for r in self.win._rows if r["name"] == "api-laravel")

        for _ in range(2):  # recién marcada y después de recargar la lista
            self.assertEqual(row()["badge"].cget("text").strip(), "Eliminando…")
            self.assertEqual({b.cget("state") for b in row()["buttons"]}, {"disabled"})
            self.win.load_projects_list()
        with mock.patch.object(self.win, "show_dark_confirm") as again:
            self.win.delete_project_modal("api-laravel")
        again.assert_not_called()
        run()
        self._wait(lambda: not self.win._deleting)
        engine["delete_project"].assert_called_once_with("api-laravel", delete_db=True)
        self.assertEqual(row()["badge"].cget("text").strip(), "Laravel")

    def test_un_fallo_al_borrar_se_avisa(self):
        self._engine()["delete_project"].side_effect = PermissionError("carpeta en uso")
        run, _daemon = self._held_thread(lambda: self.win._delete_project("api-laravel"))
        with mock.patch.object(self.win, "show_dark_alert") as alert:
            run()
            self._wait(lambda: alert.called)
        self.assertIn("carpeta en uso", alert.call_args.args[1])
        self.assertEqual(self.win._deleting, set())

    # ----- Refresco automático -----
    def test_el_refresco_sigue_programado_tras_un_error(self):
        loop = REAL_AUTO_REFRESH.__get__(self.win)  # setUp lo sustituye para que no corra solo
        with mock.patch.object(self.win, "refresh_status", side_effect=OSError("fallo")), \
             mock.patch.object(self.win, "after") as after:
            with self.assertRaises(OSError):  # el error no se esconde
                loop()
        after.assert_called_once_with(3000, self.win.auto_refresh_loop)

    # ----- Mensajes de ayuda -----
    def test_la_ayuda_se_ubica_oculta_y_despues_se_muestra(self):
        calls = []

        class Spy(app.tk.Toplevel):
            def withdraw(self):
                calls.append("ocultar")
                super().withdraw()

            def wm_geometry(self, *args):
                calls.append("ubicar")
                return super().wm_geometry(*args)

            def deiconify(self):
                calls.append("mostrar")
                super().deiconify()

        with mock.patch.object(app.tk, "Toplevel", Spy):
            self.win.btn_lang._tooltip._show()
        self.assertEqual(calls, ["ocultar", "ubicar", "mostrar"])
        self.win.btn_lang._tooltip.hide()


if __name__ == "__main__":
    unittest.main()
