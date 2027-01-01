# -*- coding: utf-8 -*-
"""HTTP-сервер HD-PCU: принимает JSON-запросы и управляет parental-agent по SSH.

Эндпоинты — в ROUTES. Аутентификация по Bearer-токену и allowlist — шаг 5.
"""
from __future__ import annotations

import json
import hmac
import logging
import os
import re
import sys
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from config import PLUGIN_VERSION, data_dir, ensure_api_token, load_config
from pctl_client import AgentError, PctlClient
from sshkey import ensure_ssh_key

log = logging.getLogger("hd_pcu.server")

MAX_BODY = 64 * 1024
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
UI_FILE = Path(__file__).resolve().parent / "ui.html"
UI_PATHS = ("/", "/index.html", "/ui")


def ok_response(data) -> dict:
    return {"ok": True, "data": data, "error": None, "code": None}


def error_response(message, code) -> dict:
    return {"ok": False, "data": None, "error": message, "code": code}


# ------------------------------------------------------------------ проверки

def _default_user(config, value):
    """Пользователь из запроса или managed_user из конфига."""
    user = value.strip() if isinstance(value, str) else ""
    if not user:
        user = str(config.get("managed_user") or "").strip()
    if not USER_RE.match(user):
        raise AgentError("некорректное имя пользователя: %s" % user, "bad_request", 400)
    return user


def _minutes(payload, low, high):
    value = payload.get("minutes")
    if isinstance(value, bool) or not isinstance(value, int):
        raise AgentError("поле minutes должно быть целым числом", "bad_request", 400)
    if not (low <= value <= high):
        raise AgentError("minutes: допустимо от %d до %d" % (low, high), "bad_request", 400)
    return value


def _text(payload, key, max_len=200):
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise AgentError("нужно поле %s (непустая строка)" % key, "bad_request", 400)
    value = value.strip()
    if len(value) > max_len:
        raise AgentError("%s: слишком длинное значение (максимум %d)" % (key, max_len), "bad_request", 400)
    return value


def _hhmm(value, key):
    if not isinstance(value, str):
        raise AgentError("%s: ожидается время ЧЧ:ММ" % key, "bad_request", 400)
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", value.strip())
    if not match:
        raise AgentError("%s: ожидается время ЧЧ:ММ" % key, "bad_request", 400)
    hours, minutes = int(match.group(1)), int(match.group(2))
    if not (0 <= hours <= 23 and 0 <= minutes <= 59):
        raise AgentError("%s: некорректное время" % key, "bad_request", 400)
    return "%02d:%02d" % (hours, minutes)


def _days(value):
    if isinstance(value, str):
        value = [part.strip() for part in value.split(",") if part.strip()]
    if not isinstance(value, list) or not value:
        raise AgentError("days: нужен список дней (mon..sun)", "bad_request", 400)
    result = []
    for item in value:
        if not isinstance(item, str) or item.strip().lower() not in DAYS:
            raise AgentError("days: допустимы только %s" % ", ".join(DAYS), "bad_request", 400)
        name = item.strip().lower()
        if name not in result:
            result.append(name)
    return result


# ------------------------------------------------------------- обработчики

def _h_ping(h):
    client = h._client
    agent = {"configured": bool(client.configured())}
    if not agent["configured"]:
        agent.update({"reachable": False, "error": "SSH не настроен"})
    else:
        try:
            data = client.ping()
            agent.update({"reachable": True, "version": str((data or {}).get("version", ""))})
        except AgentError as exc:
            agent.update({"reachable": False, "error": exc.message, "code": exc.code})
    return {"service": "hd-pcu", "version": PLUGIN_VERSION, "agent": agent}


def _h_status(h):
    user = _default_user(h._config, h._query().get("user"))
    return h._client.status(user)


def _h_time_add(h):
    body = h._body()
    user = _default_user(h._config, body.get("user"))
    minutes = _minutes(body, 1, 600)
    return h._client.add_time(user, minutes)


def _h_time_sub(h):
    body = h._body()
    user = _default_user(h._config, body.get("user"))
    minutes = _minutes(body, 1, 600)
    return h._client.sub_time(user, minutes)


def _h_limit_set(h):
    body = h._body()
    user = _default_user(h._config, body.get("user"))
    minutes = _minutes(body, 0, 1440)
    return h._client.set_limit(user, minutes)


