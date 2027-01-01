# -*- coding: utf-8 -*-
"""End-to-end тест HD-PCU без настоящего ноутбука.

HTTP → Bearer → PctlClient → paramiko SSH → mock-SSH «ноутбук» → реальный
server/pctl.py в dev-режиме (PCTL_STATE_DIR) → JSON обратно в HTTP.

Нужны paramiko и cryptography; иначе набор пропускается.
"""
import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from unittest import mock

PLUGIN_DIR = Path(__file__).resolve().parents[1]
ROOT = PLUGIN_DIR.parent
PCTL = ROOT / "server" / "pctl.py"
sys.path.insert(0, str(PLUGIN_DIR))
sys.path.insert(0, str(PLUGIN_DIR / "tests"))

import server as hd_server  # noqa: E402
from sshkey import ensure_ssh_key  # noqa: E402

try:
    import paramiko
    import cryptography  # noqa: F401
    HAVE_SSH = True
except Exception:
    HAVE_SSH = False

TOKEN = "e2e-secret-token"


def _workdir():
    base = Path(
        os.environ.get("HD_PCU_TEST_TMP")
        or os.environ.get("PCTL_TEST_TMP")
        or tempfile.gettempdir()
    )
    base.mkdir(parents=True, exist_ok=True)
    path = base / ("hd-pcu-e2e-" + uuid.uuid4().hex[:8])
    path.mkdir()
    return path


class _ServerInterface(paramiko.ServerInterface if HAVE_SSH else object):
    def __init__(self, laptop):
        self.laptop = laptop

    def check_channel_request(self, kind, chanid):
        if kind == "session":
            return paramiko.OPEN_SUCCEEDED
        return paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def get_allowed_auths(self, username):
        return "publickey"

    def check_auth_password(self, username, password):
        return paramiko.AUTH_FAILED

    def check_auth_publickey(self, username, key):
        if username == self.laptop.user and key.get_base64() == self.laptop.expected_key_blob:
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def check_channel_exec_request(self, channel, command):
        text = command.decode("utf-8", "replace") if isinstance(command, bytes) else str(command)
        self.laptop.commands.append(text)
        threading.Thread(target=self.laptop.run_command, args=(channel, text), daemon=True).start()
        return True


class MockLaptop:
    """Мини-SSH-сервер, изображающий ноутбук с pctl."""

    user = "pcu"

    def __init__(self, workdir, expected_key_blob=""):
        self.workdir = Path(workdir)
        self.expected_key_blob = expected_key_blob
        self.commands = []
        self.server_key = paramiko.RSAKey.generate(2048)
        self._stop = threading.Event()
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.sock.listen(5)
        self.env = dict(
            os.environ,
            PCTL_STATE_DIR=str(self.workdir / "laptop-state"),
            PCTL_HOSTS_FILE=str(self.workdir / "laptop-hosts"),
            PCTL_AUDIT_LOG=str(self.workdir / "laptop-audit.log"),
            PCTL_DEFAULT_USER="kid",
        )
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()

    # ------------------------------------------------------------- сервер

    def _accept_loop(self):
        while not self._stop.is_set():
            try:
                client, _addr = self.sock.accept()
            except OSError:
                break
            threading.Thread(target=self._handle, args=(client,), daemon=True).start()

    def _handle(self, client):
        transport = paramiko.Transport(client)
        try:
            transport.add_server_key(self.server_key)
            transport.start_server(server=_ServerInterface(self))
            while not self._stop.is_set() and transport.is_active():
                time.sleep(0.05)
        except Exception:
            pass
        finally:
            try:
                transport.close()
            except Exception:
                pass

    def run_command(self, channel, command):
        code, out, err = 127, "", "mock: неожиданная команда: %s" % command
        try:
            tokens = shlex.split(command)
            if len(tokens) >= 5 and tokens[0] == "sudo" and tokens[1] == "-n":
                proc = subprocess.run(
                    [sys.executable, str(PCTL)] + tokens[3:],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=30,
                    env=self.env,
                )
                code, out, err = proc.returncode, proc.stdout, proc.stderr
        except Exception as exc:
            code, out, err = 1, "", "mock error: %s" % exc
        try:
            if out:
                channel.sendall(out.encode("utf-8"))
            if err:
                channel.sendall_stderr(err.encode("utf-8"))
            channel.send_exit_status(code)
        except Exception:
            pass
        try:
            channel.close()
        except Exception:
            pass

    def stop(self):
        self._stop.set()
        try:
            self.sock.close()
        except OSError:
            pass


