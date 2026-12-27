"""Inicio y parada de servicios individuales (nginx, php, mariadb)."""
import sys
import threading
import unittest
from unittest import mock

import core


class IndividualServicesTest(unittest.TestCase):
    def setUp(self):
        patches = [
            mock.patch.object(core, "_prepare_runtime", return_value={"php_version": "8.4"}),
            mock.patch.object(core, "get_status", return_value={}),
            mock.patch.object(core.time, "sleep"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_start_service_inicia_solo_el_pedido(self):
        with mock.patch.object(core, "_start_nginx") as ng, \
             mock.patch.object(core, "_start_php") as php, \
             mock.patch.object(core, "_start_mariadb") as db:
            core.start_service("nginx")
        ng.assert_called_once()
        php.assert_not_called()
        db.assert_not_called()

    def test_stop_service_php_solo_mata_php_cgi(self):
        with mock.patch.object(core, "_kill") as kill, mock.patch.object(core, "_stop_nginx") as ng:
            core.stop_service("php")
        kill.assert_called_once_with("php-cgi.exe")
        ng.assert_not_called()

    def test_stop_service_mariadb(self):
        with mock.patch.object(core, "_kill") as kill:
            core.stop_service("mariadb")
        kill.assert_called_once_with("mariadbd.exe", "mysqld.exe")

    def test_restart_service_solo_toca_el_pedido(self):
        with mock.patch.object(core, "_kill") as kill, mock.patch.object(core, "_stop_nginx") as stop_ng, \
             mock.patch.object(core, "_start_nginx") as ng, mock.patch.object(core, "_start_php") as php, \
             mock.patch.object(core, "_start_mariadb") as db:
            core.restart_service("php")
        kill.assert_called_once_with("php-cgi.exe")
        php.assert_called_once()
        for other in (stop_ng, ng, db):
            other.assert_not_called()

    def test_nombre_desconocido_se_rechaza(self):
        for fn in (core.start_service, core.stop_service, core.restart_service):
            with self.assertRaises(ValueError):
                fn("redis")


@unittest.skipUnless(sys.platform == "win32", "usa la API de procesos de Windows")
class RunningProcessesTest(unittest.TestCase):
    def test_varios_hilos_a_la_vez_no_se_pisan(self):
        errors = []
        start = threading.Barrier(8)

        def worker():
            start.wait()
            try:
                for _ in range(150):
                    self.assertTrue(core._running_process_names())
            except Exception as exc:
                errors.append(exc)

        interval = sys.getswitchinterval()
        sys.setswitchinterval(1e-6)  # cambia de hilo muy seguido para que el choque aparezca
        try:
            threads = [threading.Thread(target=worker) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        finally:
            sys.setswitchinterval(interval)
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
