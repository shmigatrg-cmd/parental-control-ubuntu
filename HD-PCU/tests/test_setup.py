# -*- coding: utf-8 -*-
"""Тесты SSH-ключа Ed25519 и эндпоинта /api/setup (нужна cryptography)."""
import base64
import hashlib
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

PLUGIN_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN_DIR))
sys.path.insert(0, str(PLUGIN_DIR / "tests"))

import server as hd_server  # noqa: E402
from sshkey import ensure_ssh_key  # noqa: E402
from test_api import FakeClient  # noqa: E402

TOKEN = "test-token"

try:
    import cryptography  # noqa: F401
    HAVE_CRYPTO = True
except Exception:
    HAVE_CRYPTO = False


def _workdir():
    base = Path(
        os.environ.get("HD_PCU_TEST_TMP")
        or os.environ.get("PCTL_TEST_TMP")
        or tempfile.gettempdir()
    )
    base.mkdir(parents=True, exist_ok=True)
    path = base / ("hd-pcu-key-" + uuid.uuid4().hex[:8])
    path.mkdir()
    return path


@unittest.skipUnless(HAVE_CRYPTO, "нужна библиотека cryptography")
class SshKeyTest(unittest.TestCase):
    def setUp(self):
        self.work = _workdir()
        self.addCleanup(shutil.rmtree, str(self.work), True)
        self.key_path = self.work / "id_ed25519"

    def test_generate_and_reuse(self):
        info = ensure_ssh_key(self.key_path)
        self.assertTrue(info["created"])
        self.assertTrue(info["public_key"].startswith("ssh-ed25519 AAAA"))
        self.assertTrue(info["fingerprint"].startswith("SHA256:"))
        self.assertTrue(self.key_path.exists())
        self.assertEqual(info["path"], str(self.key_path))
        if os.name == "posix":
            self.assertEqual(self.key_path.stat().st_mode & 0o777, 0o600)
        public_file = self.work / "id_ed25519.pub"
        self.assertEqual(public_file.read_text(encoding="utf-8").strip(), info["public_key"])

        again = ensure_ssh_key(self.key_path)
        self.assertFalse(again["created"])
        self.assertEqual(again["public_key"], info["public_key"])
        self.assertEqual(again["fingerprint"], info["fingerprint"])

    def test_public_matches_private(self):
        info = ensure_ssh_key(self.key_path)
        from cryptography.hazmat.primitives import serialization

        private = serialization.load_ssh_private_key(self.key_path.read_bytes(), password=None)
        derived = private.public_key().public_bytes(
            serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH
        ).decode("ascii") + " hd-pcu@phone"
        self.assertEqual(derived, info["public_key"])

    def test_fingerprint_is_sha256_of_blob(self):
        info = ensure_ssh_key(self.key_path)
        blob = base64.b64decode(info["public_key"].split()[1])
        expected = "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode("ascii").rstrip("=")
        self.assertEqual(info["fingerprint"], expected)


@unittest.skipUnless(HAVE_CRYPTO, "нужна библиотека cryptography")
class SetupEndpointTest(unittest.TestCase):
    def setUp(self):
        self.work = _workdir()
        self.addCleanup(shutil.rmtree, str(self.work), True)
        self.key_path = str(self.work / "id_ed25519")
        self.config = {
            "listen_host": "127.0.0.1",
            "listen_port": 0,
            "managed_user": "kid",
            "ssh_host": "192.168.1.50",
            "ssh_user": "pcu",
            "ssh_key": self.key_path,
            "api_token": TOKEN,
            "audit_log": str(self.work / "audit.log"),
        }
        self.client = FakeClient()
        self.server = hd_server.create_server(self.config, port=0, client=self.client)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def call(self, path, token=TOKEN):
        headers = {}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        request = urllib.request.Request(self.base + path, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_setup_requires_token(self):
        status, body = self.call("/api/setup", token=None)
        self.assertEqual(status, 401)
        self.assertEqual(body["code"], "unauthorized")

    def test_setup_returns_public_key(self):
        status, body = self.call("/api/setup")
        self.assertEqual(status, 200)
        data = body["data"]
        self.assertTrue(data["public_key"].startswith("ssh-ed25519 "))
        self.assertTrue(data["fingerprint"].startswith("SHA256:"))
        self.assertEqual(data["ssh_host"], "192.168.1.50")
        self.assertEqual(data["ssh_user"], "pcu")
        self.assertEqual(data["managed_user"], "kid")
        self.assertTrue(Path(self.key_path).exists())
        self.assertEqual(data["public_key"], ensure_ssh_key(self.key_path)["public_key"])
        self.assertEqual(self.client.calls, [])  # setup не ходит на ноутбук

    def test_setup_creates_key_if_missing(self):
        if Path(self.key_path).exists():
            Path(self.key_path).unlink()
        status, body = self.call("/api/setup")
        self.assertEqual(status, 200)
        self.assertTrue(body["data"]["public_key"].startswith("ssh-ed25519 "))
        self.assertTrue(Path(self.key_path).exists())

    def test_setup_without_key_path(self):
        self.config["ssh_key"] = ""
        server = hd_server.create_server(self.config, port=0, client=FakeClient())
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:%d" % server.server_address[1]
        request = urllib.request.Request(base + "/api/setup", headers={"Authorization": "Bearer " + TOKEN})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                body = json.loads(response.read().decode("utf-8"))
            self.assertEqual(response.status, 200)
            self.assertEqual(body["data"]["public_key"], "")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
