"""Zero-dependency HTTP/JSON server and static asset host for GridPulse."""

from __future__ import annotations

import json
import mimetypes
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .simulator import GridPulseEngine

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


class GridPulseApp:
    """Owns the simulation engine and background tick worker."""

    def __init__(self, data_dir: Path | str | None = None) -> None:
        from .storage import GridStorage

        self.engine = GridPulseEngine(storage=GridStorage(data_dir=data_dir))
        # Seed 2 initial normal ticks if DB is empty so UI opens with live telemetry
        snap = self.engine.storage.get_pipeline_snapshot()
        if snap["cloud_scada"]["total_events"] == 0 and snap["edge_wal"]["pending_intact"] == 0:
            self.engine.step()
            self.engine.step()
        self._stop_event = threading.Event()
        self._worker = threading.Thread(target=self._auto_loop, daemon=True)
        self._worker.start()

    def _auto_loop(self) -> None:
        while not self._stop_event.is_set():
            time.sleep(1.4)
            if self.engine.auto_running:
                self.engine.step()

    def stop(self) -> None:
        self._stop_event.set()


def make_handler(app: GridPulseApp):
    """Create a request handler bound to a GridPulseApp instance."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return  # Keep console clean during demo

        def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(data, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            try:
                return json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                return {}

        def _serve_static(self, rel_path: str) -> None:
            clean = "index.html" if rel_path in ("", "/") else rel_path.lstrip("/")
            target = (STATIC_DIR / clean).resolve()
            if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "Not found")
                return
            ctype, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path == "/api/state":
                self._send_json(app.engine.get_state())
                return
            if path == "/api/health":
                self._send_json({"ok": True, "tick": app.engine.tick})
                return
            self._serve_static(path)

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            body = self._read_json_body()
            eng = app.engine

            if path == "/api/sim/step":
                self._send_json(eng.step())
            elif path == "/api/sim/toggle_auto":
                eng.auto_running = not eng.auto_running
                self._send_json(eng.get_state())
            elif path == "/api/sim/reset":
                self._send_json(eng.reset(clear_db=True))
            elif path == "/api/chaos/blackout":
                self._send_json(eng.trigger_blackout())
            elif path == "/api/chaos/naive_relay":
                self._send_json(eng.toggle_naive_relay_mode())
            elif path == "/api/chaos/monsoon":
                self._send_json(eng.trigger_monsoon_surge())
            elif path == "/api/chaos/stall":
                self._send_json(eng.trigger_pump_stall())
            elif path == "/api/chaos/kill_subset":
                self._send_json(eng.kill_subset_nodes())
            elif path == "/api/chaos/cataclysm":
                eq = bool(body.get("earthquake", False))
                self._send_json(eng.trigger_cataclysm(earthquake=eq))
            elif path == "/api/recover/raid":
                self._send_json(eng.recover_perimeter_raid())
            elif path == "/api/recover/bus_mule":
                self._send_json(eng.recover_bus_mule())
            elif path == "/api/recover/nfc_drone":
                self._send_json(eng.recover_nfc_drone())
            elif path == "/api/recover/boundary_physics":
                self._send_json(eng.recover_boundary_physics())
            elif path == "/api/recover/restore_all":
                self._send_json(eng.restore_power_and_backhaul())
            else:
                self._send_json({"error": f"Unknown route: {path}"}, status=HTTPStatus.NOT_FOUND)

    return Handler


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    app = GridPulseApp()
    server = ThreadingHTTPServer((host, port), make_handler(app))
    print(f"GridPulse Ward Ops Console running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down GridPulse server...")
    finally:
        app.stop()
        server.server_close()
