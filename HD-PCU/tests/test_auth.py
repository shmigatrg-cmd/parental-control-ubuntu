# -*- coding: utf-8 -*-
"""Тесты шага 5: Bearer-токен, allowlist и аудит HTTP-вызовов."""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from unittest import mock

PLUGIN_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN_DIR))
sys.path.insert(0, str(PLUGIN_DIR / "tests"))

import server as hd_server  # noqa: E402
import config as hd_config  # noqa: E402
from pctl_client import AgentError, PctlClient  # noqa: E402
from test_api import FakeClient  # noqa: E402

TOKEN = "secret-token-123"


class AuthTest(unittest.TestCase):
    def setUp(self):
        base = Path(os.environ.get("HD_PCU_TEST_TMP") or os.environ.get("PCTL_TEST_TMP") or tempfile.gettempdir())
        base.mkdir(parents=True, exist_ok=True)
        self.audit_path = str(base / ("hd-pcu-auth-%s.log" % uuid.uuid4().hex[:8]))
        self.client = FakeClient()
        self.config = {
            "listen_host": "127.0.0.1",
            "listen_port": 0,
            "managed_user": "kid",
            "ssh_host": "",
            "ssh_key": "",
            "api_token": TOKEN,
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

    def call(self, method, path, body=None, token=TOKEN, scheme="Bearer"):
        data = None
        headers = {}
        if token is not None:
            headers["Authorization"] = "%s %s" % (scheme, token)
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read().decode("utf-8")), response.headers
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8")), exc.headers

    # ------------------------------------------------------------ 401/200

    def test_missing_token_401(self):
        status, body, headers = self.call("GET", "/api/ping", token=None)
        self.assertEqual(status, 401)
        self.assertFalse(body["ok"])
        self.assertIsNone(body["data"])
        self.assertEqual(body["code"], "unauthorized")
        self.assertEqual(headers.get("WWW-Authenticate"), "Bearer")
        self.assertEqual(self.client.calls, [])

    def test_wrong_token_401(self):
        status, body, _headers = self.call("GET", "/api/ping", token="wrong-token")
        self.assertEqual(status, 401)
        self.assertEqual(body["code"], "unauthorized")

    def test_wrong_scheme_401(self):
        for scheme, token in (("Basic", TOKEN), ("Token", TOKEN), ("Bearer", "")):
            status, body, _headers = self.call("GET", "/api/ping", token=token, scheme=scheme)
            self.assertEqual(status, 401, (scheme, token))
            self.assertEqual(body["code"], "unauthorized")

    def test_valid_token_200(self):
        status, body, _headers = self.call("GET", "/api/ping")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertTrue(body["data"]["agent"]["reachable"])

    def test_post_requires_token(self):
        status, body, _headers = self.call("POST", "/api/time/add", {"minutes": 5}, token=None)
        self.assertEqual(status, 401)
        self.assertEqual(body["code"], "unauthorized")
        self.assertEqual(self.client.calls, [])

    def test_token_is_not_leaked_in_responses(self):
        _status, body, _headers = self.call("GET", "/api/ping")
        self.assertNotIn(TOKEN, json.dumps(body, ensure_ascii=False))

    def test_no_configured_token_rejects_everything(self):
        config = dict(self.config)
        config["api_token"] = ""
        server = hd_server.create_server(config, port=0, client=FakeClient())
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:%d" % server.server_address[1]
        request = urllib.request.Request(base + "/api/ping", headers={"Authorization": "Bearer " + TOKEN})
        try:
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(request, timeout=5)
            self.assertEqual(ctx.exception.code, 401)
        finally:
            server.shutdown()
            server.server_close()

    # ------------------------------------------------------- запрет команд

    def test_exec_endpoint_forbidden(self):
        status, body, _headers = self.call("POST", "/api/exec", {"command": "cat /etc/shadow"})
        self.assertEqual(status, 403)
        self.assertFalse(body["ok"])
        self.assertEqual(body["code"], "forbidden")
        self.assertIn("запрещено", body["error"])
        self.assertEqual(self.client.calls, [])

    def test_exec_endpoint_requires_token_first(self):
        status, body, _headers = self.call("POST", "/api/exec", {"command": "id"}, token=None)
        self.assertEqual(status, 401)
        self.assertEqual(body["code"], "unauthorized")

    def test_allowlist_blocks_unknown_commands(self):
        client = PctlClient({"ssh_host": "", "ssh_key": "", "timeout": 5})
        for args in (
            ["setup-access", "--user", "pcu", "--key", "x"],
            ["daemon"],
            ["batch", "--commands", "status"],
            ["install-tools"],
            ["selftest"],
        ):
            with self.assertRaises(AgentError) as ctx:
                client.run(args)
            self.assertEqual(ctx.exception.code, "forbidden", args)
            self.assertEqual(ctx.exception.http_status, 403, args)

    def test_allowlist_allows_known_command(self):
        client = PctlClient({"ssh_host": "", "ssh_key": "", "timeout": 5})
        with self.assertRaises(AgentError) as ctx:
            client.run(["ping"])
        # allowlist пропустил, дальше — ожидаемая ошибка «SSH не настроен»
        self.assertEqual(ctx.exception.code, "not_configured")

    # --------------------------------------------------------------- аудит

    def read_audit(self):
        with open(self.audit_path, "r", encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

    def test_audit_records_calls(self):
        self.call("GET", "/api/ping")
        self.call("GET", "/api/status?user=kid")
        self.call("POST", "/api/time/add", {"minutes": 15, "user": "kid"})
        entries = self.read_audit()
        self.assertEqual(len(entries), 3)
        first, second, third = entries
        for entry in entries:
            for field in ("ts", "client", "method", "path", "status", "ok", "duration_ms"):
                self.assertIn(field, entry)
            self.assertEqual(entry["client"], "127.0.0.1")
            self.assertTrue(entry["ok"])
            self.assertEqual(entry["status"], 200)
        self.assertEqual(first["command"], "ping")
        self.assertEqual(second["command"], "status")
        self.assertEqual(second["path"], "/api/status")
        self.assertEqual(third["command"], "add-time")
        self.assertEqual(third["path"], "/api/time/add")
        self.assertGreaterEqual(third["duration_ms"], 0)

    def test_audit_records_unauthorized(self):
        self.call("GET", "/api/status", token=None)
        entries = self.read_audit()
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["status"], 401)
        self.assertFalse(entry["ok"])
        self.assertEqual(entry["code"], "unauthorized")
        self.assertEqual(entry["command"], "status")

    def test_audit_records_forbidden(self):
        self.call("POST", "/api/exec", {"command": "id"})
        entry = self.read_audit()[0]
        self.assertEqual(entry["status"], 403)
        self.assertEqual(entry["code"], "forbidden")
        self.assertEqual(entry["command"], "exec (запрещено)")

    def test_audit_records_agent_error(self):
        self.client.agent_error = AgentError("Нет такой учётной записи: kid", 404, 404)
        self.call("GET", "/api/status?user=kid")
        entry = self.read_audit()[0]
        self.assertEqual(entry["status"], 404)
        self.assertFalse(entry["ok"])
        self.assertEqual(entry["code"], 404)
        self.assertIn("Нет такой учётной записи", entry["error"])

    def test_audit_does_not_contain_token(self):
        self.call("GET", "/api/ping")
        with open(self.audit_path, "r", encoding="utf-8") as handle:
            text = handle.read()
        self.assertNotIn(TOKEN, text)

    def test_audit_survives_unwritable_path(self):
        # Родитель пути — файл: запись в лог не удастся, но запрос должен пройти.
        blocker = self.audit_path + ".blocked"
        with open(blocker, "w", encoding="utf-8") as handle:
            handle.write("x")
        self.config["audit_log"] = os.path.join(blocker, "audit.log")
        try:
            status, body, _headers = self.call("GET", "/api/ping")
            self.assertEqual(status, 200)
            self.assertTrue(body["ok"])
        finally:
            try:
                os.unlink(blocker)
            except OSError:
                pass


