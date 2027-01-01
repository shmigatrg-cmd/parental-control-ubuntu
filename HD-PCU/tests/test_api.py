# -*- coding: utf-8 -*-
"""Тесты HTTP-API HD-PCU с mock SSH-клиентом (paramiko и ноутбук не нужны)."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN_DIR))

import server as hd_server  # noqa: E402
from pctl_client import AgentError, PctlClient  # noqa: E402


class FakeClient:
    """Подменяет PctlClient: запоминает вызовы и отдаёт заранее заданные данные."""

    def __init__(self):
        self.calls = []
        self.configured_flag = True
        self.agent_error = None
        self.ping_data = {"service": "pctl", "version": "1.6.1", "hostname": "laptop"}
        self.apps = [
            {"pid": 1234, "name": "firefox", "pattern": "firefox", "cmd": "/usr/lib/firefox/firefox"},
            {"pid": 2345, "name": "minecraft", "pattern": "minecraft", "cmd": "java -jar minecraft.jar"},
        ]

    def configured(self):
        return self.configured_flag

    def _log(self, name, *args, **kwargs):
        self.calls.append((name, args, kwargs))
        if self.agent_error is not None:
            raise self.agent_error

    def ping(self):
        self._log("ping")
        return dict(self.ping_data)

    def status(self, user):
        self._log("status", user)
        return {"users": [{"user": user}], "managed_user": user}

    def add_time(self, user, minutes):
        self._log("add_time", user, minutes)
        return {"message": "Добавлено", "minutes": minutes, "user": {"user": user}}

    def sub_time(self, user, minutes):
        self._log("sub_time", user, minutes)
        return {"message": "Отнято", "minutes": minutes, "user": {"user": user}}

    def set_limit(self, user, minutes):
        self._log("set_limit", user, minutes)
        return {"message": "Лимит", "minutes": minutes, "user": {"user": user}}

    def set_schedule(self, user, start, end, days, enabled=True):
        self._log("set_schedule", user, start, end, days, enabled)
        return {"message": "Расписание", "user": {"user": user}}

    def running_apps(self, user):
        self._log("running_apps", user)
        return {"user": user, "apps": list(self.apps)}

    def block_app(self, user, process, label=None):
        self._log("block_app", user, process, label)
        return {"message": "Заблокировано: %s" % process, "user": {"user": user}}

    def kill_app(self, user, pid):
        self._log("kill_app", user, pid)
        return {"message": "Приложение закрыто", "name": "firefox", "pids": [pid]}

    def unblock_app(self, user, app_id):
        self._log("unblock_app", user, app_id)
        return {"message": "Разблокировано", "removed": 1, "user": {"user": user}}

    def set_enabled(self, user, enabled):
        self._log("set_enabled", user, enabled)
        return {"message": "Готово", "user": {"user": user, "enabled": enabled}}

    def set_app_limit(self, user, pattern, minutes, label=None):
        self._log("set_app_limit", user, pattern, minutes, label)
        return {"message": "Лимит на приложение", "user": {"user": user}}

    def remove_app_limit(self, user, limit_id):
        self._log("remove_app_limit", user, limit_id)
        return {"message": "Лимит снят", "user": {"user": user}}

    def reset_app_limit(self, user, limit_id):
        self._log("reset_app_limit", user, limit_id)
        return {"message": "Счётчик сброшен", "user": {"user": user}}

    def unblock_site(self, domain):
        self._log("unblock_site", domain)
        return {"message": "Сайт разблокирован", "sites": []}

    def block_site(self, domain):
        self._log("block_site", domain)
        return {"message": "Сайт заблокирован: %s" % domain, "sites": [domain]}

    def lock(self, user):
        self._log("lock", user)
        return {"message": "Экран заблокирован", "user": {"user": user}}

    def screenshot(self, user):
        self._log("screenshot", user)
        return {"image": "iVBORw0KGgo=", "mime": "image/png"}

    def logout(self, user):
        self._log("logout", user)
        return {"message": "Сеанс завершён", "user": {"user": user}}

    def power(self, action):
        self._log("power", action)
        return {"message": "Команда отправлена"}


class HttpApiTest(unittest.TestCase):
    def setUp(self):
        base = Path(os.environ.get("HD_PCU_TEST_TMP") or os.environ.get("PCTL_TEST_TMP") or tempfile.gettempdir())
        base.mkdir(parents=True, exist_ok=True)
        self.audit_path = str(base / ("hd-pcu-api-%s.log" % uuid.uuid4().hex[:8]))
        self.client = FakeClient()
        self.config = {
            "listen_host": "127.0.0.1",
            "listen_port": 0,
            "managed_user": "kid",
            "ssh_host": "",
            "ssh_key": "",
            "api_token": "test-token",
            "audit_log": self.audit_path,
        }
        self.server = hd_server.create_server(self.config, port=0, client=self.client)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        try:
            os.unlink(self.audit_path)
        except OSError:
            pass

    def call(self, method, path, body=None, raw=None):
        data = None
        headers = {"Authorization": "Bearer test-token"}
        if raw is not None:
            data = raw
            headers["Content-Type"] = "application/json"
        elif body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def last_call(self):
        return self.client.calls[-1]

    # ---------------------------------------------------------------- ping

    def test_ui_served_without_token(self):
        with urllib.request.urlopen(self.base + "/", timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertIn("text/html", response.headers.get("Content-Type", ""))
            html = response.read().decode("utf-8")
        self.assertIn("HD-PCU", html)
        self.assertIn('id="tokenInput"', html)
        self.assertIn("/api/time/add", html)
        self.assertIn("/api/apps/limit/set", html)

    def test_ui_does_not_expose_data_without_token(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(urllib.request.Request(self.base + "/api/status"), timeout=5)
        self.assertEqual(ctx.exception.code, 401)

    def test_ping_reachable(self):
        status, body = self.call("GET", "/api/ping")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertTrue(body["data"]["agent"]["reachable"])
        self.assertEqual(body["data"]["agent"]["version"], "1.6.1")

    def test_ping_not_configured(self):
        self.client.configured_flag = False
        status, body = self.call("GET", "/api/ping")
        self.assertEqual(status, 200)
        self.assertFalse(body["data"]["agent"]["configured"])
        self.assertFalse(body["data"]["agent"]["reachable"])

    # -------------------------------------------------------------- status

    def test_status_default_user(self):
        status, body = self.call("GET", "/api/status")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(self.last_call(), ("status", ("kid",), {}))
        self.assertEqual(body["data"]["managed_user"], "kid")

    def test_status_explicit_user(self):
        status, body = self.call("GET", "/api/status?user=kid")
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("status", ("kid",), {}))

    def test_status_bad_user(self):
        status, body = self.call("GET", "/api/status?user=../root")
        self.assertEqual(status, 400)
        self.assertEqual(body["code"], "bad_request")
        self.assertEqual(self.client.calls, [])

    # ----------------------------------------------------------------- time

    def test_time_add(self):
        status, body = self.call("POST", "/api/time/add", {"minutes": 15, "user": "kid"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("add_time", ("kid", 15), {}))
        self.assertEqual(body["data"]["minutes"], 15)

    def test_time_add_default_user(self):
        status, _body = self.call("POST", "/api/time/add", {"minutes": 5})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("add_time", ("kid", 5), {}))

    def test_time_add_bad_minutes(self):
        for bad in (0, -5, 601, "15", 1.5, True, None):
            status, body = self.call("POST", "/api/time/add", {"minutes": bad})
            self.assertEqual(status, 400, bad)
            self.assertEqual(body["code"], "bad_request")
        self.assertEqual(self.client.calls, [])

    def test_time_sub(self):
        status, _body = self.call("POST", "/api/time/sub", {"minutes": 30, "user": "kid"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("sub_time", ("kid", 30), {}))

    def test_limit_set(self):
        status, _body = self.call("POST", "/api/limit/set", {"minutes": 0, "user": "kid"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("set_limit", ("kid", 0), {}))
        status, body = self.call("POST", "/api/limit/set", {"minutes": 1441})
        self.assertEqual(status, 400)
        self.assertEqual(body["code"], "bad_request")

    # ------------------------------------------------------------ schedule

    def test_schedule_set(self):
        status, _body = self.call("POST", "/api/schedule/set", {
            "start": "08:00", "end": "21:00", "days": ["mon", "tue"], "user": "kid",
        })
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("set_schedule", ("kid", "08:00", "21:00", ["mon", "tue"], True), {}))

    def test_schedule_days_as_string_and_enabled_false(self):
        status, _body = self.call("POST", "/api/schedule/set", {
            "start": "8:00", "end": "21:30", "days": "mon,tue,mon", "enabled": False,
        })
        self.assertEqual(status, 200)
        name, args, _kwargs = self.last_call()
        self.assertEqual(name, "set_schedule")
        self.assertEqual(args, ("kid", "08:00", "21:30", ["mon", "tue"], False))

    def test_schedule_bad_values(self):
        cases = [
            {"start": "25:00", "end": "21:00", "days": ["mon"]},
            {"start": "08:00", "end": "21:61", "days": ["mon"]},
            {"start": "08:00", "end": "21:00", "days": ["funday"]},
            {"start": "08:00", "end": "21:00", "days": []},
            {"start": "08:00", "end": "21:00", "days": ["mon"], "enabled": "yes"},
        ]
        for case in cases:
            status, body = self.call("POST", "/api/schedule/set", case)
            self.assertEqual(status, 400, case)
            self.assertEqual(body["code"], "bad_request")
        self.assertEqual(self.client.calls, [])

    # ---------------------------------------------------------------- apps

    def test_apps_list(self):
        status, body = self.call("GET", "/api/apps/list?user=kid")
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("running_apps", ("kid",), {}))
        self.assertEqual(len(body["data"]["apps"]), 2)

    def test_apps_block(self):
        status, _body = self.call("POST", "/api/apps/block", {"process": "minecraft", "user": "kid"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("block_app", ("kid", "minecraft", None), {}))

    def test_apps_block_bad_process(self):
        for bad in ("", "   ", 5, None):
            status, body = self.call("POST", "/api/apps/block", {"process": bad})
            self.assertEqual(status, 400, bad)
            self.assertEqual(body["code"], "bad_request")

    def test_apps_kill_by_process(self):
        status, body = self.call("POST", "/api/apps/kill", {"process": "firefox"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("kill_app", ("kid", 1234), {}))
        killed = body["data"]["killed"]
        self.assertEqual(len(killed), 1)
        self.assertEqual(killed[0]["pid"], 1234)
        self.assertEqual(killed[0]["name"], "firefox")

    def test_apps_kill_substring(self):
        status, _body = self.call("POST", "/api/apps/kill", {"process": "mine"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("kill_app", ("kid", 2345), {}))

    def test_apps_kill_not_found(self):
        status, body = self.call("POST", "/api/apps/kill", {"process": "notepad"})
        self.assertEqual(status, 404)
        self.assertEqual(body["code"], 404)
        self.assertIn("не найдено", body["error"])
        self.assertEqual(self.client.calls, [("running_apps", ("kid",), {})])

    # -------------------------------------------------------------- sites

    def test_sites_block(self):
        status, _body = self.call("POST", "/api/sites/block", {"domain": "example.com"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("block_site", ("example.com",), {}))

    def test_sites_block_missing_domain(self):
        status, body = self.call("POST", "/api/sites/block", {})
        self.assertEqual(status, 400)
        self.assertEqual(body["code"], "bad_request")
        self.assertEqual(self.client.calls, [])

    # -------------------------------------------------------------- screen

    def test_screen_lock(self):
        status, _body = self.call("POST", "/api/screen/lock", {})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("lock", ("kid",), {}))

    def test_screen_lock_user(self):
        status, _body = self.call("POST", "/api/screen/lock", {"user": "kid"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("lock", ("kid",), {}))

    def test_screen_shot(self):
        status, body = self.call("GET", "/api/screen/shot?user=kid")
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("screenshot", ("kid",), {}))
        self.assertEqual(body["data"]["mime"], "image/png")
        self.assertEqual(body["data"]["image"], "iVBORw0KGgo=")

    # --------------------------------------------------------------- power

    def test_power_shutdown(self):
        status, _body = self.call("POST", "/api/power", {"action": "shutdown"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("power", ("shutdown",), {}))

    def test_power_reboot(self):
        status, _body = self.call("POST", "/api/power", {"action": "reboot"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("power", ("reboot",), {}))

    def test_power_logout(self):
        status, _body = self.call("POST", "/api/power", {"action": "logout", "user": "kid"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("logout", ("kid",), {}))

    def test_power_bad_action(self):
        status, body = self.call("POST", "/api/power", {"action": "explode"})
        self.assertEqual(status, 400)
        self.assertEqual(body["code"], "bad_request")

    # ------------------------------------------------------------- ошибки

    def test_enabled_set(self):
        status, _body = self.call("POST", "/api/enabled/set", {"enabled": False, "user": "kid"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("set_enabled", ("kid", False), {}))

    def test_enabled_set_bad(self):
        status, body = self.call("POST", "/api/enabled/set", {"enabled": "yes"})
        self.assertEqual(status, 400)
        self.assertEqual(body["code"], "bad_request")
        self.assertEqual(self.client.calls, [])

    def test_apps_unblock(self):
        status, _body = self.call("POST", "/api/apps/unblock", {"id": "minecraft", "user": "kid"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("unblock_app", ("kid", "minecraft"), {}))

    def test_apps_limit_set(self):
        status, _body = self.call("POST", "/api/apps/limit/set", {
            "process": "minecraft", "minutes": 45, "user": "kid",
        })
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("set_app_limit", ("kid", "minecraft", 45, None), {}))

    def test_apps_limit_set_with_label_and_validation(self):
        status, _body = self.call("POST", "/api/apps/limit/set", {
            "process": "java", "label": "Minecraft", "minutes": 30, "user": "kid",
        })
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("set_app_limit", ("kid", "java", 30, "Minecraft"), {}))
        status, body = self.call("POST", "/api/apps/limit/set", {"process": "java", "minutes": 0})
        self.assertEqual(status, 400)
        self.assertEqual(body["code"], "bad_request")
        status, body = self.call("POST", "/api/apps/limit/set", {"minutes": 30})
        self.assertEqual(status, 400)

    def test_apps_limit_remove_and_reset(self):
        status, _body = self.call("POST", "/api/apps/limit/remove", {"id": "minecraft", "user": "kid"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("remove_app_limit", ("kid", "minecraft"), {}))
        status, _body = self.call("POST", "/api/apps/limit/reset", {"id": "minecraft", "user": "kid"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("reset_app_limit", ("kid", "minecraft"), {}))

    def test_sites_unblock(self):
        status, _body = self.call("POST", "/api/sites/unblock", {"domain": "example.com"})
        self.assertEqual(status, 200)
        self.assertEqual(self.last_call(), ("unblock_site", ("example.com",), {}))

    def test_agent_error_404(self):
        self.client.agent_error = AgentError("Нет такой учётной записи: kid", 404, 404)
        status, body = self.call("GET", "/api/status?user=kid")
        self.assertEqual(status, 404)
        self.assertFalse(body["ok"])
        self.assertIsNone(body["data"])
        self.assertEqual(body["code"], 404)
        self.assertIn("Нет такой учётной записи", body["error"])

    def test_agent_error_500_maps_to_502(self):
        self.client.agent_error = AgentError("Внутренняя ошибка", 500, 502)
        status, body = self.call("POST", "/api/limit/set", {"minutes": 30})
        self.assertEqual(status, 502)
        self.assertEqual(body["code"], 500)

    def test_invalid_json(self):
        status, body = self.call("POST", "/api/time/add", raw=b"{not json")
        self.assertEqual(status, 400)
        self.assertEqual(body["code"], "bad_request")

    def test_json_array_body(self):
        status, body = self.call("POST", "/api/time/add", raw=b"[1,2]")
        self.assertEqual(status, 400)
        self.assertEqual(body["code"], "bad_request")

    def test_unknown_path_and_method(self):
        status, body = self.call("GET", "/api/nope")
        self.assertEqual(status, 404)
        self.assertEqual(body["code"], "not_found")
        status, body = self.call("GET", "/api/time/add")
        self.assertEqual(status, 405)
        self.assertEqual(body["code"], "method_not_allowed")
        status, body = self.call("POST", "/api/status", {})
        self.assertEqual(status, 405)
        self.assertEqual(body["code"], "method_not_allowed")


class _Stream:
    def __init__(self, text, code=0):
        self._data = text.encode("utf-8")
        self.channel = self
        self._code = code

    def read(self):
        return self._data

    def recv_exit_status(self):
        return self._code


class _Session:
    def __init__(self, out="", err="", code=0):
        self.commands = []
        self.closed = False
        self._out = _Stream(out, code)
        self._err = _Stream(err)

    def exec_command(self, command, timeout=None):
        self.commands.append(command)
        return None, self._out, self._err

    def close(self):
        self.closed = True


class PctlClientContractTest(unittest.TestCase):
    def make_client(self, session):
        client = PctlClient({
            "ssh_host": "192.168.1.50",
            "ssh_key": "/tmp/id_ed25519",
            "pctl_path": "/opt/parental/pctl.py",
            "timeout": 30,
        })
        client._connect = lambda timeout: session
        return client

    def test_command_uses_envelope_and_audit(self):
        session = _Session(out=json.dumps({
            "ok": True, "data": {"service": "pctl", "version": "1.6.1"}, "error": None, "code": None,
        }))
        client = self.make_client(session)
        data = client.ping()
        self.assertEqual(data["version"], "1.6.1")
        self.assertEqual(
            session.commands[0],
            "sudo -n /opt/parental/pctl.py --envelope --audit-log ping",
        )
        self.assertTrue(session.closed)

    def test_agent_error_is_mapped(self):
        session = _Session(
            out=json.dumps({"ok": False, "data": None, "error": "Нет такой учётной записи: kid", "code": 404}),
            code=1,
        )
        client = self.make_client(session)
        with self.assertRaises(AgentError) as ctx:
            client.status("kid")
        self.assertEqual(ctx.exception.code, 404)
        self.assertEqual(ctx.exception.http_status, 404)
        self.assertIn("Нет такой учётной записи", ctx.exception.message)

    def test_old_agent_reports_outdated(self):
        session = _Session(err="pctl: error: unrecognized arguments: --envelope --audit-log", code=2)
        client = self.make_client(session)
        with self.assertRaises(AgentError) as ctx:
            client.ping()
        self.assertEqual(ctx.exception.code, "agent_outdated")

    def test_garbage_response(self):
        session = _Session(out="hello", err="", code=0)
        client = self.make_client(session)
        with self.assertRaises(AgentError) as ctx:
            client.ping()
        self.assertEqual(ctx.exception.code, "bad_response")


if __name__ == "__main__":
    unittest.main(verbosity=2)
