# -*- coding: utf-8 -*-
"""Проверка /api/ping для Docker HEALTHCHECK (и ручной проверки образа)."""
from __future__ import annotations

import json
import os
import sys
import urllib.request


def main() -> int:
    port = int(os.environ.get("HD_PCU_PORT") or 8787)
    token = (os.environ.get("PCU_TOKEN") or "").strip()
    if not token:
        path = os.path.join(os.environ.get("HD_PCU_DATA") or "/var/lib/hd-pcu", "token")
        try:
            with open(path, "r", encoding="utf-8") as handle:
                token = handle.read().strip()
        except OSError:
            token = ""
    headers = {"Authorization": "Bearer " + token} if token else {}
    request = urllib.request.Request("http://127.0.0.1:%d/api/ping" % port, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
            if response.status == 200 and payload.get("ok"):
                return 0
    except Exception:
        pass
    return 1


if __name__ == "__main__":
    sys.exit(main())
