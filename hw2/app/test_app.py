#!/usr/bin/env python3
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

import main


def get(url):
    try:
        with urllib.request.urlopen(url) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


class FlagTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.public = ThreadingHTTPServer(("127.0.0.1", 0), main.PublicHandler)
        cls.admin = ThreadingHTTPServer(("127.0.0.1", 0), main.AdminHandler)
        threading.Thread(target=cls.public.serve_forever, daemon=True).start()
        threading.Thread(target=cls.admin.serve_forever, daemon=True).start()
        cls.pub = f"http://127.0.0.1:{cls.public.server_port}"
        cls.adm = f"http://127.0.0.1:{cls.admin.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.public.shutdown()
        cls.admin.shutdown()

    def setUp(self):
        main.new_greeting = False  # исходное состояние: флаг выключен

    def test_initial_off(self):
        status, body = get(f"{self.pub}/message")
        self.assertEqual(status, 200)
        self.assertEqual(body, main.OLD)

    def test_enable_switches_response(self):
        status, _ = get(f"{self.adm}/admin/feature?enabled=true")
        self.assertEqual(status, 200)
        status, body = get(f"{self.pub}/message")
        self.assertEqual(status, 200)
        self.assertEqual(body, main.NEW)

    def test_disable_restores_old(self):
        get(f"{self.adm}/admin/feature?enabled=true")
        get(f"{self.adm}/admin/feature?enabled=false")
        status, body = get(f"{self.pub}/message")
        self.assertEqual(status, 200)
        self.assertEqual(body, main.OLD)

    def test_status_endpoint(self):
        status, body = get(f"{self.adm}/admin/feature")
        self.assertEqual(status, 200)
        self.assertIn("new_greeting=False", body)

    def test_invalid_input(self):
        status, body = get(f"{self.adm}/admin/feature?enabled=maybe")
        self.assertEqual(status, 400)
        self.assertIn("bad value", body)


if __name__ == "__main__":
    unittest.main()