def _h_schedule_set(h):
    body = h._body()
    user = _default_user(h._config, body.get("user"))
    start = _hhmm(body.get("start"), "start")
    end = _hhmm(body.get("end"), "end")
    days = _days(body.get("days"))
    enabled = body.get("enabled", True)
    if not isinstance(enabled, bool):
        raise AgentError("поле enabled должно быть true или false", "bad_request", 400)
    return h._client.set_schedule(user, start, end, days, enabled)


def _h_apps_list(h):
    user = _default_user(h._config, h._query().get("user"))
    return h._client.running_apps(user)


def _h_apps_block(h):
    body = h._body()
    user = _default_user(h._config, body.get("user"))
    process = _text(body, "process")
    label = body.get("label")
    label = label.strip() if isinstance(label, str) and label.strip() else None
    return h._client.block_app(user, process, label)


def _h_apps_kill(h):
    body = h._body()
    user = _default_user(h._config, body.get("user"))
    process = _text(body, "process")
    apps = (h._client.running_apps(user) or {}).get("apps") or []
    wanted = process.lower()

    def names(app):
        return (str(app.get("name") or "").lower(), str(app.get("pattern") or "").lower())

    matches = [app for app in apps if wanted in names(app)]
    if not matches:
        matches = [
            app for app in apps
            if wanted in str(app.get("name") or "").lower() or wanted in str(app.get("cmd") or "").lower()
        ]
    if not matches:
        raise AgentError("не найдено запущенное приложение: %s" % process, 404, 404)

    killed = []
    for app in matches[:10]:
        pid = app.get("pid")
        if not isinstance(pid, int):
            continue
        result = h._client.kill_app(user, pid)
        killed.append({"pid": pid, "name": app.get("name"), "result": result})
    return {"user": user, "process": process, "killed": killed}


def _h_sites_block(h):
    body = h._body()
    domain = _text(body, "domain")
    return h._client.block_site(domain)


def _h_sites_unblock(h):
    body = h._body()
    domain = _text(body, "domain")
    return h._client.unblock_site(domain)


def _h_apps_unblock(h):
    body = h._body()
    user = _default_user(h._config, body.get("user"))
    return h._client.unblock_app(user, _text(body, "id"))


def _h_enabled_set(h):
    body = h._body()
    user = _default_user(h._config, body.get("user"))
    enabled = body.get("enabled")
    if not isinstance(enabled, bool):
        raise AgentError("поле enabled должно быть true или false", "bad_request", 400)
    return h._client.set_enabled(user, enabled)


def _h_apps_limit_set(h):
    body = h._body()
    user = _default_user(h._config, body.get("user"))
    process = _text(body, "process")
    minutes = _minutes(body, 1, 1440)
    label = body.get("label")
    label = label.strip() if isinstance(label, str) and label.strip() else None
    return h._client.set_app_limit(user, process, minutes, label)


def _h_apps_limit_remove(h):
    body = h._body()
    user = _default_user(h._config, body.get("user"))
    return h._client.remove_app_limit(user, _text(body, "id"))


def _h_apps_limit_reset(h):
    body = h._body()
    user = _default_user(h._config, body.get("user"))
    return h._client.reset_app_limit(user, _text(body, "id"))


def _h_screen_lock(h):
    body = h._body()
    user = _default_user(h._config, body.get("user"))
    return h._client.lock(user)


def _h_screen_shot(h):
    user = _default_user(h._config, h._query().get("user"))
    return h._client.screenshot(user)


def _h_power(h):
    body = h._body()
    action = body.get("action")
    if action not in ("shutdown", "reboot", "logout"):
        raise AgentError("action: shutdown, reboot или logout", "bad_request", 400)
    if action == "logout":
        user = _default_user(h._config, body.get("user"))
        return h._client.logout(user)
    return h._client.power(action)


def _h_exec_denied(h):
    """Произвольные команды через HTTP запрещены — только allowlist и фиксированные эндпоинты."""
    raise AgentError("выполнение произвольных команд запрещено", "forbidden", 403)


def _h_setup(h):
    """Публичный SSH-ключ плагина и параметры подключения (для первичной настройки)."""
    config = h._config
    key_path = str(config.get("ssh_key") or "")
    public_key = ""
    key_fingerprint = ""
    if key_path:
        try:
            info = ensure_ssh_key(key_path)
        except Exception as exc:
            raise AgentError("не удалось подготовить SSH-ключ: %s" % exc, "key_error", 500)
        public_key = info["public_key"]
        key_fingerprint = info["fingerprint"]
    return {
        "public_key": public_key,
        "fingerprint": key_fingerprint,
        "ssh_key": key_path,
        "ssh_host": str(config.get("ssh_host") or ""),
        "ssh_user": str(config.get("ssh_user") or "pcu"),
        "managed_user": str(config.get("managed_user") or "kid"),
        "pctl_path": str(config.get("pctl_path") or "/opt/parental/pctl.py"),
    }