@unittest.skipUnless(HAVE_SSH, "нужны paramiko и cryptography")
class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.work = _workdir()
        self.addCleanup(shutil.rmtree, str(self.work), True)
        self.phone = self.work / "phone"
        self.phone.mkdir()
        self.key_path = self.phone / "id_ed25519"
        key_info = ensure_ssh_key(self.key_path)
        self.public_key = key_info["public_key"]
        self.laptop = MockLaptop(self.work, expected_key_blob=self.public_key.split()[1])
        self.addCleanup(self.laptop.stop)
        self.config = {
            "listen_host": "127.0.0.1",
            "listen_port": 0,
            "managed_user": "kid",
            "ssh_host": "127.0.0.1",
            "ssh_port": self.laptop.port,
            "ssh_user": "pcu",
            "ssh_key": str(self.key_path),
            "pctl_path": "/opt/parental/pctl.py",
            "api_token": TOKEN,
            "audit_log": str(self.phone / "audit.log"),
            "timeout": 20,
        }
        env_patch = mock.patch.dict(os.environ, {"HD_PCU_DATA": str(self.phone)})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.server = hd_server.create_server(self.config, port=0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, method, path, body=None, token=TOKEN):
        headers = {}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    # ------------------------------------------------------------ тесты

    def test_ping_and_setup_through_ssh(self):
        status, body = self.call("GET", "/api/setup")
        self.assertEqual(status, 200)
        self.assertEqual(body["data"]["public_key"], self.public_key)

        status, body = self.call("GET", "/api/ping")
        self.assertEqual(status, 200)
        self.assertTrue(body["data"]["agent"]["reachable"], body)
        self.assertEqual(body["data"]["agent"]["version"], "1.6.1")
        self.assertTrue(any(c.endswith("--envelope --audit-log ping") for c in self.laptop.commands), self.laptop.commands)
        self.assertTrue(all(c.startswith("sudo -n /opt/parental/pctl.py --envelope --audit-log ")
                            for c in self.laptop.commands))

    def test_status_and_time_add_real_pctl(self):
        status, body = self.call("GET", "/api/status?user=kid")
        self.assertEqual(status, 200, body)
        self.assertTrue(body["ok"])
        users = body["data"]["users"]
        self.assertEqual(users[0]["user"], "kid")

        status, body = self.call("POST", "/api/time/add", {"minutes": 15, "user": "kid"})
        self.assertEqual(status, 200, body)
        self.assertEqual(body["data"]["minutes"], 15)

        # аудит агента на «ноутбуке» тоже заполнен (флаг --audit-log)
        audit = Path(self.laptop.env["PCTL_AUDIT_LOG"])
        lines = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines() if line.strip()]
        commands = [entry["command"] for entry in lines]
        self.assertIn("status", commands)
        self.assertIn("add-time", commands)
        self.assertTrue(all(entry["ok"] for entry in lines))

    def test_agent_error_is_passed_through(self):
        # домен с пробелом: агент вернёт 400, плагин — 400 с тем же code
        status, body = self.call("POST", "/api/sites/block", {"domain": "not a domain"})
        self.assertEqual(status, 400, body)
        self.assertFalse(body["ok"])
        self.assertEqual(body["code"], 400)
        self.assertIn("домен", body["error"].lower())

    def test_wrong_token_401_before_ssh(self):
        status, body = self.call("GET", "/api/status", token="wrong")
        self.assertEqual(status, 401)
        self.assertEqual(body["code"], "unauthorized")
        self.assertEqual(self.laptop.commands, [])

    def test_unreachable_laptop_502(self):
        self.laptop.stop()
        time.sleep(0.2)
        status, body = self.call("GET", "/api/status?user=kid")
        self.assertEqual(status, 502, body)
        self.assertIn(body["code"], ("ssh_unreachable", "ssh_error"), body)
        status, body = self.call("GET", "/api/ping")
        self.assertEqual(status, 200)
        self.assertFalse(body["data"]["agent"]["reachable"])
        self.assertIn(body["data"]["agent"]["code"], ("ssh_unreachable", "ssh_error"))

    def test_host_key_change_is_rejected(self):
        status, _body = self.call("GET", "/api/status?user=kid")
        self.assertEqual(status, 200)
        # ноутбук «переустановили» — новый ключ сервера
        self.laptop.server_key = paramiko.RSAKey.generate(2048)
        status, body = self.call("GET", "/api/status?user=kid")
        self.assertEqual(status, 502, body)
        self.assertEqual(body["code"], "host_key_changed")
        self.assertIn("изменился", body["error"])

    def test_phone_audit_log(self):
        self.call("GET", "/api/ping")
        self.call("GET", "/api/status?user=kid")
        self.call("GET", "/api/status", token="wrong")
        path = Path(self.config["audit_log"])
        entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        statuses = [entry["status"] for entry in entries]
        self.assertEqual(statuses, [200, 200, 401])
        self.assertTrue(all(entry["client"] == "127.0.0.1" for entry in entries))
        self.assertEqual(entries[0]["command"], "ping")
        self.assertEqual(entries[1]["command"], "status")
        self.assertNotIn(TOKEN, path.read_text(encoding="utf-8"))

    def test_smoke_cli(self):
        """Скрипт приёмочной проверки tools/smoke.py проходит против живого плагина."""
        proc = subprocess.run(
            [
                sys.executable,
                str(PLUGIN_DIR / "tools" / "smoke.py"),
                "--url", self.base,
                "--token", TOKEN,
                "--user", "kid",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=dict(os.environ, PYTHONIOENCODING="utf-8"),
            timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
        self.assertIn("ИТОГ: OK", proc.stdout)

    def test_ui_and_new_endpoints(self):
        with urllib.request.urlopen(self.base + "/", timeout=10) as response:
            self.assertEqual(response.status, 200)
            self.assertIn("HD-PCU", response.read().decode("utf-8"))

        status, body = self.call("POST", "/api/enabled/set", {"enabled": True, "user": "kid"})
        self.assertEqual(status, 200, body)

        status, body = self.call("POST", "/api/apps/limit/set", {
            "process": "e2e-test", "minutes": 5, "user": "kid",
        })
        self.assertEqual(status, 200, body)
        status, body = self.call("GET", "/api/status?user=kid")
        limits = body["data"]["users"][0]["app_limits"]
        self.assertTrue(any(item["pattern"] == "e2e-test" for item in limits), limits)
        status, body = self.call("POST", "/api/apps/limit/remove", {"id": "e2e-test", "user": "kid"})
        self.assertEqual(status, 200, body)

        status, body = self.call("POST", "/api/apps/block", {"process": "e2e-test", "user": "kid"})
        self.assertEqual(status, 200, body)
        status, body = self.call("POST", "/api/apps/unblock", {"id": "e2e-test", "user": "kid"})
        self.assertEqual(status, 200, body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
