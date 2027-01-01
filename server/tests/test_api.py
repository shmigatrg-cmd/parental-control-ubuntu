# -*- coding: utf-8 -*-
"""Тесты API pctl (ping, envelope, batch, аудит, validation setup-access).

Запуск: python3 server/tests/test_api.py
Работает в dev-режиме (PCTL_STATE_DIR), SSH и root не нужны.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

PCTL = Path(__file__).resolve().parents[1] / "pctl.py"


class PctlApiTest(unittest.TestCase):
    def setUp(self):
        # В песочнице DSH каталоги Python во временной папке могут быть недоступны
        # для записи — тогда базовый путь можно задать через PCTL_TEST_TMP.
        base = Path(os.environ.get("PCTL_TEST_TMP") or tempfile.gettempdir())
        base.mkdir(parents=True, exist_ok=True)
        self.work_dir = base / ("pctl-test-" + uuid.uuid4().hex[:8])
        self.work_dir.mkdir()
        self.env = dict(os.environ)
        self.env.update({
            "PCTL_STATE_DIR": str(self.work_dir),
            "PCTL_HOSTS_FILE": str(self.work_dir / "hosts"),
            "PCTL_AUDIT_LOG": str(self.work_dir / "audit.log"),
            "PCTL_DEFAULT_USER": "kid",
        })

    def tearDown(self):
        shutil.rmtree(self.work_dir, ignore_errors=True)

    def run_pctl(self, args, stdin=None):
        proc = subprocess.run(
            [sys.executable, str(PCTL)] + list(args),
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=self.env,
            timeout=60,
        )
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        return proc.returncode, payload

    # ---------------------------------------------------------------- ping

    def test_ping_flat(self):
        code, payload = self.run_pctl(["ping"])
        self.assertEqual(code, 0)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["service"], "pctl")
        self.assertTrue(payload["version"])

    def test_ping_envelope(self):
        code, payload = self.run_pctl(["--envelope", "ping"])
        self.assertEqual(code, 0)
        self.assertEqual(set(payload), {"ok", "data", "error", "code"})
        self.assertTrue(payload["ok"])
        self.assertIsNone(payload["error"])
        self.assertIsNone(payload["code"])
        self.assertEqual(payload["data"]["service"], "pctl")

    # -------------------------------------------------------- совместимость

    def test_flat_output_unchanged(self):
        _code, payload = self.run_pctl(["status", "--user", "kid"])
        self.assertTrue(payload["ok"])
        self.assertIn("users", payload)
        self.assertNotIn("data", payload)

    def test_envelope_status(self):
        _code, payload = self.run_pctl(["--envelope", "status", "--user", "kid"])
        self.assertTrue(payload["ok"])
        self.assertIn("users", payload["data"])

    # --------------------------------------------------------------- ошибки

    def test_error_code_bad_schedule(self):
        code, payload = self.run_pctl([
            "--envelope", "set-schedule", "--start", "25:00", "--end", "21:00", "--user", "kid",
        ])
        self.assertEqual(code, 1)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["code"], 400)
        self.assertIsNone(payload["data"])
        self.assertIn("ЧЧ:ММ", payload["error"])

    def test_error_code_not_found(self):
        _code, payload = self.run_pctl([
            "--envelope", "reset-app-limit", "--user", "kid", "--id", "no-such-limit",
        ])
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["code"], 404)

    def test_flat_error_has_code(self):
        _code, payload = self.run_pctl(["set-schedule", "--start", "25:00", "--end", "21:00", "--user", "kid"])
        self.assertFalse(payload["ok"])
        self.assertIn("error", payload)
        self.assertEqual(payload["code"], 400)

    # ---------------------------------------------------------------- batch

    def test_batch_commands(self):
        _code, payload = self.run_pctl([
            "--envelope", "batch", "--commands", "status --user kid, version",
        ])
        self.assertTrue(payload["ok"])
        results = payload["data"]["results"]
        self.assertEqual(len(results), 2)
        self.assertTrue(results[0]["ok"])
        self.assertEqual(results[0]["command"], "status --user kid")
        self.assertIn("users", results[0]["data"])
        self.assertTrue(results[1]["ok"])

    def test_batch_stdin_json(self):
        stdin = json.dumps(["version", "ping"])
        _code, payload = self.run_pctl(["--envelope", "batch", "--stdin"], stdin=stdin)
        results = payload["data"]["results"]
        self.assertEqual([r["command"] for r in results], ["version", "ping"])
        self.assertTrue(all(r["ok"] for r in results))

    def test_batch_bad_commands(self):
        _code, payload = self.run_pctl([
            "--envelope", "batch", "--commands", "nosuchcmd, batch --commands status, daemon",
        ])
        self.assertTrue(payload["ok"])
        results = payload["data"]["results"]
        self.assertFalse(results[0]["ok"])
        self.assertEqual(results[0]["code"], 400)
        self.assertNotIn("usage:", results[0]["error"])
        self.assertFalse(results[1]["ok"])
        self.assertIn("запрещена", results[1]["error"])
        self.assertFalse(results[2]["ok"])

    def test_batch_without_envelope(self):
        _code, payload = self.run_pctl(["batch", "--commands", "version"])
        self.assertTrue(payload["ok"])
        self.assertIn("results", payload)
        self.assertNotIn("data", payload)

    # ---------------------------------------------------------------- аудит

    def test_audit_log(self):
        self.run_pctl(["--audit-log", "--envelope", "ping"])
        self.run_pctl(["--audit-log", "--envelope", "set-schedule", "--start", "25:00", "--end", "21:00", "--user", "kid"])
        path = self.env["PCTL_AUDIT_LOG"]
        with open(path, "r", encoding="utf-8") as handle:
            lines = [json.loads(line) for line in handle if line.strip()]
        self.assertEqual(len(lines), 2)
        first, second = lines
        self.assertEqual(first["command"], "ping")
        self.assertTrue(first["ok"])
        for field in ("ts", "user", "argv", "client", "exit"):
            self.assertIn(field, first)
        self.assertEqual(second["command"], "set-schedule")
        self.assertFalse(second["ok"])
        self.assertEqual(second["code"], 400)
        self.assertEqual(second["exit"], 1)

    def test_batch_logs_once(self):
        self.run_pctl(["--audit-log", "batch", "--commands", "version, ping"])
        with open(self.env["PCTL_AUDIT_LOG"], "r", encoding="utf-8") as handle:
            lines = [json.loads(line) for line in handle if line.strip()]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["command"], "batch")

    # ------------------------------------------------------ setup-access

    def test_setup_access_bad_key(self):
        _code, payload = self.run_pctl(["--envelope", "setup-access", "--user", "pcu", "--key", "bad"])
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["code"], 400)
        self.assertIn("ssh-ed25519", payload["error"])

    def test_setup_access_bad_user(self):
        _code, payload = self.run_pctl([
            "--envelope", "setup-access", "--user", "Bad Name", "--key", "ssh-ed25519 AAAA",
        ])
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["code"], 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