ROUTES = {
    ("GET", "/api/ping"): _h_ping,
    ("GET", "/api/status"): _h_status,
    ("GET", "/api/apps/list"): _h_apps_list,
    ("GET", "/api/screen/shot"): _h_screen_shot,
    ("POST", "/api/time/add"): _h_time_add,
    ("POST", "/api/time/sub"): _h_time_sub,
    ("POST", "/api/limit/set"): _h_limit_set,
    ("POST", "/api/schedule/set"): _h_schedule_set,
    ("POST", "/api/apps/block"): _h_apps_block,
    ("POST", "/api/apps/kill"): _h_apps_kill,
    ("POST", "/api/apps/unblock"): _h_apps_unblock,
    ("POST", "/api/apps/limit/set"): _h_apps_limit_set,
    ("POST", "/api/apps/limit/remove"): _h_apps_limit_remove,
    ("POST", "/api/apps/limit/reset"): _h_apps_limit_reset,
    ("POST", "/api/sites/block"): _h_sites_block,
    ("POST", "/api/sites/unblock"): _h_sites_unblock,
    ("POST", "/api/enabled/set"): _h_enabled_set,
    ("POST", "/api/screen/lock"): _h_screen_lock,
    ("POST", "/api/power"): _h_power,
    ("POST", "/api/exec"): _h_exec_denied,
    ("GET", "/api/setup"): _h_setup,
}

# Имя команды pctl для аудита (что именно было запрошено на ноутбуке).
ROUTE_COMMANDS = {
    ("GET", "/api/ping"): "ping",
    ("GET", "/api/status"): "status",
    ("GET", "/api/apps/list"): "running-apps",
    ("GET", "/api/screen/shot"): "screenshot",
    ("POST", "/api/time/add"): "add-time",
    ("POST", "/api/time/sub"): "sub-time",
    ("POST", "/api/limit/set"): "set-limit",
    ("POST", "/api/schedule/set"): "set-schedule",
    ("POST", "/api/apps/block"): "block-app",
    ("POST", "/api/apps/kill"): "kill-app",
    ("POST", "/api/apps/unblock"): "unblock-app",
    ("POST", "/api/apps/limit/set"): "set-app-limit",
    ("POST", "/api/apps/limit/remove"): "remove-app-limit",
    ("POST", "/api/apps/limit/reset"): "reset-app-limit",
    ("POST", "/api/sites/block"): "block-site",
    ("POST", "/api/sites/unblock"): "unblock-site",
    ("POST", "/api/enabled/set"): "set-enabled",
    ("POST", "/api/screen/lock"): "lock",
    ("POST", "/api/power"): "power",
    ("POST", "/api/exec"): "exec (запрещено)",
    ("GET", "/api/setup"): "setup",
}


