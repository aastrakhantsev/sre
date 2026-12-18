#!/usr/bin/env python3
import os
import signal
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

version = os.getenv("VERSION", "")
ready = True
new_greeting = False  # feature flag, по умолчанию выключен

OLD = "hello, old world!\n"
NEW = "hello, new world!\n"


class Base(BaseHTTPRequestHandler):
    def _send(self, code, body):
        body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class PublicHandler(Base):
    def do_GET(self):
        if self.path == "/":
            host = socket.gethostname()
            self._send(200, f"hello version={version} pod={host}\n")
        elif self.path == "/live":
            self._send(200, "ok")
        elif self.path == "/ready":
            self._send(200 if ready else 503, "ready" if ready else "not ready")
        elif self.path == "/message":
            self._send(200, NEW if new_greeting else OLD)
        else:
            self._send(404, "not found")


class AdminHandler(Base):
    def do_GET(self):
        global new_greeting
        if self.path == "/admin/feature" or self.path.startswith("/admin/feature?"):
            qs = parse_qs(urlparse(self.path).query)
            if "enabled" not in qs:
                self._send(200, f"new_greeting={new_greeting}\n")
                return
            val = qs["enabled"][0]
            if val == "true":
                new_greeting = True
            elif val == "false":
                new_greeting = False
            else:
                self._send(400, "bad value, use enabled=true|false\n")
                return
            self._send(200, f"new_greeting={new_greeting}\n")
        else:
            self._send(404, "not found")


def make_server(port, handler):
    return ThreadingHTTPServer(("0.0.0.0", port), handler)


def main():
    admin = make_server(8081, AdminHandler)
    threading.Thread(target=admin.serve_forever, daemon=True).start()

    public = make_server(8080, PublicHandler)

    def handle_signal(signum, frame):
        threading.Thread(target=admin.shutdown).start()
        threading.Thread(target=public.shutdown).start()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    public.serve_forever()


if __name__ == "__main__":
    main()