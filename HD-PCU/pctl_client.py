# -*- coding: utf-8 -*-
"""SSH-клиент к parental-agent на ноутбуке.

Подключение по ключу Ed25519 (paramiko), вызов `sudo -n /opt/parental/pctl.py ...`,
разбор JSON-ответа агента. paramiko импортируется лениво: /api/ping работает и без него.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import shlex
import socket
from pathlib import Path

from config import data_dir

log = logging.getLogger("hd_pcu.pctl")

HOSTKEY_FILE = "known_hosts.json"

# Коды ошибок агента (docs/API.md) -> HTTP-статус, который отдаёт плагин.
AGENT_HTTP_STATUS = {400: 400, 403: 403, 404: 404, 409: 409, 423: 423}

# Allowlist: плагин (и любой вызов PctlClient.run) может выполнить только эти команды.
ALLOWED_COMMANDS = frozenset({
    "ping",
    "status",
    "add-time",
    "sub-time",
    "set-limit",
    "set-schedule",
    "running-apps",
    "block-app",
    "unblock-app",
    "kill-app",
    "set-app-limit",
    "remove-app-limit",
    "reset-app-limit",
    "block-site",
    "unblock-site",
    "set-enabled",
    "lock",
    "logout",
    "screenshot",
    "power",
})


def agent_http_status(code) -> int:
    try:
        return AGENT_HTTP_STATUS.get(int(code), 502)
    except (TypeError, ValueError):
        return 502


class AgentError(Exception):
    """Ошибка обращения к агенту; code и http_status уходят в HTTP-ответ."""

    def __init__(self, message, code="agent_error", http_status=502):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


def fingerprint(key) -> str:
    """Отпечаток ключа сервера в формате OpenSSH: SHA256:..."""
    digest = hashlib.sha256(key.asbytes()).digest()
    return "SHA256:" + base64.b64encode(digest).decode("ascii").rstrip("=")


class PctlClient:
    def __init__(self, config):
        self.config = config

    # ------------------------------------------------------------ настройки

    def configured(self) -> bool:
        return bool(self.config.get("ssh_host")) and bool(self.config.get("ssh_key"))

    @staticmethod
    def _known_path() -> Path:
        return data_dir() / HOSTKEY_FILE

    def _load_known(self) -> dict:
        try:
            with open(self._known_path(), "r", encoding="utf-8") as handle:
                stored = json.load(handle)
            return stored if isinstance(stored, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_known(self, stored: dict) -> None:
        path = self._known_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(stored, handle, ensure_ascii=False, indent=1)
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, path)
        except OSError as exc:
            log.warning("не удалось сохранить ключ сервера: %s", exc)

    # ------------------------------------------------------------ подключение

    def _connect(self, timeout):
        if not self.configured():
            raise AgentError("SSH не настроен: задайте ssh_host и ssh_key", "not_configured", 503)

        try:
            import paramiko
        except ImportError:
            raise AgentError("нет библиотеки paramiko", "dependency_missing", 503)

        key_path = Path(str(self.config.get("ssh_key") or ""))
        if not key_path.is_file():
            raise AgentError("не найден SSH-ключ: %s" % key_path, "key_missing", 503)

        host = str(self.config.get("ssh_host"))
        port = int(self.config.get("ssh_port") or 22)
        client = paramiko.SSHClient()
        # Проверку ключа сервера делаем сами (TOFU с сохранением отпечатка).
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            key = paramiko.Ed25519Key.from_private_key_file(str(key_path))
            client.connect(
                hostname=host,
                port=port,
                username=str(self.config.get("ssh_user") or "pcu"),
                pkey=key,
                timeout=timeout,
                banner_timeout=timeout,
                auth_timeout=timeout,
                look_for_keys=False,
                allow_agent=False,
            )
        except paramiko.AuthenticationException:
            client.close()
            raise AgentError("SSH-сервер не принял ключ", "ssh_auth_failed", 502)
        except paramiko.SSHException as exc:
            client.close()
            raise AgentError("SSH: %s" % exc, "ssh_error", 502)
        except (OSError, socket.timeout) as exc:
            client.close()
            raise AgentError("ноутбук недоступен: %s" % exc, "ssh_unreachable", 502)

        self._verify_host_key(client, host, port)
        return client

    def _verify_host_key(self, client, host, port):
        transport = client.get_transport()
        server_key = transport.get_remote_server_key() if transport else None
        if server_key is None:
            client.close()
            raise AgentError("не удалось получить ключ сервера", "ssh_error", 502)

        seen = fingerprint(server_key)
        known = self._load_known()
        entry = known.get("%s:%s" % (host, port))
        if entry and entry.get("fingerprint") != seen:
            client.close()
            raise AgentError(
                "ключ сервера изменился: ожидался %s, получен %s" % (entry.get("fingerprint"), seen),
                "host_key_changed",
                502,
            )
        if not entry:
            known["%s:%s" % (host, port)] = {"fingerprint": seen, "type": server_key.get_name()}
            self._save_known(known)
            log.warning("принят ключ сервера %s (%s): %s", host, server_key.get_name(), seen)

    # ------------------------------------------------------------ вызовы

    def run(self, args, timeout=None) -> dict:
        """Выполняет `sudo -n pctl --envelope --audit-log <args>` и возвращает поле data."""
        if not args:
            raise AgentError("пустой список аргументов", "bad_request", 400)
        if str(args[0]) not in ALLOWED_COMMANDS:
            raise AgentError(
                "команда не входит в allowlist: %s" % args[0], "forbidden", 403
            )
        timeout = float(timeout or self.config.get("timeout") or 30)
        client = self._connect(timeout)
        try:
            pctl = str(self.config.get("pctl_path") or "/opt/parental/pctl.py")
            command = (
                "sudo -n " + shlex.quote(pctl) + " --envelope --audit-log "
                + " ".join(shlex.quote(str(a)) for a in args)
            )
            _stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
            try:
                out = stdout.read().decode("utf-8", "replace").strip()
                err = stderr.read().decode("utf-8", "replace").strip()
                exit_code = stdout.channel.recv_exit_status()
            except socket.timeout:
                raise AgentError("агент не ответил вовремя", "timeout", 504)
        except AgentError:
            raise
        except Exception as exc:
            raise AgentError("ошибка SSH: %s" % exc, "ssh_error", 502)
        finally:
            client.close()

        payload = None
        if out.startswith("{"):
            try:
                payload = json.loads(out)
            except ValueError:
                payload = None

        if payload is None:
            text = err or out or "пустой ответ"
            if "command not found" in text or exit_code == 127:
                raise AgentError("агент pctl не установлен на ноутбуке", "agent_missing", 502)
            if "a password is required" in text or "a terminal is required" in text:
                raise AgentError(
                    "sudo требует пароль: настройте NOPASSWD для pctl", "sudo_required", 502
                )
            if "invalid choice" in text or "unrecognized arguments" in text:
                raise AgentError("агент на ноутбуке устарел: обновите pctl.py", "agent_outdated", 502)
            raise AgentError("неожиданный ответ агента: %s" % text[:300], "bad_response", 502)

        if not payload.get("ok"):
            code = payload.get("code", 502)
            raise AgentError(str(payload.get("error") or "ошибка агента"), code, agent_http_status(code))
        if "data" in payload or "error" in payload:
            data = payload.get("data")
            if data is None:
                return {}
            return data if isinstance(data, dict) else {"value": data}
        # Плоский ответ старого агента (на случай отката) — считаем его data.
        return {key: value for key, value in payload.items() if key != "ok"}

    def ping(self) -> dict:
        return self.run(["ping"])

    # ------------------------------------------------------------ команды

    def status(self, user) -> dict:
        return self.run(["status", "--user", user])

    def add_time(self, user, minutes) -> dict:
        return self.run(["add-time", "--minutes", str(int(minutes)), "--user", user])

    def sub_time(self, user, minutes) -> dict:
        return self.run(["sub-time", "--minutes", str(int(minutes)), "--user", user])

    def set_limit(self, user, minutes) -> dict:
        return self.run(["set-limit", "--minutes", str(int(minutes)), "--user", user])

    def set_schedule(self, user, start, end, days, enabled=True) -> dict:
        return self.run([
            "set-schedule",
            "--start", start,
            "--end", end,
            "--days", ",".join(days),
            "--enabled", "1" if enabled else "0",
            "--user", user,
        ])

    def running_apps(self, user) -> dict:
        return self.run(["running-apps", "--user", user])

    def block_app(self, user, process, label=None) -> dict:
        args = ["block-app", "--pattern", process, "--user", user]
        if label:
            args += ["--label", label]
        return self.run(args)

    def unblock_app(self, user, app_id) -> dict:
        return self.run(["unblock-app", "--id", app_id, "--user", user])

    def set_enabled(self, user, enabled) -> dict:
        return self.run(["set-enabled", "--enabled", "1" if enabled else "0", "--user", user])

    def set_app_limit(self, user, pattern, minutes, label=None) -> dict:
        args = ["set-app-limit", "--pattern", pattern, "--minutes", str(int(minutes)), "--user", user]
        if label:
            args += ["--label", label]
        return self.run(args)

    def remove_app_limit(self, user, limit_id) -> dict:
        return self.run(["remove-app-limit", "--id", limit_id, "--user", user])

    def reset_app_limit(self, user, limit_id) -> dict:
        return self.run(["reset-app-limit", "--id", limit_id, "--user", user])

    def kill_app(self, user, pid) -> dict:
        return self.run(["kill-app", "--pid", str(int(pid)), "--user", user])

    def block_site(self, domain) -> dict:
        return self.run(["block-site", "--domain", domain])

    def unblock_site(self, domain) -> dict:
        return self.run(["unblock-site", "--domain", domain])

    def lock(self, user) -> dict:
        return self.run(["lock", "--user", user])

    def logout(self, user) -> dict:
        return self.run(["logout", "--user", user])

    def screenshot(self, user) -> dict:
        timeout = float(self.config.get("screenshot_timeout") or 120)
        return self.run(["screenshot", "--user", user], timeout=timeout)

    def power(self, action) -> dict:
        return self.run(["power", "--action", action])