class _BaseHandler(BaseHTTPRequestHandler):
    _client = None
    _config = None

    def log_message(self, fmt, *args):
        log.info("%s - %s", self.address_string(), fmt % args)

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if status == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_html(self, status: int, text: str) -> None:
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _serve_ui(self) -> None:
        try:
            text = UI_FILE.read_text(encoding="utf-8")
        except OSError:
            self._send_html(
                404,
                "<!doctype html><html lang='ru'><meta charset='utf-8'>"
                "<body style='font-family:sans-serif'><h1>HD-PCU</h1>"
                "<p>Файл интерфейса ui.html не найден рядом с server.py.</p></body></html>",
            )
            return
        self._send_html(200, text)

    def _path(self) -> str:
        path = urlparse(self.path).path
        if len(path) > 1 and path.endswith("/"):
            path = path.rstrip("/")
        return path

    def _query(self) -> dict:
        parsed = parse_qs(urlparse(self.path).query)
        return {key: values[0] for key, values in parsed.items() if values}

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise AgentError("некорректный Content-Length", "bad_request", 400)
        if length < 0 or length > MAX_BODY:
            raise AgentError("слишком большое тело запроса", "bad_request", 400)
        raw = self.rfile.read(length) if length else b""
        if not raw.strip():
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise AgentError("тело запроса — не JSON", "bad_request", 400)
        if not isinstance(data, dict):
            raise AgentError("ожидается JSON-объект", "bad_request", 400)
        return data

    def _discard_body(self) -> None:
        """Дочитывает тело запроса, чтобы не получить RST при закрытии соединения."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if 0 < length <= MAX_BODY:
            try:
                self.rfile.read(length)
            except OSError:
                pass

    def _authorized(self) -> bool:
        expected = str(self._config.get("api_token") or "").strip()
        if not expected:
            return False
        header = self.headers.get("Authorization") or ""
        parts = header.split(None, 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return False
        provided = parts[1].strip()
        return bool(provided) and hmac.compare_digest(provided, expected)

    def _audit_path(self) -> Path:
        configured = str(self._config.get("audit_log") or "").strip()
        return Path(configured) if configured else (data_dir() / "audit.log")

    def _audit(self, method, path, status, payload, started, command) -> None:
        try:
            entry = {
                "ts": datetime.now().isoformat(timespec="seconds"),
                "client": self.client_address[0] if self.client_address else "",
                "method": method,
                "path": path,
                "command": command,
                "status": status,
                "ok": bool(payload.get("ok")),
                "code": payload.get("code"),
                "error": payload.get("error") or "",
                "duration_ms": int((time.monotonic() - started) * 1000),
            }
            target = self._audit_path()
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                if target.exists() and target.stat().st_size > 2 * 1024 * 1024:
                    os.replace(str(target), str(target) + ".1")
            except OSError:
                pass
            line = json.dumps(entry, ensure_ascii=False) + "\n"
            fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                os.write(fd, line.encode("utf-8"))
            finally:
                os.close(fd)
            try:
                os.chmod(target, 0o600)
            except OSError:
                pass
        except Exception:
            log.warning("не удалось записать аудит-лог %s", self._audit_path())

    def _handle(self, method: str, path: str):
        route = ROUTES.get((method, path))
        if route is None:
            self._discard_body()
            if any(route_path == path for (_method, route_path) in ROUTES):
                return 405, error_response("method not allowed", "method_not_allowed")
            return 404, error_response("not found", "not_found")
        try:
            data = route(self)
        except AgentError as exc:
            return exc.http_status, error_response(exc.message, exc.code)
        except Exception:
            log.exception("ошибка обработчика %s %s", method, path)
            return 500, error_response("внутренняя ошибка", "internal_error")
        return 200, ok_response(data)

    def _dispatch(self, method: str) -> None:
        started = time.monotonic()
        path = self._path()
        # Веб-интерфейс отдаётся без токена (это статическая страница; данные
        # запрашиваются ею уже с Authorization: Bearer токен).
        if method == "GET" and path in UI_PATHS:
            self._serve_ui()
            return
        if method == "GET" and path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        command = ROUTE_COMMANDS.get((method, path))
        if not self._authorized():
            self._discard_body()
            status, payload = 401, error_response("требуется Bearer-токен", "unauthorized")
        else:
            status, payload = self._handle(method, path)
        # Сначала аудит, потом ответ: к моменту получения ответа вызов уже в логе.
        self._audit(method, path, status, payload, started, command)
        self._send(status, payload)

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")


def make_handler(config, client):
    class Handler(_BaseHandler):
        _client = client
        _config = config

    return Handler


def create_server(config, host=None, port=None, client=None) -> ThreadingHTTPServer:
    """Создаёт сервер. port=0 — выбрать свободный порт (используется в тестах)."""
    client = client if client is not None else PctlClient(config)
    handler = make_handler(config, client)
    listen_host = host if host is not None else str(config.get("listen_host") or "0.0.0.0")
    listen_port = int(config.get("listen_port") or 8787) if port is None else int(port)
    server = ThreadingHTTPServer((listen_host, listen_port), handler)
    server.daemon_threads = True
    return server


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config = load_config()
    token = ensure_api_token(config)
    if not token:
        log.error("API-токен не настроен и не создан — все HTTP-запросы будут отклоняться (401)")
    if not str(config.get("ssh_key") or "").strip():
        config["ssh_key"] = str(data_dir() / "id_ed25519")
    try:
        key_info = ensure_ssh_key(config["ssh_key"])
        log.info("SSH-ключ HD-PCU: %s (%s)", key_info["path"], key_info["fingerprint"])
        if key_info["created"]:
            log.warning("Создан SSH-ключ. Публичный ключ: %s", key_info["public_key"])
    except Exception as exc:
        log.error("не удалось подготовить SSH-ключ: %s", exc)
    server = create_server(config)
    host, port = server.server_address[:2]
    log.info("HD-PCU %s слушает http://%s:%s", PLUGIN_VERSION, host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
