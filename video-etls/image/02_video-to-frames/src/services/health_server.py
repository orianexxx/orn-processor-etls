"""Minimal health server for readiness/liveness checks."""

from __future__ import annotations

import http.server
import logging
import socketserver
import threading
from typing import Optional

logger = logging.getLogger(__name__)


class HealthHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path == "/health" or self.path == "/ready":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"OK")
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):  # noqa: A003
        # Silence default HTTP server logging
        return


class HealthServer:
    def __init__(self, port: int = 8081) -> None:
        self.port = port
        self._server: Optional[socketserver.TCPServer] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        try:
            self._server = socketserver.TCPServer(("0.0.0.0", self.port), HealthHandler)
            self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()
            logger.info("Health server started", extra={"port": self.port})
        except Exception as e:
            logger.warning("Failed to start health server: %s", e)

    def stop(self) -> None:
        try:
            if self._server:
                self._server.shutdown()
                self._server.server_close()
                logger.info("Health server stopped")
        except Exception:
            pass