class TokenTest(unittest.TestCase):
    def make_dir(self):
        base = Path(os.environ.get("HD_PCU_TEST_TMP") or os.environ.get("PCTL_TEST_TMP") or tempfile.gettempdir())
        base.mkdir(parents=True, exist_ok=True)
        path = base / ("hd-pcu-token-" + uuid.uuid4().hex[:8])
        path.mkdir()
        self.addCleanup(shutil.rmtree, str(path), True)
        return path

    def test_token_from_config(self):
        config = {"api_token": "my-token"}
        self.assertEqual(hd_config.ensure_api_token(config), "my-token")

    def test_token_generated_once_and_reused(self):
        work = self.make_dir()
        with mock.patch.dict(os.environ, {"HD_PCU_DATA": str(work)}, clear=False):
            config = {}
            token = hd_config.ensure_api_token(config)
            self.assertTrue(token)
            self.assertGreaterEqual(len(token), 32)
            self.assertEqual(config["api_token"], token)
            token_file = work / "token"
            self.assertTrue(token_file.exists())
            self.assertEqual(token_file.read_text(encoding="utf-8").strip(), token)
            if os.name == "posix":
                self.assertEqual(token_file.stat().st_mode & 0o777, 0o600)
            # повторный запуск берёт тот же токен из файла
            second = hd_config.ensure_api_token({})
            self.assertEqual(second, token)

    def test_token_file_used_when_config_empty(self):
        work = self.make_dir()
        (work / "token").write_text("file-token\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"HD_PCU_DATA": str(work)}, clear=False):
            config = {}
            self.assertEqual(hd_config.ensure_api_token(config), "file-token")
            self.assertEqual(config["api_token"], "file-token")

    def test_env_token_overrides_file(self):
        work = self.make_dir()
        (work / "config.json").write_text(
            json.dumps({"managed_user": "kid", "api_token": "from-config"}), encoding="utf-8"
        )
        env = {"HD_PCU_DATA": str(work), "PCU_TOKEN": "from-env"}
        with mock.patch.dict(os.environ, env, clear=False):
            config = hd_config.load_config()
            self.assertEqual(config["managed_user"], "kid")
            self.assertEqual(config["api_token"], "from-env")
            self.assertEqual(hd_config.ensure_api_token(config), "from-env")

    def test_config_file_and_env_defaults(self):
        work = self.make_dir()
        (work / "config.json").write_text(
            json.dumps({"managed_user": "kid", "ssh_host": "192.168.1.50"}), encoding="utf-8"
        )
        env = {"HD_PCU_DATA": str(work), "HD_PCU_PORT": "9000", "PCU_SSH_USER": "pcu"}
        with mock.patch.dict(os.environ, env, clear=False):
            os.environ.pop("PCU_TOKEN", None)
            config = hd_config.load_config()
            self.assertEqual(config["managed_user"], "kid")
            self.assertEqual(config["ssh_host"], "192.168.1.50")
            self.assertEqual(config["listen_port"], 9000)
            self.assertEqual(config["ssh_user"], "pcu")
            self.assertEqual(config["ssh_port"], 22)


if __name__ == "__main__":
    unittest.main(verbosity=2)
