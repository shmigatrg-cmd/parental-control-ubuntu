# -*- coding: utf-8 -*-
"""SSH-ключ Ed25519 для HD-PCU: генерация при первом запуске и чтение публичной части.

Приватный ключ хранится в приватном файле плагина (права 0600), публичный —
рядом в `<ключ>.pub` и возвращается эндпоинтом /api/setup.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
from pathlib import Path

log = logging.getLogger("hd_pcu.sshkey")

KEY_COMMENT = "hd-pcu@phone"


def ssh_fingerprint(public_line: str) -> str:
    """Отпечаток в формате OpenSSH: SHA256:..."""
    parts = (public_line or "").strip().split()
    if len(parts) < 2:
        return ""
    try:
        raw = base64.b64decode(parts[1], validate=True)
    except Exception:
        return ""
    return "SHA256:" + base64.b64encode(hashlib.sha256(raw).digest()).decode("ascii").rstrip("=")


def _public_from_private(private) -> str:
    from cryptography.hazmat.primitives import serialization

    blob = private.public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH
    )
    return blob.decode("ascii") + " " + KEY_COMMENT


def _load_public(path: Path) -> str:
    from cryptography.hazmat.primitives import serialization

    data = path.read_bytes()
    private = serialization.load_ssh_private_key(data, password=None)
    return _public_from_private(private)


def _generate(path: Path) -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    private = Ed25519PrivateKey.generate()
    pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.OpenSSH,
        serialization.NoEncryption(),
    )
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(pem)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return _public_from_private(private)


def ensure_ssh_key(key_path) -> dict:
    """Возвращает {'path', 'public_key', 'fingerprint', 'created'}.

    Если файла ключа нет — создаёт новый Ed25519. Требует cryptography
    (в Homedroid/Alpine приходит вместе с paramiko).
    """
    path = Path(str(key_path))
    created = False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    if path.exists() and path.stat().st_size > 0:
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        public = _load_public(path)
    else:
        public = _generate(path)
        created = True
    public_path = path.with_name(path.name + ".pub")
    try:
        current = public_path.read_text(encoding="utf-8").strip() if public_path.exists() else ""
        if current != public:
            public_path.write_text(public + "\n", encoding="utf-8")
            try:
                os.chmod(public_path, 0o644)
            except OSError:
                pass
    except OSError as exc:
        log.warning("не удалось записать публичный ключ %s: %s", public_path, exc)
    result = {
        "path": str(path),
        "public_key": public,
        "fingerprint": ssh_fingerprint(public),
        "created": created,
    }
    if created:
        log.warning("Создан SSH-ключ %s: %s", path, result["fingerprint"])
    return result
