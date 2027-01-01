# -*- coding: utf-8 -*-
"""Тесты каркаса HD-PCU (только стандартная библиотека, SSH не нужен)."""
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
from config import PLUGIN_VERSION  # noqa: E402
from pctl_client import PctlClient  # noqa: E402

TOKEN = "test-token"


class SkeletonTest(unittest.TestCase):
    def setUp(self):
        base = Path(os.environ.get("HD_PCU_TEST_TMP") or os.environ.get("PCTL_TEST_TMP") or tempfile.gettempdir())
        base.mkdir(parents=True, exist_ok=True)
        self.audit_path = str(base / ("hd-pcu-skel-%s.log" % uuid.uuid4().hex[:8]))
        self.config = {
            "listen_host": "127.0.0.1",
            "listen_port": 0,
            "ssh_host": "",
            "ssh_key": "",
            "api_token": TOKEN,
            "audit_log": self.audit_path,
        }
        self.server = hd_server.create_server(self.config, port=0)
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

    def _get(self, path):
        request = urllib.request.Request(self.base + path, headers={"Authorization": "Bearer " + TOKEN})
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def test_ping_without_ssh(self):
        status, body = self._get("/api/ping")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertIsNone(body["error"])
        self.assertEqual(body["data"]["service"], "hd-pcu")
        self.assertEqual(body["data"]["version"], PLUGIN_VERSION)
        self.assertFalse(body["data"]["agent"]["reachable"])
        self.assertFalse(body["data"]["agent"]["configured"])

    def test_unknown_path(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/does-not-exist")
        self.assertEqual(ctx.exception.code, 404)
        body = json.loads(ctx.exception.read().decode("utf-8"))
        self.assertFalse(body["ok"])
        self.assertEqual(body["code"], "not_found")

    def test_wrong_method(self):
        request = urllib.request.Request(
            self.base + "/api/ping",
            data=b"{}",
            method="POST",
            headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"},
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(ctx.exception.code, 405)
        body = json.loads(ctx.exception.read().decode("utf-8"))
        self.assertEqual(body["code"], "method_not_allowed")

    def test_module_manifest(self):
        manifest = json.loads((PLUGIN_DIR / "module.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["id"], "hd-pcu")
        self.assertEqual(manifest["version"], PLUGIN_VERSION)
        self.assertEqual(manifest["port"], 8787)
        self.assertEqual(manifest["health"], "/api/ping")
        self.assertTrue(manifest["run"])
        self.assertIn("python3", manifest["install"])
        self.assertIn("py3-paramiko", manifest["install"])

    def test_client_not_configured(self):
        client = PctlClient(self.config)
        self.assertFalse(client.configured())
        with self.assertRaises(Exception) as ctx:
            client.run(["ping"])
        self.assertEqual(getattr(ctx.exception, "code", None), "not_configured")

    def test_packaging_manifests(self):
        apps = json.loads((PLUGIN_DIR / "apps.json").read_text(encoding="utf-8"))
        self.assertIsInstance(apps, list)
        self.assertEqual(len(apps), 1)
        app = apps[0]
        self.assertEqual(app["id"], "hd-pcu")
        self.assertEqual(app["port"], 8787)
        self.assertEqual(app["data"], ["/var/lib/hd-pcu"])
        self.assertEqual(app["env"]["HD_PCU_DATA"], "/var/lib/hd-pcu")
        self.assertIn("server.py", app["install"])
        self.assertIn("py3-paramiko", app["install"])
        self.assertTrue((PLUGIN_DIR / "Dockerfile").exists())
        self.assertTrue((PLUGIN_DIR / "healthcheck.py").exists())
        self.assertTrue((PLUGIN_DIR / "ui.html").exists())
        self.assertIn("ui.html", (PLUGIN_DIR / "Dockerfile").read_text(encoding="utf-8"))
        workflow = PLUGIN_DIR.parent / ".github" / "workflows" / "hd-pcu-image.yml"
        self.assertTrue(workflow.exists())
        self.assertIn("ghcr.io/shmigatrg-cmd/hd-pcu", workflow.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
