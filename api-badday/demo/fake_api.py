"""Small offline fake JSON API for trying api-badday without internet access."""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

ITEMS = [
    {"id": 1, "name": "Notebook", "price": 12.50, "in_stock": True},
    {"id": 2, "name": "Mechanical Pencil", "price": 4.25, "in_stock": True},
    {"id": 3, "name": "Desk Lamp", "price": 34.00, "in_stock": False},
]


class FakeAPIHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:
        return

    def _send_json(self, status_code: int, payload: object) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def do_GET(self) -> None:
        path = urlsplit(self.path).path.rstrip("/") or "/"
        if path == "/health":
            self._send_json(200, {"status": "ok"})
            return
        if path == "/items":
            self._send_json(200, {"items": ITEMS, "count": len(ITEMS)})
            return
        if path.startswith("/items/"):
            raw_id = path.split("/", 2)[2]
            if raw_id.isdigit():
                item_id = int(raw_id)
                for item in ITEMS:
                    if item["id"] == item_id:
                        self._send_json(200, {"item": item})
                        return
            self._send_json(404, {"error": "not_found"})
            return
        self._send_json(404, {"error": "not_found", "path": path})

    def do_POST(self) -> None:
        path = urlsplit(self.path).path.rstrip("/") or "/"
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw_body = self.rfile.read(length) if length > 0 else b""
        if path == "/items":
            try:
                data = json.loads(raw_body.decode("utf-8")) if raw_body else {}
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(400, {"error": "invalid_json"})
                return
            created = {
                "id": len(ITEMS) + 1,
                "name": str(data.get("name", "Unnamed item")),
                "price": data.get("price", 0.0),
                "in_stock": True,
            }
            self._send_json(201, {"item": created})
            return
        self._send_json(404, {"error": "not_found"})


def create_fake_api_server(host: str = "127.0.0.1", port: int = 9000) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), FakeAPIHandler)
    server.allow_reuse_address = True
    server.daemon_threads = True
    return server


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline fake JSON API for api-badday demos.")
    parser.add_argument("--port", type=int, default=9000)
    args = parser.parse_args()
    server = create_fake_api_server("127.0.0.1", args.port)
    print(f"fake-api listening on http://127.0.0.1:{server.server_port} (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
