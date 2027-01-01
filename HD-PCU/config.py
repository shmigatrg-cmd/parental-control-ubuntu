# -*- coding: utf-8 -*-
"""Настройки HD-PCU: значения по умолчанию, файл config.json и переменные окружения.

Файл конфигурации по умолчанию: $HD_PCU_DATA/config.json (или путь из $HD_PCU_CONFIG).
Переменные окружения имеют приоритет над файлом.
"""
from __future__ import annotations

import json
import logging
import os
import secrets
from pathlib import Path

PLUGIN_VERSION = "0.2.0"
DEFAULT_PORT = 8787

DEFAULTS = {
    "listen_host": "0.0.0.0",
    "listen_port": DEFAULT_PORT,
    "ssh_host": "",
    "ssh_port": 22,
    "ssh_user": "pcu",
    "ssh_key": "",
    "managed_user": "kid",
    "pctl_path": "/opt/parental/pctl.py",
    "timeout": 30,
    "screenshot_timeout": 120,
    "api_token": "",
    "audit_log": "",
}

# имя переменной -> (ключ конфигурации, тип)
ENV_KEYS = {
    "HD_PCU_HOST": ("listen_host", str),
    "HD_PCU_PORT": ("listen_port", int),
    "PCU_SSH_HOST": ("ssh_host", str),
    "PCU_SSH_PORT": ("ssh_port", int),
    "PCU_SSH_USER": ("ssh_user", str),
    "PCU_SSH_KEY": ("ssh_key", str),
    "PCU_USER": ("managed_user", str),
    "PCU_TOKEN": ("api_token", str),
    "HD_PCU_PCTL": ("pctl_path", str),
    "HD_PCU_TIMEOUT": ("timeout", int),
    "HD_PCU_AUDIT_LOG": ("audit_log", str),
}


def data_dir() -> Path:
    return Path(os.environ.get("HD_PCU_DATA") or "/var/lib/hd-pcu")


def config_path() -> Path:
    return Path(os.environ.get("HD_PCU_CONFIG") or (data_dir() / "config.json"))


def token_file() -> Path:
    return data_dir() / "token"


def ensure_api_token(config: dict) -> str:
    """Возвращает токен API: из конфига/PCU_TOKEN, из файла token или создаёт новый.

    Новый токен сохраняется в $HD_PCU_DATA/token (права 0600) и один раз
    печатается в лог (в Homedroid он виден в логах модуля).
    """
    token = str(config.get("api_token") or "").strip()
    if token:
        return token
    path = token_file()
    try:
        if path.exists():
            saved = path.read_text(encoding="utf-8").strip()
            if saved:
                config["api_token"] = saved
                return saved
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass
        token = secrets.token_urlsafe(32)
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(token + "\n")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        config["api_token"] = token
        logging.getLogger("hd_pcu.config").warning(
            "Создан API-токен HD-PCU: %s (файл %s)", token, path
        )
        return token
    except OSError as exc:
        logging.getLogger("hd_pcu.config").error(
            "не удалось создать API-токен в %s: %s", path, exc
        )
        return ""


def load_config(path=None) -> dict:
    """Читает config.json (если есть), накладывает переменные окружения.

    Битый или отсутствующий файл не считается ошибкой — берутся значения по умолчанию.
    """
    config = dict(DEFAULTS)
    file_path = Path(path) if path else config_path()
    try:
        with open(file_path, "r", encoding="utf-8") as handle:
            stored = json.load(handle)
        if isinstance(stored, dict):
            config.update(stored)
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        pass

    for env_name, (key, cast) in ENV_KEYS.items():
        raw = os.environ.get(env_name)
        if raw is None or raw == "":
            continue
        try:
            config[key] = cast(raw)
        except ValueError:
            continue
    return config
