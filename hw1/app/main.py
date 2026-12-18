#!/usr/bin/env python3
import os
import signal
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

version = os.getenv("VERSION", "")
ready = True


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body):
        body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            host = socket.gethostname()
            self._send(200, f"hello version={version} pod={host}\n")
        elif self.path == "/live":
            self._send(200, "ok")
        elif self.path == "/ready":
            self._send(200 if ready else 503, "ready" if ready else "not ready")
        else:
            self._send(404, "not found")

    def do_POST(self):
        global ready
        if self.path == "/unready":
            ready = False
            self._send(200, "unready")
        elif self.path == "/ready-on":
            ready = True
            self._send(200, "ready")
        else:
            self._send(404, "not found")

    def log_message(self, *args):
        pass


server = ThreadingHTTPServer(("0.0.0.0", 8080), Handler)
server.daemon_threads = False


def handle_signal(signum, frame):
    threading.Thread(target=server.shutdown).start()


signal.signal(signal.SIGTERM, handle_signal)
signal.signal(signal.SIGINT, handle_signal)
server.serve_forever()