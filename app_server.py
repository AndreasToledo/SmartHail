"""Local API and web app server for SmartHail."""

from __future__ import annotations

import ipaddress
import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from IoT_int.adapter_factory import create_cover_adapter, create_sensor_adapter
from IoT_int.adapters import AdapterConfigurationError
from smarthail.config import PROJECT_ROOT, load_settings
from smarthail.dashboard_service import DashboardService
from smarthail.event_store import EventStore
from smarthail.weather_api import WeatherProviderError


WEB_ROOT = PROJECT_ROOT / "app"
DEFAULT_PORT = 8000
MAX_REQUEST_BYTES = 16_384


def build_service() -> DashboardService:
    settings = load_settings()
    sensor = create_sensor_adapter(settings.sensor_adapter, settings)
    cover = create_cover_adapter(settings.cover_adapter, settings)
    return DashboardService(
        settings=settings,
        sensor=sensor,
        cover=cover,
        event_store=EventStore(PROJECT_ROOT / "data" / "events.jsonl"),
    )


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def create_server(
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
    service: DashboardService | None = None,
) -> ThreadingHTTPServer:
    is_local = _is_loopback(host)
    api_token = os.environ.get("SMARTHAIL_API_TOKEN")
    if not is_local and not api_token:
        raise RuntimeError(
            "Ao expor a API na rede, configure SMARTHAIL_API_TOKEN. "
            "Use esta opção apenas em rede confiável para desenvolvimento."
        )
    dashboard = service or build_service()

    class RequestHandler(BaseHTTPRequestHandler):
        server_version = "SmartHailDev/1.0"

        def do_GET(self) -> None:
            parsed = urlsplit(self.path)
            if parsed.path.startswith("/api/"):
                self._get_api(parsed.path, parse_qs(parsed.query))
            else:
                self._serve_static(parsed.path)

        def do_POST(self) -> None:
            if not is_local and not self._authorized():
                self._send_json(401, {"error": "Autenticação de desenvolvimento necessária."})
                return
            parsed = urlsplit(self.path)
            try:
                body = self._read_json()
                if parsed.path == "/api/v1/device/commands":
                    response = dashboard.send_cover_command(
                        action=body.get("action"),
                        confirmed=body.get("confirmed") is True,
                    )
                    self._send_json(200, response)
                elif parsed.path == "/api/v1/simulation/scenario":
                    response = dashboard.set_simulation_scenario(body.get("scenario"))
                    self._send_json(200, response)
                elif parsed.path == "/api/v1/weather/refresh":
                    self._send_json(200, dashboard.refresh_weather())
                else:
                    self._send_json(404, {"error": "Endpoint não encontrado."})
            except (ValueError, TypeError) as error:
                self._send_json(400, {"error": str(error)})
            except AdapterConfigurationError as error:
                self._send_json(409, {"error": str(error)})
            except WeatherProviderError as error:
                self._send_json(502, {"error": str(error)})

        def _get_api(self, path: str, query: dict[str, list[str]]) -> None:
            if path == "/api/v1/health":
                self._send_json(200, {"status": "ok"})
            elif path == "/api/v1/status":
                self._send_json(200, dashboard.status())
            elif path == "/api/v1/events":
                try:
                    limit = int(query.get("limit", ["20"])[0])
                    self._send_json(200, {"events": dashboard.event_store.recent(limit)})
                except ValueError as error:
                    self._send_json(400, {"error": str(error)})
            else:
                self._send_json(404, {"error": "Endpoint não encontrado."})

        def _read_json(self) -> dict[str, object]:
            content_length = self.headers.get("Content-Length")
            if content_length is None:
                raise ValueError("Content-Length é obrigatório.")
            try:
                length = int(content_length)
            except ValueError as error:
                raise ValueError("Content-Length inválido.") from error
            if length < 0 or length > MAX_REQUEST_BYTES:
                raise ValueError("Corpo da requisição excede o limite permitido.")
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Content-Type deve ser application/json.")
            try:
                body = json.loads(self.rfile.read(length))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise ValueError("JSON inválido.") from error
            if not isinstance(body, dict):
                raise ValueError("O corpo JSON deve ser um objeto.")
            return body

        def _authorized(self) -> bool:
            supplied = self.headers.get("Authorization", "")
            return supplied == "Bearer " + str(api_token)

        def _serve_static(self, url_path: str) -> None:
            relative_path = unquote(url_path).lstrip("/") or "index.html"
            target = (WEB_ROOT / relative_path).resolve()
            if target != WEB_ROOT and WEB_ROOT not in target.parents:
                self._send_json(404, {"error": "Arquivo não encontrado."})
                return
            if not target.is_file():
                self._send_json(404, {"error": "Arquivo não encontrado."})
                return
            try:
                content = target.read_bytes()
            except OSError:
                self._send_json(500, {"error": "Não foi possível ler o recurso."})
                return
            content_type = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-cache")
            if target.name == "sw.js":
                self.send_header("Service-Worker-Allowed", "/")
            self.end_headers()
            self.wfile.write(content)

        def _send_json(self, status_code: int, payload: object) -> None:
            encoded = json.dumps(
                payload,
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format_string: str, *args: object) -> None:
            print(f"[SmartHail] {self.address_string()} - {format_string % args}")

    server = ThreadingHTTPServer((host, port), RequestHandler)
    server.daemon_threads = True
    return server


def main() -> None:
    host = os.environ.get("SMARTHAIL_HOST", "127.0.0.1")
    port = int(os.environ.get("SMARTHAIL_PORT", str(DEFAULT_PORT)))
    server = create_server(host, port)
    print(f"SmartHail disponível em http://{host}:{server.server_port}")
    if not _is_loopback(host):
        print("Aviso: modo de rede local para desenvolvimento; não exponha na internet.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando SmartHail.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
