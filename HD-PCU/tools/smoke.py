#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Smoke-проверка HD-PCU по HTTP (LAN или Tailscale). Только стандартная библиотека.

    python3 smoke.py --url http://100.x.y.z:8787 --token <ТОКЕН> --user kid

Проверяет: /api/ping (+ доступность ноутбука), /api/setup, /api/status,
валидацию, 401 без токена и 403 на /api/exec. Ненулевой код выхода — есть провалы.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request


def call(base, method, path, token=None, body=None):
    headers = {}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        base.rstrip("/") + path, data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except Exception:
            payload = {}
        return exc.code, payload


def main() -> int:
    # При перенаправлении вывода (пайп/CI) на Windows кодировка консоли может
    # отличаться от UTF-8 — печатаем в UTF-8, чтобы вывод читался однозначно.
    if not sys.stdout.isatty():
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="Smoke-проверка HD-PCU")
    parser.add_argument("--url", required=True, help="http://<адрес телефона>:8787")
    parser.add_argument("--token", required=True, help="Bearer-токен из $HD_PCU_DATA/token")
    parser.add_argument("--user", default="kid", help="управляемая учётная запись (по умолчанию kid)")
    parser.add_argument("--no-agent", action="store_true", help="не требовать доступности ноутбука")
    args = parser.parse_args()

    failures = 0

    def check(name, condition, detail=""):
        nonlocal failures
        print(("PASS  " if condition else "FAIL  ") + name + ((" — " + str(detail)) if not condition and detail else ""))
        if not condition:
            failures += 1

    status, body = call(args.url, "GET", "/api/ping", args.token)
    check("GET /api/ping → 200 ok", status == 200 and body.get("ok"), body)
    agent = (body.get("data") or {}).get("agent") or {}
    if not args.no_agent:
        check(
            "ноутбук доступен (agent.reachable)",
            bool(agent.get("reachable")),
            agent.get("error") or agent,
        )

    try:
        with urllib.request.urlopen(args.url.rstrip("/") + "/", timeout=30) as response:
            html = response.read().decode("utf-8", "replace")
            ui_ok = (
                response.status == 200
                and "text/html" in (response.headers.get("Content-Type") or "")
                and "HD-PCU" in html
            )
    except Exception:
        ui_ok = False
    check("GET / → веб-интерфейс (HTML)", ui_ok)

    status, body = call(args.url, "GET", "/api/setup", args.token)
    data = body.get("data") or {}
    check(
        "GET /api/setup → публичный ключ",
        status == 200 and str(data.get("public_key", "")).startswith("ssh-ed25519 "),
        body.get("error") or body,
    )

    user_query = urllib.parse.quote(args.user)
    status, body = call(args.url, "GET", "/api/status?user=" + user_query, args.token)
    users = ((body.get("data") or {}).get("users") or [])
    check(
        "GET /api/status?user=%s → состояние" % args.user,
        status == 200 and body.get("ok") and any(u.get("user") == args.user for u in users),
        body.get("error") or body,
    )

    status, body = call(args.url, "POST", "/api/time/add", args.token, {"minutes": 0, "user": args.user})
    check(
        "валидация: minutes=0 → 400 bad_request",
        status == 400 and body.get("code") == "bad_request",
        body,
    )

    status, body = call(args.url, "GET", "/api/status?user=" + user_query)
    check("без токена → 401 unauthorized", status == 401 and body.get("code") == "unauthorized", body)

    status, body = call(args.url, "POST", "/api/exec", args.token, {"command": "id"})
    check("POST /api/exec → 403 forbidden", status == 403 and body.get("code") == "forbidden", body)

    print("ИТОГ: OK" if failures == 0 else "ИТОГ: провалов %d" % failures)
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
