#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pctl — агент родительского контроля для Ubuntu/Linux.

Один файл, только стандартная библиотека Python 3.8+.

Установка:
    sudo bash install.sh          # из каталога, где лежит этот файл

Примеры:
    sudo pctl status --user kid
    sudo pctl add-time --minutes 15 --user kid
    sudo pctl block-app --id minecraft --pattern 'minecraft'
    sudo pctl daemon --interval 20

Все команды печатают ровно один JSON-объект в stdout и завершаются с кодом
0 (успех) или 1 (ошибка). Именно этот JSON читает Android-приложение.

Для плагина HD-PCU (с 1.6.0):
    sudo pctl --envelope status --user kid
    sudo pctl --audit-log --envelope batch --commands "status --user kid,version"
    sudo pctl --envelope setup-access --user pcu --key "ssh-ed25519 AAAA..."
    --envelope — конверт {ok, data, error, code}, --audit-log — аудит-лог вызовов.
    Контракт: docs/API.md.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import getpass
import hashlib
import io
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time
import traceback
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

try:  # только Linux
    import fcntl
except ImportError:  # pragma: no cover - Windows, режим отладки
    fcntl = None

try:  # только POSIX
    import pwd
except ImportError:  # pragma: no cover
    pwd = None

VERSION = "1.6.1"

# --------------------------------------------------------------------------
# Пути и константы
# --------------------------------------------------------------------------

_DEV_STATE_DIR = os.environ.get("PCTL_STATE_DIR")

STATE_DIR = Path(_DEV_STATE_DIR) if _DEV_STATE_DIR else Path("/var/lib/parental")
STATE_FILE = STATE_DIR / "state.json"
LOCK_FILE = STATE_DIR / "state.lock"
HOSTS_FILE = Path(os.environ.get("PCTL_HOSTS_FILE", "/etc/hosts"))

# Конверт ответа и аудит (включаются глобальными флагами --envelope / --audit-log).
ENVELOPE = False
AUDIT_ENABLED = False
AUDIT_FILE = os.environ.get("PCTL_AUDIT_LOG") or "/var/log/parental/audit.log"
AUDIT_COMMAND = ""
AUDIT_ARGV = []

# Наличие PCTL_STATE_DIR включает "режим разработки": без root и без systemd.
DEV_MODE = bool(_DEV_STATE_DIR)

GRAPHICAL_TYPES = ("x11", "wayland", "mir")
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

BEGIN_MARK = "# BEGIN parental-control"
END_MARK = "# END parental-control"

# Процессы, которые нельзя трогать никогда: иначе развалится сеанс или SSH.
NEVER_KILL = {
    "sshd", "ssh", "systemd", "systemd-journald", "systemd-logind", "systemd-udevd",
    "systemd-user-sessions", "dbus-daemon", "dbus-broker", "dbus-broker-launch",
    "gnome-shell", "gnome-session-binary", "gnome-session", "gnome-settings-daemon",
    "xorg", "xwayland", "xinit", "startx", "gdm", "gdm3", "gdm-session-worker",
    "login", "polkitd", "pulseaudio", "pipewire", "pipewire-pulse", "wireplumber",
    "xdg-desktop-portal", "xdg-desktop-portal-gnome", "xdg-desktop-portal-gtk",
    "ibus-daemon", "gnome-keyring-daemon", "at-spi-bus-launcher", "at-spi2-registryd",
    "snapd", "sudo", "su", "runuser", "bash", "sh", "dash", "zsh", "init", "cron",
    "rsyslogd", "python3", "python", "pctl", "pctl.py", "nscd", "systemd-resolved",
    # службы рабочего стола: их закрытие ничего не даёт, а сеанс может пострадать
    "dconf-service", "gvfsd", "gvfsd-fuse", "gvfs-afc-volume-monitor", "gvfsd-metadata",
    "xdg-document-portal", "xdg-permission-store", "goa-daemon", "goa-identity-service",
    "evolution-alarm-notify", "evolution-addressbook-factory", "evolution-calendar-factory",
    "evolution-source-registry", "evolution-user-prompter", "gnome-shell-calendar-server",
    "tracker-miner-fs-3", "tracker-extract-3", "gjs",
}


# --------------------------------------------------------------------------
# Утилиты
# --------------------------------------------------------------------------

def now_local() -> datetime:
    return datetime.now()


def today_str() -> str:
    return date.today().isoformat()


def _audit_client() -> str:
    """Адрес клиента SSH. sudo чистит окружение, поэтому ищем SSH_CONNECTION у предков."""
    conn = os.environ.get("SSH_CONNECTION") or ""
    if conn:
        return conn.split()[0]
    try:
        pid = os.getpid()
        for _ in range(6):
            with open("/proc/%d/stat" % pid, "rb") as handle:
                stat = handle.read().decode("ascii", "replace")
            pid = int(stat.rsplit(")", 1)[1].split()[1])
            if pid <= 1:
                break
            with open("/proc/%d/environ" % pid, "rb") as handle:
                environ = handle.read().split(b"\0")
            for item in environ:
                if item.startswith(b"SSH_CONNECTION="):
                    return item.split(b"=", 1)[1].decode("utf-8", "replace").split()[0]
    except (OSError, ValueError, IndexError):
        pass
    return ""


def _audit_write(payload: dict, exit_code: int) -> None:
    """Пишет одну JSON-строку в аудит-лог; ошибки логирования не ломают команду."""
    if not AUDIT_ENABLED:
        return
    try:
        entry = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "user": os.environ.get("SUDO_USER") or getpass.getuser(),
            "command": AUDIT_COMMAND,
            "argv": list(AUDIT_ARGV),
            "ok": bool(payload.get("ok")),
            "error": payload.get("error") or "",
            "code": payload.get("code"),
            "exit": exit_code,
            "client": _audit_client(),
        }
        path = Path(AUDIT_FILE)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if path.exists() and path.stat().st_size > 2 * 1024 * 1024:
                os.replace(str(path), str(path) + ".1")
        except OSError:
            pass
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, line.encode("utf-8"))
        finally:
            os.close(fd)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except Exception:
        sys.stderr.write("pctl: не удалось записать аудит-лог\n")


def emit(payload: dict, code: int = 0) -> None:
    """Печатает JSON и завершает процесс.

    Без --envelope вывод прежний (его читает Android-приложение).
    С --envelope ответ оборачивается в {ok, data, error, code}.
    """
    result = payload
    if ENVELOPE:
        if payload.get("ok"):
            data = {k: v for k, v in payload.items() if k not in ("ok", "error", "code")}
            result = {"ok": True, "data": data, "error": None, "code": None}
        else:
            result = {
                "ok": False,
                "data": None,
                "error": payload.get("error"),
                "code": payload.get("code", 500),
            }
    try:
        _audit_write(payload, code)
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    finally:
        raise SystemExit(code)


def fail(message: str, code: int = 1, error_code: int = 400) -> None:
    """Ошибка: code — код выхода процесса, error_code — семантический код в JSON."""
    emit({"ok": False, "error": message, "code": error_code, "version": VERSION}, code)


def clamp(value, low, high):
    return max(low, min(high, value))


def _sh(cmd, timeout=10.0, stdin_text=None):
    """Запуск внешней команды. Возвращает (код, stdout, stderr)."""
    try:
        proc = subprocess.run(
            cmd,
            input=stdin_text,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            text=True,
        )
        return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()
    except FileNotFoundError:
        return 127, "", "команда не найдена: %s" % cmd[0]
    except subprocess.TimeoutExpired:
        return 124, "", "превышено время выполнения: %s" % " ".join(map(str, cmd))
    except Exception as exc:  # pragma: no cover
        return 1, "", str(exc)


def slugify(text: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    if not base:
        base = "app-" + hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:8]
    return base[:48]


def parse_hhmm(value):
    """'08:30' -> 510 (минуты от полуночи). None для мусора."""
    if value is None:
        return None
    try:
        hh, mm = str(value).strip().split(":", 1)
        hours, minutes = int(hh), int(mm)
    except (ValueError, AttributeError):
        return None
    if 0 <= hours <= 23 and 0 <= minutes <= 59:
        return hours * 60 + minutes
    return None


def hhmm_text(minutes: int) -> str:
    return "%02d:%02d" % (minutes // 60, minutes % 60)


def pwd_row(name):
    if pwd is None:
        return None
    try:
        return pwd.getpwnam(name)
    except (KeyError, TypeError):
        return None


def system_users():
    """Реальные человеческие учётные записи (uid >= 1000, есть домашний каталог)."""
    if pwd is None:
        return []
    result = []
    for entry in pwd.getpwall():
        if entry.pw_uid < 1000 or entry.pw_uid >= 65534:
            continue
        if entry.pw_shell.endswith(("nologin", "false")):
            continue
        if not entry.pw_dir or not os.path.isdir(entry.pw_dir):
            continue
        result.append(entry.pw_name)
    return sorted(set(result))


# --------------------------------------------------------------------------
# Хранилище состояния
# --------------------------------------------------------------------------

def configure_paths(state_dir):
    global STATE_DIR, STATE_FILE, LOCK_FILE, DEV_MODE
    if state_dir:
        STATE_DIR = Path(state_dir).expanduser()
        DEV_MODE = True
    STATE_FILE = STATE_DIR / "state.json"
    LOCK_FILE = STATE_DIR / "state.lock"


@contextmanager
def state_lock(write=True):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    handle = open(str(LOCK_FILE), "a+")
    try:
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        yield
    finally:
        if fcntl is not None:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        handle.close()


def default_state():
    return {
        "version": 1,
        "paused": False,
        "sites": [],
        "defaults": {"limit_min": 120, "poll_sec": 20, "term_after_min": 5},
        "users": {},
    }


def default_user(limit_min=120):
    return {
        "enabled": True,
        "limit_min": int(limit_min),
        "bonus_min": 0,
        "used_min": 0.0,
        "used_date": today_str(),
        "schedule": {
            "enabled": False,
            "from": "08:00",
            "to": "21:00",
            "days": list(DAYS),
        },
        "blocked_apps": [],
        "app_limits": [],
        "events": [],
    }


def load_state():
    data = None
    try:
        with open(str(STATE_FILE), "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (FileNotFoundError, ValueError, OSError):
        data = None
    if not isinstance(data, dict):
        data = default_state()
    for key, value in default_state().items():
        data.setdefault(key, value if not isinstance(value, (list, dict)) else type(value)())
    data.setdefault("users", {})
    data.setdefault("sites", [])
    data.setdefault("defaults", default_state()["defaults"])
    return data


def save_state(state):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".json.tmp")
    with open(str(tmp), "w", encoding="utf-8") as handle:
        json.dump(state, handle, ensure_ascii=False, indent=1)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(str(tmp), str(STATE_FILE))
    try:
        os.chmod(str(STATE_FILE), 0o600)
    except OSError:
        pass


def add_event(rec, text, dedupe_seconds=300):
    events = rec.setdefault("events", [])
    stamp = datetime.now()
    if events:
        last = events[-1]
        if last.get("text") == text:
            try:
                last_dt = datetime.strptime(last.get("iso", ""), "%Y-%m-%dT%H:%M:%S")
                if (stamp - last_dt).total_seconds() < dedupe_seconds:
                    return
            except (ValueError, TypeError):
                pass
    events.append({"ts": stamp.strftime("%d.%m %H:%M"), "iso": stamp.strftime("%Y-%m-%dT%H:%M:%S"), "text": text})
    del events[:-40]


def normalize_user(rec, today=None):
    """Сброс счётчика при смене суток. Возвращает True, если что-то изменилось."""
    today = today or today_str()
    changed = False
    if rec.get("used_date") != today:
        rec["used_date"] = today
        rec["used_min"] = 0.0
        rec["bonus_min"] = 0
        add_event(rec, "Новый день — счётчик времени сброшен")
        changed = True
    try:
        used = float(rec.get("used_min", 0.0))
    except (TypeError, ValueError):
        used = 0.0
    if used < 0:
        used = 0.0
        changed = True
    if abs(used - float(rec.get("used_min", 0.0))) > 1e-9:
        rec["used_min"] = used
        changed = True

    # суточный сброс расходования по лимитам приложений
    for item in rec.get("app_limits") or []:
        if item.get("used_date") != today:
            item["used_date"] = today
            item["used_min"] = 0.0
            changed = True
    return changed


def get_or_create_user(state, name, limit_min=None):
    users = state.setdefault("users", {})
    rec = users.get(name)
    created = False
    if not isinstance(rec, dict):
        rec = default_user(limit_min if limit_min is not None else int(state.get("defaults", {}).get("limit_min", 120)))
        users[name] = rec
        created = True
        add_event(rec, "Учётная запись взята под контроль")
    for key, value in default_user().items():
        if key not in rec:
            rec[key] = value if not isinstance(value, (list, dict)) else type(value)()
    return rec, created


def default_target(state):
    users = list((state.get("users") or {}).keys())
    if len(users) == 1:
        return users[0]
    return os.environ.get("PCTL_DEFAULT_USER") or None


def ensure_account(name):
    """Учётная запись должна реально существовать на компьютере."""
    if pwd is None:
        return
    if pwd_row(name) is None:
        fail("На компьютере нет учётной записи «%s»" % name, error_code=404)


def mutate(args_user, fn):
    """Транзакция над состоянием: загрузка под блокировкой, fn(...), сохранение."""
    with state_lock():
        state = load_state()
        user = args_user or default_target(state)
        if not user:
            fail("Не указана учётная запись: добавьте --user <имя>")
        ensure_account(user)
        rec, _created = get_or_create_user(state, user)
        normalize_user(rec)
        result = fn(state, rec, user) or {}
        save_state(state)
        return result, rec, user


# --------------------------------------------------------------------------
# systemd / logind / процессы
# --------------------------------------------------------------------------

def loginctl(*args, timeout=8.0):
    return _sh(["loginctl"] + list(args), timeout=timeout)


def session_info(session_id):
    code, out, _err = loginctl(
        "show-session", str(session_id),
        "-p", "Type", "-p", "State", "-p", "LockedHint", "-p", "Active", "-p", "Display",
    )
    info = {}
    for line in out.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            info[key] = value
    return {
        "type": info.get("Type", ""),
        "state": info.get("State", ""),
        "locked": info.get("LockedHint", ""),
        "active": info.get("Active", ""),
        "display": info.get("Display", ""),
    }


def list_sessions(user=None):
    code, out, _err = loginctl("list-sessions", "--no-legend")
    if code != 0:
        return []
    sessions = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        session_id, _uid, name = parts[0], parts[1], parts[2]
        if user and name != user:
            continue
        item = {"id": session_id, "user": name}
        item.update(session_info(session_id))
        sessions.append(item)
    return sessions


def user_sessions(user):
    return [s for s in list_sessions(user) if s.get("type") in GRAPHICAL_TYPES]


def user_display(user):
    for session in user_sessions(user):
        display = (session.get("display") or "").strip()
        if display:
            return display if display.startswith(":") else ":" + display
    return ":0"


def session_env(user):
    """Окружение графического сеанса пользователя (нужно для снимка экрана)."""
    row = pwd_row(user)
    if row is None:
        return None
    env = {
        "XDG_RUNTIME_DIR": "/run/user/%d" % row.pw_uid,
        "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/%d/bus" % row.pw_uid,
    }
    wanted = ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "XAUTHORITY")
    for proc in proc_entries(row.pw_uid):
        try:
            with open("/proc/%d/environ" % proc["pid"], "rb") as handle:
                raw = handle.read()
        except OSError:
            continue
        for chunk in raw.split(b"\x00"):
            if b"=" not in chunk:
                continue
            key, value = chunk.split(b"=", 1)
            name = key.decode("utf-8", "replace")
            if name in wanted and name not in env:
                env[name] = value.decode("utf-8", "replace")
        if "DISPLAY" in env or "WAYLAND_DISPLAY" in env:
            break
    env.setdefault("DISPLAY", user_display(user))
    env.setdefault("WAYLAND_DISPLAY", "wayland-0")
    return env


def _run_as(user, env, argv, timeout=15):
    """Запускает команду от имени пользователя с нужным окружением сеанса."""
    cmd = ["runuser", "-u", user, "--", "env"]
    for key, value in (env or {}).items():
        cmd.append("%s=%s" % (key, value))
    cmd.extend(argv)
    return _sh(cmd, timeout=timeout)


# Снимок через портал рабочего стола. На GNOME 45+ shell-интерфейс
# org.gnome.Shell.Screenshot недоступен сторонним вызывающим (AccessDenied),
# а портал работает и в Wayland. Скрипт выполняется от имени пользователя.
PORTAL_HELPER = r'''
import os
import sys
import time
import urllib.parse

import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

target = sys.argv[1]
token = "pctl%d" % int(time.time())
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
loop = GLib.MainLoop()
state = {}


def on_response(conn, sender, path, iface, signal, params):
    response, results = params.unpack()
    state["response"] = response
    state["results"] = results
    loop.quit()


reply = bus.call_sync(
    "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
    "org.freedesktop.portal.Screenshot", "Screenshot",
    GLib.Variant("(sa{sv})", ("", {
        "handle_token": GLib.Variant("s", token),
        "interactive": GLib.Variant("b", False),
    })),
    GLib.VariantType("(o)"), Gio.DBusCallFlags.NONE, 15000, None)
handle = reply.unpack()[0]
bus.signal_subscribe(
    "org.freedesktop.portal.Desktop", "org.freedesktop.portal.Request",
    "Response", handle, None, Gio.DBusSignalFlags.NONE, on_response)
GLib.timeout_add_seconds(15, loop.quit)
loop.run()

if state.get("response") != 0:
    sys.exit(3)
uri = (state.get("results") or {}).get("uri", "")
if not uri.startswith("file://"):
    sys.exit(4)
src = urllib.parse.unquote(uri[len("file://"):])
with open(src, "rb") as handle_in:
    data = handle_in.read()
with open(target, "wb") as handle_out:
    handle_out.write(data)
try:
    os.remove(src)
except OSError:
    pass
print("ok")
'''


def capture_via_portal(user, target):
    """Снимок через xdg-desktop-portal (GNOME 45+, Wayland). True при успехе."""
    if not _which("python3"):
        return False
    helper = "/tmp/pctl-portal-%d.py" % os.getpid()
    try:
        with open(helper, "w", encoding="utf-8") as handle:
            handle.write(PORTAL_HELPER)
        os.chmod(helper, 0o755)
    except OSError:
        return False
    try:
        env = session_env(user)
        _run_as(user, env, ["python3", helper, target], timeout=40)
        return os.path.exists(target) and os.path.getsize(target) > 1000
    except Exception:
        return False
    finally:
        try:
            os.unlink(helper)
        except OSError:
            pass


def capture_screen(user):
    """Делает снимок экрана пользователя. Возвращает (путь, способ) или (None, причина)."""
    row = pwd_row(user)
    if row is None:
        return None, "нет такой учётной записи"
    if not user_sessions(user):
        return None, "нет активного графического сеанса — экран не с чем снимать"

    env = session_env(user)
    stamp = int(time.time())
    target = "/tmp/pctl-screen-%d.png" % stamp

    tried = ["portal"]
    if capture_via_portal(user, target):
        return target, "portal"

    quoted = "'%s'" % target
    attempts = [
        # GNOME: новый и старый формат метода org.gnome.Shell.Screenshot
        ("gnome-shell", [
            "gdbus", "call", "--session",
            "--dest", "org.gnome.Shell",
            "--object-path", "/org/gnome/Shell/Screenshot",
            "--method", "org.gnome.Shell.Screenshot.Screenshot",
            "false", "false", quoted,
        ]),
        ("gnome-shell-old", [
            "gdbus", "call", "--session",
            "--dest", "org.gnome.Shell",
            "--object-path", "/org/gnome/Shell/Screenshot",
            "--method", "org.gnome.Shell.Screenshot.Screenshot",
            quoted, "false",
        ]),
        ("gnome-screenshot", ["gnome-screenshot", "-f", target]),
        ("grim", ["grim", target]),
        ("spectacle", ["spectacle", "-b", "-n", "-o", target]),
        ("xfce4-screenshooter", ["xfce4-screenshooter", "-f", "-s", target]),
        ("scrot", ["scrot", "-o", target]),
        ("import", ["import", "-window", "root", target]),
    ]

    for name, argv in attempts:
        if not _which(argv[0]):
            continue
        tried.append(name)
        _run_as(user, env, argv, timeout=20)
        try:
            if os.path.exists(target) and os.path.getsize(target) > 1000:
                return target, name
        except OSError:
            pass
        try:
            os.unlink(target)
        except OSError:
            pass

    return None, (
        "нет подходящего инструмента (%s). Установите gnome-screenshot или grim "
        "или нажмите «Установить средства снятия экрана» в настройках приложения"
        % ", ".join(tried)
    )


def _which(name):
    for folder in os.environ.get("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin").split(os.pathsep):
        candidate = os.path.join(folder, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def shrink_screenshot(path):
    """Уменьшает снимок, чтобы не гонять мегабайты по SSH."""
    smaller = path + ".jpg"
    for cmd in (
        ["convert", path, "-resize", "1400x>", "-quality", "78", smaller],
        ["ffmpeg", "-y", "-loglevel", "error", "-i", path,
         "-vf", "scale='min(1400,iw)':-1", "-q:v", "4", smaller],
    ):
        if not _which(cmd[0]):
            continue
        code, _out, _err = _sh(cmd, timeout=25)
        if code == 0 and os.path.exists(smaller) and os.path.getsize(smaller) > 1000:
            try:
                os.unlink(path)
            except OSError:
                pass
            return smaller, "image/jpeg"
    return path, "image/png"


def lock_user(user):
    """Блокирует экран всех графических сеансов пользователя. Возвращает число сеансов."""
    locked = 0
    for session in user_sessions(user):
        if session.get("locked") == "yes":
            continue
        code, _out, _err = loginctl("lock-session", session["id"])
        if code == 0:
            locked += 1
    return locked


def terminate_user(user):
    code, _out, _err = loginctl("terminate-user", user, timeout=15)
    return code == 0


def notify_user(user, text, urgency="normal"):
    row = pwd_row(user)
    if row is None:
        return False
    env = [
        "DISPLAY=" + user_display(user),
        "XDG_RUNTIME_DIR=/run/user/%d" % row.pw_uid,
        "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/%d/bus" % row.pw_uid,
    ]
    code, _out, _err = _sh(
        ["runuser", "-u", user, "--", "env"] + env +
        ["notify-send", "-u", urgency, "-a", "Родительский контроль", "Родительский контроль", text],
        timeout=8,
    )
    return code == 0


def proc_entries(uid):
    """Все процессы пользователя: pid, cmdline, basename(exe)."""
    result = []
    proc_root = "/proc"
    if not os.path.isdir(proc_root):
        return result
    try:
        names = os.listdir(proc_root)
    except OSError:
        return result
    for name in names:
        if not name.isdigit():
            continue
        pid = int(name)
        try:
            if os.stat("%s/%s" % (proc_root, name)).st_uid != uid:
                continue
            with open("%s/%s/cmdline" % (proc_root, name), "rb") as handle:
                raw = handle.read()
            cmdline = raw.replace(b"\x00", b" ").decode("utf-8", "replace").strip()
            exe = os.path.basename(os.readlink("%s/%s/exe" % (proc_root, name)))
        except OSError:
            continue
        except Exception:  # pragma: no cover
            continue
        result.append({"pid": pid, "cmdline": cmdline, "exe": exe})
    return result


def is_graphical_process(pid):
    try:
        with open("/proc/%d/environ" % pid, "rb") as handle:
            env = handle.read()
    except OSError:
        return False
    return b"DISPLAY=" in env or b"WAYLAND_DISPLAY=" in env


def compile_pattern(pattern):
    try:
        return re.compile(pattern, re.IGNORECASE)
    except re.error:
        return re.compile(re.escape(pattern), re.IGNORECASE)


def kill_blocked(user, apps):
    """Гасит запущенные процессы, попавшие под правила блокировки."""
    row = pwd_row(user)
    if row is None or not apps:
        return []
    rules = []
    for app in apps:
        pattern = (app.get("pattern") or app.get("id") or "").strip()
        if pattern:
            rules.append((app.get("label") or app.get("id") or pattern, compile_pattern(pattern)))
    if not rules:
        return []

    killed = []
    protected = {os.getpid(), os.getppid()}
    for proc in proc_entries(row.pw_uid):
        if proc["pid"] in protected:
            continue
        exe = (proc["exe"] or "").strip()
        base = exe.lower()
        if not exe or base in NEVER_KILL:
            continue
        haystack = (exe + " " + proc["cmdline"]).lower()
        for label, regex in rules:
            if regex.search(haystack):
                try:
                    os.kill(proc["pid"], signal.SIGTERM)
                except OSError:
                    continue
                time.sleep(0.4)
                try:
                    os.kill(proc["pid"], 0)
                except OSError:
                    pass
                else:
                    try:
                        os.kill(proc["pid"], signal.SIGKILL)
                    except OSError:
                        pass
                killed.append({"pid": proc["pid"], "name": exe, "rule": label})
                break
    return killed


def running_apps(user):
    row = pwd_row(user)
    if row is None:
        return []
    found = {}
    for proc in proc_entries(row.pw_uid):
        name = (proc["exe"] or "").strip()
        if not name:
            first = (proc["cmdline"] or "").split(" ")[0]
            name = os.path.basename(first) if first else ""
        if not name:
            continue
        base = name.lower()
        if base in NEVER_KILL or base.startswith("."):
            continue
        if not is_graphical_process(proc["pid"]):
            continue
        key = base
        if key in found:
            continue
        found[key] = {
            "pid": proc["pid"],
            "name": name,
            "cmd": (proc["cmdline"] or "")[:300],
            "pattern": name,
        }
    return sorted(found.values(), key=lambda item: item["name"].lower())[:120]


def kill_app_processes(user, pid):
    """Закрывает приложение целиком — как `kill` в терминале.

    Гасит все процессы пользователя с тем же исполняемым файлом, что у указанного
    pid (у браузеров и игр их обычно несколько). Системные процессы не трогает.
    """
    row = pwd_row(user)
    if row is None:
        return {"ok": False, "error": "на компьютере нет учётной записи «%s»" % user}

    try:
        wanted = int(pid)
    except (TypeError, ValueError):
        return {"ok": False, "error": "pid должен быть числом"}

    entries = proc_entries(row.pw_uid)
    target = None
    for proc in entries:
        if proc["pid"] == wanted:
            target = proc
            break
    if target is None:
        return {"ok": False, "error": "процесс уже не запущен"}

    exe = (target["exe"] or "").strip()
    if not exe:
        return {"ok": False, "error": "не удалось определить программу процесса"}
    if exe.lower() in NEVER_KILL:
        return {"ok": False, "error": "«%s» — системный процесс, его нельзя закрывать" % exe}

    protected = {os.getpid(), os.getppid()}
    victims = [
        proc for proc in entries
        if (proc["exe"] or "").lower() == exe.lower()
        and proc["pid"] > 1
        and proc["pid"] not in protected
    ]
    if not victims:
        return {"ok": False, "error": "процесс уже не запущен"}

    signalled = []
    for proc in victims:
        try:
            os.kill(proc["pid"], signal.SIGTERM)
            signalled.append(proc["pid"])
        except OSError:
            pass

    deadline = time.time() + 2.0
    while time.time() < deadline:
        alive = False
        for pid_value in signalled:
            try:
                os.kill(pid_value, 0)
                alive = True
            except OSError:
                pass
        if not alive:
            break
        time.sleep(0.15)

    for pid_value in signalled:
        try:
            os.kill(pid_value, 0)
        except OSError:
            continue
        try:
            os.kill(pid_value, signal.SIGKILL)
        except OSError:
            pass

    return {"ok": True, "name": exe, "pids": signalled}


# --------------------------------------------------------------------------
# Расписание
# --------------------------------------------------------------------------

def in_schedule(schedule, moment=None):
    if not isinstance(schedule, dict) or not schedule.get("enabled"):
        return True
    moment = moment or now_local()
    days = set(schedule.get("days") or DAYS)
    start = parse_hhmm(schedule.get("from"))
    end = parse_hhmm(schedule.get("to"))
    if start is None or end is None:
        return True
    current = moment.hour * 60 + moment.minute
    today_key = DAYS[moment.weekday()]
    if start < end:
        return today_key in days and start <= current < end
    if start > end:  # интервал через полночь
        previous_key = DAYS[(moment.weekday() - 1) % 7]
        return (today_key in days and current >= start) or (previous_key in days and current < end)
    return today_key in days  # start == end — весь день


# --------------------------------------------------------------------------
# /etc/hosts
# --------------------------------------------------------------------------

def normalize_domain(value):
    text = (value or "").strip().lower()
    text = re.sub(r"^[a-z]+://", "", text)
    text = text.split("/", 1)[0].split("?", 1)[0].split(":", 1)[0]
    if text.startswith("www."):
        text = text[4:]
    if not re.match(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$", text):
        return None
    return text


def read_hosts_text():
    try:
        with open(str(HOSTS_FILE), "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def write_hosts(sites):
    try:
        mode = HOSTS_FILE.stat().st_mode & 0o777
    except OSError:
        mode = 0o644

    kept = []
    skipping = False
    for line in read_hosts_text().splitlines():
        stripped = line.strip()
        if stripped == BEGIN_MARK:
            skipping = True
            continue
        if stripped == END_MARK:
            skipping = False
            continue
        if not skipping:
            kept.append(line)

    if sites:
        kept.append(BEGIN_MARK)
        kept.append("# Управляется приложением Parental Control. Не редактируйте вручную.")
        for domain in sorted(set(sites)):
            kept.append("0.0.0.0 " + domain)
            kept.append("0.0.0.0 www." + domain)
            kept.append("::1 " + domain)
            kept.append("::1 www." + domain)
        kept.append(END_MARK)

    try:
        tmp = HOSTS_FILE.with_suffix(".pctl.tmp")
        with open(str(tmp), "w", encoding="utf-8") as handle:
            handle.write("\n".join(kept).rstrip() + "\n")
        os.chmod(str(tmp), mode)
        os.replace(str(tmp), str(HOSTS_FILE))
    except OSError as exc:
        return False, str(exc)
    flush_dns()
    return True, ""


def flush_dns():
    for cmd in (
        ["resolvectl", "flush-caches"],
        ["systemd-resolve", "--flush-caches"],
        ["nscd", "-i", "hosts"],
        ["pkill", "-HUP", "dnsmasq"],
    ):
        _sh(cmd, timeout=5)


# --------------------------------------------------------------------------
# Представления для JSON
# --------------------------------------------------------------------------

def user_view(name, rec):
    sessions = user_sessions(name)
    active = [s for s in sessions if s.get("state") == "active"] or sessions
    limit = int(rec.get("limit_min", 0)) + int(rec.get("bonus_min", 0))
    used = round(float(rec.get("used_min", 0.0)), 1)
    remaining = round(max(0.0, limit - used), 1)
    schedule = rec.get("schedule") or {}
    return {
        "user": name,
        "enabled": bool(rec.get("enabled", True)),
        "limit_min": int(rec.get("limit_min", 0)),
        "bonus_min": int(rec.get("bonus_min", 0)),
        "limit_total_min": limit,
        "used_min": used,
        "remaining_min": remaining,
        "exhausted": used >= limit,
        "used_date": rec.get("used_date"),
        "schedule": {
            "enabled": bool(schedule.get("enabled")),
            "from": schedule.get("from") or "08:00",
            "to": schedule.get("to") or "21:00",
            "days": list(schedule.get("days") or DAYS),
        },
        "in_schedule": in_schedule(schedule),
        "session_active": bool(active),
        "session_locked": bool(active) and all(s.get("locked") == "yes" for s in active),
        "blocked_apps": [
            {
                "id": app.get("id") or "",
                "pattern": app.get("pattern") or "",
                "label": app.get("label") or app.get("id") or app.get("pattern") or "",
            }
            for app in (rec.get("blocked_apps") or [])
        ],
        "app_limits": [
            {
                "id": item.get("id") or "",
                "pattern": item.get("pattern") or "",
                "label": item.get("label") or item.get("id") or item.get("pattern") or "",
                "limit_min": int(item.get("limit_min", 0)),
                "used_min": round(float(item.get("used_min", 0.0)), 1),
                "remaining_min": round(
                    max(0.0, float(item.get("limit_min", 0)) - float(item.get("used_min", 0.0))), 1
                ),
                "exhausted": float(item.get("used_min", 0.0)) >= float(item.get("limit_min", 0)),
            }
            for item in (rec.get("app_limits") or [])
        ],
        "events": ["%s — %s" % (e.get("ts", ""), e.get("text", "")) for e in (rec.get("events") or [])][-10:],
    }


# --------------------------------------------------------------------------
# Команды
# --------------------------------------------------------------------------

def cmd_status(args):
    if args.user:
        ensure_account(args.user)
    with state_lock():
        state = load_state()
        today = today_str()
        for rec in (state.get("users") or {}).values():
            normalize_user(rec, today)
        target = None
        if args.user:
            target = args.user
            get_or_create_user(state, target)
        elif len(state.get("users") or {}) == 1:
            target = list(state["users"].keys())[0]
        save_state(state)

    snapshot = state
    users = [user_view(name, rec) for name, rec in sorted((snapshot.get("users") or {}).items())]
    payload = {
        "ok": True,
        "version": VERSION,
        "hostname": socket.gethostname(),
        "now": now_local().strftime("%Y-%m-%dT%H:%M:%S"),
        "paused": bool(snapshot.get("paused")),
        "sites": sorted(snapshot.get("sites") or []),
        "system_users": system_users(),
        "users": users,
        "managed_user": target or "",
        "agent_path": "/opt/parental/pctl.py",
    }
    emit(payload)


def cmd_add_time(args):
    minutes = int(clamp(int(args.minutes), 1, 600))

    def apply(state, rec, user):
        rec["bonus_min"] = int(rec.get("bonus_min", 0)) + minutes
        add_event(rec, "Родитель добавил %d мин" % minutes)
        notify_user(user, "Добавлено %d мин (осталось ~%d мин)" % (minutes, max(0, int(rec["limit_min"]) + int(rec["bonus_min"]) - int(float(rec.get("used_min", 0))))))
        return {"minutes": minutes}

    result, rec, user = mutate(args.user, apply)
    emit({"ok": True, "message": "Добавлено %d мин" % minutes, **result, "user": user_view(user, rec)})


def cmd_sub_time(args):
    minutes = int(clamp(int(args.minutes), 1, 600))

    def apply(state, rec, user):
        # Не даём уйти в минус: суммарный лимит не может стать отрицательным.
        limit = int(rec.get("limit_min", 0))
        rec["bonus_min"] = max(-limit, int(rec.get("bonus_min", 0)) - minutes)
        add_event(rec, "Родитель отнял %d мин" % minutes)
        return {"minutes": minutes}

    result, rec, user = mutate(args.user, apply)
    emit({"ok": True, "message": "Отнято %d мин" % minutes, **result, "user": user_view(user, rec)})


def cmd_set_limit(args):
    minutes = int(clamp(int(args.minutes), 0, 1440))

    def apply(state, rec, user):
        rec["limit_min"] = minutes
        add_event(rec, "Дневной лимит: %d мин" % minutes)
        return {}

    _result, rec, user = mutate(args.user, apply)
    emit({"ok": True, "message": "Дневной лимит: %d мин" % minutes, "user": user_view(user, rec)})


def cmd_set_schedule(args):
    start = parse_hhmm(args.start)
    end = parse_hhmm(args.end)
    if start is None or end is None:
        fail("Время должно быть в формате ЧЧ:ММ")
    days = [d for d in (args.days or "").lower().split(",") if d]
    days = [d for d in days if d in DAYS]
    if not days:
        days = list(DAYS)
    enabled = bool(args.enabled)

    def apply(state, rec, user):
        rec["schedule"] = {
            "enabled": enabled,
            "from": hhmm_text(start),
            "to": hhmm_text(end),
            "days": days,
        }
        add_event(rec, "Расписание: %s–%s" % (hhmm_text(start), hhmm_text(end)))
        return {}

    _result, rec, user = mutate(args.user, apply)
    emit({"ok": True, "message": "Расписание сохранено", "user": user_view(user, rec)})


def cmd_set_enabled(args):
    enabled = bool(args.enabled)

    def apply(state, rec, user):
        rec["enabled"] = enabled
        add_event(rec, "Контроль включён" if enabled else "Контроль выключен")
        return {}

    _result, rec, user = mutate(args.user, apply)
    emit({"ok": True, "message": "Готово", "user": user_view(user, rec)})


def cmd_lock(args):
    user = args.user or ""

    def apply(state, rec, target):
        locked = lock_user(target)
        add_event(rec, "Экран заблокирован родителем")
        notify_user(target, "Экран заблокирован родителем", "critical")
        return {"locked_sessions": locked}

    result, rec, target = mutate(user, apply)
    emit({"ok": True, "message": "Экран заблокирован", **result, "user": user_view(target, rec)})


def cmd_logout(args):
    user = args.user or ""

    def apply(state, rec, target):
        done = terminate_user(target)
        add_event(rec, "Сеанс завершён родителем")
        return {"terminated": done}

    result, rec, target = mutate(user, apply)
    message = "Сеанс завершён" if result.get("terminated") else "Активных сеансов не найдено"
    emit({"ok": True, "message": message, **result, "user": user_view(target, rec)})


def cmd_block_app(args):
    pattern = (args.pattern or args.id or "").strip()
    if not pattern:
        fail("Укажите --pattern (имя процесса или часть команды)")
    app_id = slugify(args.id or pattern)
    label = (args.label or pattern).strip()[:80]

    def apply(state, rec, user):
        apps = [a for a in (rec.get("blocked_apps") or []) if a.get("id") != app_id]
        apps.append({"id": app_id, "pattern": pattern, "label": label})
        rec["blocked_apps"] = apps
        add_event(rec, "Заблокировано: %s" % label)
        killed = kill_blocked(user, [{"id": app_id, "pattern": pattern}])
        return {"killed": killed}

    result, rec, user = mutate(args.user, apply)
    emit({"ok": True, "message": "Заблокировано: %s" % label, **result, "user": user_view(user, rec)})


def cmd_unblock_app(args):
    app_id = (args.id or "").strip()

    def apply(state, rec, user):
        before = len(rec.get("blocked_apps") or [])
        rec["blocked_apps"] = [a for a in (rec.get("blocked_apps") or []) if a.get("id") != app_id]
        add_event(rec, "Разблокировано: %s" % app_id)
        return {"removed": before - len(rec["blocked_apps"])}

    result, rec, user = mutate(args.user, apply)
    emit({"ok": True, "message": "Разблокировано", **result, "user": user_view(user, rec)})


def find_app_limit(rec, limit_id):
    for item in rec.get("app_limits") or []:
        if item.get("id") == limit_id:
            return item
    return None


def cmd_set_app_limit(args):
    pattern = (args.pattern or "").strip()
    if not pattern:
        fail("Укажите --pattern (имя процесса или часть команды)")
    minutes = int(clamp(int(args.minutes), 1, 1440))
    limit_id = slugify(args.id or pattern)
    label = (args.label or pattern).strip()[:80]
    today = today_str()

    def apply(state, rec, user):
        previous = find_app_limit(rec, limit_id)
        used = float(previous.get("used_min", 0.0)) if previous else 0.0
        items = [i for i in (rec.get("app_limits") or []) if i.get("id") != limit_id]
        items.append({
            "id": limit_id,
            "pattern": pattern,
            "label": label,
            "limit_min": minutes,
            "used_min": used,
            "used_date": today,
        })
        rec["app_limits"] = items
        add_event(rec, "Лимит для «%s»: %d мин в день" % (label, minutes))
        return {}

    _result, rec, user = mutate(args.user, apply)
    emit({"ok": True, "message": "Лимит: %d мин в день" % minutes, "user": user_view(user, rec)})


def cmd_remove_app_limit(args):
    limit_id = (args.id or "").strip()

    def apply(state, rec, user):
        before = len(rec.get("app_limits") or [])
        rec["app_limits"] = [i for i in (rec.get("app_limits") or []) if i.get("id") != limit_id]
        add_event(rec, "Снят лимит: %s" % limit_id)
        return {"removed": before - len(rec["app_limits"])}

    result, rec, user = mutate(args.user, apply)
    emit({"ok": True, "message": "Лимит снят", **result, "user": user_view(user, rec)})


def cmd_reset_app_limit(args):
    limit_id = (args.id or "").strip()

    def apply(state, rec, user):
        item = find_app_limit(rec, limit_id)
        if item is None:
            fail("Нет такого лимита: %s" % limit_id, error_code=404)
        item["used_min"] = 0.0
        item["used_date"] = today_str()
        add_event(rec, "Счётчик «%s» сброшен" % (item.get("label") or limit_id))
        return {}

    _result, rec, user = mutate(args.user, apply)
    emit({"ok": True, "message": "Счётчик сброшен", "user": user_view(user, rec)})


def cmd_running_apps(args):
    if not args.user:
        fail("Укажите --user")
    if pwd_row(args.user) is None:
        fail("Нет такой учётной записи: %s" % args.user, error_code=404)
    emit({"ok": True, "user": args.user, "apps": running_apps(args.user)})


def cmd_kill_app(args):
    if not args.user:
        fail("Укажите --user")
    result = kill_app_processes(args.user, args.pid)
    if not result.get("ok"):
        fail(result.get("error") or "не удалось закрыть приложение", error_code=404)

    with state_lock():
        state = load_state()
        rec, _created = get_or_create_user(state, args.user)
        normalize_user(rec)
        add_event(rec, "Закрыто приложение: %s" % result["name"])
        save_state(state)

    emit({
        "ok": True,
        "message": "Приложение закрыто",
        "name": result["name"],
        "pids": result["pids"],
    })


def cmd_screenshot(args):
    if not args.user:
        fail("Укажите --user")
    path, how = capture_screen(args.user)
    if not path:
        fail("Не удалось снять экран: %s" % how, error_code=502)

    final, mime = shrink_screenshot(path)
    payload = b""
    try:
        with open(final, "rb") as handle:
            payload = handle.read()
    except OSError as exc:
        fail("Не удалось прочитать снимок: %s" % exc, error_code=500)
    finally:
        for item in (path, final):
            try:
                os.unlink(item)
            except OSError:
                pass

    if not payload:
        fail("Снимок экрана получился пустым", error_code=500)

    emit({
        "ok": True,
        "image": base64.b64encode(payload).decode("ascii"),
        "mime": mime,
        "method": how,
        "bytes": len(payload),
        "at": now_local().strftime("%H:%M:%S"),
    })


SCREENSHOT_PACKAGES = ("gnome-screenshot", "grim")


def cmd_install_tools(args):
    """Доустанавливает утилиты, которыми агент снимает экран."""
    log = []
    missing = [name for name in SCREENSHOT_PACKAGES if not _which(name)]
    if not missing:
        emit({
            "ok": True,
            "message": "Средства снятия экрана уже установлены",
            "installed": [],
            "log": "",
        })

    def run(argv, timeout=240):
        code, out, err = _sh(["env", "DEBIAN_FRONTEND=noninteractive", "LC_ALL=C"] + argv, timeout=timeout)
        log.append("$ " + " ".join(argv))
        if out:
            log.append(out[-4000:])
        if err:
            log.append(err[-4000:])
        return code

    if not _which("apt-get"):
        emit({
            "ok": False,
            "error": "на компьютере нет apt-get — установите вручную: " + " ".join(missing),
            "log": "\n".join(log),
        }, 1)

    code = run(["apt-get", "install", "-y", "--no-install-recommends"] + missing)
    if code != 0:
        run(["apt-get", "update"], timeout=300)
        code = run(["apt-get", "install", "-y", "--no-install-recommends"] + missing)
    if code != 0:
        emit({
            "ok": False,
            "error": "apt-get не смог установить пакеты, смотрите журнал",
            "log": "\n".join(log),
        }, 1)

    installed = [name for name in missing if _which(name)]
    emit({
        "ok": True,
        "message": ("Установлено: %s" % ", ".join(installed)) if installed else "Готово",
        "installed": installed,
        "log": "\n".join(log),
    })


def cmd_block_site(args):
    domain = normalize_domain(args.domain)
    if not domain:
        fail("Некорректный домен: %s" % args.domain, error_code=400)
    with state_lock():
        state = load_state()
        sites = state.setdefault("sites", [])
        if domain not in sites:
            sites.append(domain)
            save_state(state)
    ok, error = write_hosts(state.get("sites") or [])
    if not ok:
        fail("Не удалось обновить /etc/hosts: %s" % error, error_code=500)
    emit({"ok": True, "message": "Сайт заблокирован: %s" % domain, "sites": sorted(state.get("sites") or [])})


def cmd_unblock_site(args):
    domain = normalize_domain(args.domain) or (args.domain or "").strip().lower()
    with state_lock():
        state = load_state()
        sites = [s for s in (state.get("sites") or []) if s != domain]
        state["sites"] = sites
        save_state(state)
    ok, error = write_hosts(sites)
    if not ok:
        fail("Не удалось обновить /etc/hosts: %s" % error, error_code=500)
    emit({"ok": True, "message": "Сайт разблокирован", "sites": sorted(sites)})


def cmd_power(args):
    action = (args.action or "").strip().lower()
    if action not in ("shutdown", "reboot"):
        fail("action должен быть shutdown или reboot", error_code=400)
    command = "poweroff" if action == "shutdown" else "reboot"
    code, out, err = _sh(["systemctl", "--no-block", command], timeout=20)
    if code != 0:
        fail("Не удалось выполнить %s: %s" % (command, err or out), error_code=502)
    emit({"ok": True, "message": "Компьютер выключается" if action == "shutdown" else "Компьютер перезагружается"})


def _check_binary(name):
    path = None
    for folder in os.environ.get("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin").split(os.pathsep):
        candidate = os.path.join(folder, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            path = candidate
            break
    if path is None:
        return False, "не найден в PATH"
    return True, path


def cmd_selftest(args):
    checks = []

    def add(name, critical, fn):
        try:
            ok, detail = fn()
        except Exception as exc:  # pragma: no cover
            ok, detail = False, str(exc)
        checks.append({"name": name, "ok": bool(ok), "critical": critical, "detail": detail})

    def check_root():
        if DEV_MODE:
            return True, "режим разработки (PCTL_STATE_DIR)"
        if not hasattr(os, "geteuid"):
            return False, "не POSIX"
        return os.geteuid() == 0, "euid=%s" % getattr(os, "geteuid", lambda: "?")()

    def check_state():
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        probe = STATE_DIR / ".probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True, str(STATE_DIR)

    def check_hosts():
        if not HOSTS_FILE.exists():
            return False, "%s не найден" % HOSTS_FILE
        return os.access(str(HOSTS_FILE), os.W_OK), str(HOSTS_FILE)

    def check_service():
        if DEV_MODE:
            return True, "пропущено в режиме разработки"
        code, out, _err = _sh(["systemctl", "is-active", "parental-agent"], timeout=5)
        return code == 0 and out == "active", out or "не запущен"

    def check_loginctl():
        code, out, _err = _sh(["loginctl", "--version"], timeout=5)
        return code == 0, out or "нет loginctl"

    add("root", True, check_root)
    add("python", True, lambda: (True, sys.version.split()[0]))
    add("state-dir", True, check_state)
    add("hosts", True, check_hosts)
    add("loginctl", True, check_loginctl)
    add("systemctl", False, lambda: _check_binary("systemctl"))
    add("notify-send", False, lambda: _check_binary("notify-send"))
    add("service", False, check_service)

    critical_ok = all(c["ok"] for c in checks if c["critical"])
    emit({
        "ok": critical_ok,
        "version": VERSION,
        "hostname": socket.gethostname(),
        "checks": checks,
        "agent_path": "/opt/parental/pctl.py",
    })


def cmd_version(args):
    emit({"ok": True, "version": VERSION, "hostname": socket.gethostname(), "python": sys.version.split()[0]})


# --------------------------------------------------------------------------
# Демон
# --------------------------------------------------------------------------

def tick(interval):
    with state_lock():
        state = load_state()
        if state.get("paused"):
            return
        today = today_str()
        defaults = state.get("defaults") or {}
        term_after = float(defaults.get("term_after_min", 5))
        changed = False

        for name, rec in (state.get("users") or {}).items():
            if not rec.get("enabled", True):
                continue
            if normalize_user(rec, today):
                changed = True

            sessions = user_sessions(name)
            limit = float(rec.get("limit_min", 0)) + float(rec.get("bonus_min", 0))
            used = float(rec.get("used_min", 0.0))
            overtime = used - limit

            if sessions and in_schedule(rec.get("schedule") or {}):
                unlocked = [s for s in sessions if s.get("locked") != "yes"]
                if overtime < 0 and unlocked:
                    rec["used_min"] = round(used + interval / 60.0, 3)
                    changed = True
                    used = rec["used_min"]
                    overtime = used - limit

            if not sessions:
                # Сеансов нет — при следующем входе снова даём льготное время.
                if rec.pop("overtime_since", None) is not None:
                    changed = True
            elif overtime < 0:
                if rec.pop("overtime_since", None) is not None:
                    changed = True

            if sessions and overtime >= 0:
                if lock_user(name):
                    add_event(rec, "Лимит времени исчерпан — экран заблокирован")
                    notify_user(name, "Время на сегодня закончилось", "critical")
                    changed = True
                since = rec.get("overtime_since")
                if not since:
                    rec["overtime_since"] = time.time()
                    changed = True
                elif time.time() - float(since) >= term_after * 60:
                    last = float(rec.get("terminated_at") or 0)
                    if time.time() - last > 600 and terminate_user(name):
                        rec["terminated_at"] = time.time()
                        rec.pop("overtime_since", None)
                        add_event(rec, "Сеанс завершён: лимит времени исчерпан")
                        changed = True

            if sessions and not in_schedule(rec.get("schedule") or {}):
                if lock_user(name):
                    add_event(rec, "Вне разрешённого времени — экран заблокирован")
                    changed = True

            blocked = rec.get("blocked_apps") or []
            if blocked:
                killed = kill_blocked(name, blocked)
                if killed:
                    names = ", ".join(sorted({str(k.get("name")) for k in killed}))
                    add_event(rec, "Остановлено приложение: %s" % names, dedupe_seconds=60)
                    changed = True

            limits = rec.get("app_limits") or []
            if limits and sessions:
                row = pwd_row(name)
                entries = proc_entries(row.pw_uid) if row is not None else []
                counting = in_schedule(rec.get("schedule") or {}) and any(
                    s.get("locked") != "yes" for s in sessions
                )
                for item in limits:
                    regex = compile_pattern(item.get("pattern") or "")
                    running_now = [
                        proc for proc in entries
                        if regex.search(((proc["exe"] or "") + " " + (proc["cmdline"] or "")).lower())
                    ]
                    if not running_now:
                        continue
                    limit = float(item.get("limit_min", 0))
                    used = float(item.get("used_min", 0.0))
                    if counting and used < limit:
                        used = round(used + interval / 60.0, 3)
                        item["used_min"] = used
                        changed = True
                    if used >= limit:
                        killed = kill_blocked(name, [{
                            "id": item.get("id") or "",
                            "pattern": item.get("pattern") or "",
                            "label": item.get("label") or item.get("id") or "",
                        }])
                        if killed:
                            add_event(
                                rec,
                                "Лимит «%s» исчерпан — приложение закрыто"
                                % (item.get("label") or item.get("id") or ""),
                                dedupe_seconds=300,
                            )
                            changed = True

        if changed:
            save_state(state)


def cmd_daemon(args):
    if not DEV_MODE and (pwd is None or os.geteuid() != 0):
        fail("Демон нужно запускать от root", error_code=403)
    interval = int(clamp(int(args.interval or 20), 5, 300))
    sys.stderr.write("pctl daemon: интервал %d с, состояние %s\n" % (interval, STATE_DIR))
    sys.stderr.flush()
    while True:
        started = time.time()
        try:
            tick(interval)
        except KeyboardInterrupt:
            return 0
        except Exception as exc:  # pragma: no cover
            sys.stderr.write("pctl daemon: ошибка: %s\n" % exc)
            traceback.print_exc(file=sys.stderr)
            sys.stderr.flush()
        elapsed = time.time() - started
        time.sleep(max(1.0, interval - elapsed))


# --------------------------------------------------------------------------
# ping / batch / доступ по SSH-ключу (для HD-PCU)
# --------------------------------------------------------------------------

def cmd_ping(args):
    """Быстрая проверка связи: без чтения состояния и системных вызовов."""
    emit({"ok": True, "service": "pctl", "version": VERSION, "hostname": socket.gethostname()})


BATCH_FORBIDDEN = {"batch", "daemon"}


def _run_inner(raw_cmd: str) -> dict:
    """Выполняет одну команду внутри batch, перехватывая её JSON-вывод."""
    global ENVELOPE, AUDIT_ENABLED, AUDIT_COMMAND, AUDIT_ARGV
    item = {"command": raw_cmd, "ok": False, "data": None, "error": None, "code": None}
    try:
        tokens = shlex.split(raw_cmd)
    except ValueError:
        item.update({"error": "не удалось разобрать команду", "code": 400})
        return item
    if not tokens:
        item.update({"error": "пустая команда", "code": 400})
        return item
    if tokens[0] in BATCH_FORBIDDEN:
        item.update({"error": "команда %s запрещена внутри batch" % tokens[0], "code": 400})
        return item

    saved = (ENVELOPE, AUDIT_ENABLED, AUDIT_COMMAND, AUDIT_ARGV)
    out = io.StringIO()
    err = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                main(["--envelope"] + tokens)
            except SystemExit:
                pass
    finally:
        ENVELOPE, AUDIT_ENABLED, AUDIT_COMMAND, AUDIT_ARGV = saved

    text = out.getvalue().strip()
    payload = None
    if text.startswith("{"):
        try:
            payload = json.loads(text)
        except ValueError:
            payload = None
    if isinstance(payload, dict) and "ok" in payload:
        item.update({
            "ok": bool(payload.get("ok")),
            "data": payload.get("data"),
            "error": payload.get("error"),
            "code": payload.get("code"),
        })
        return item
    reason = (err.getvalue() or text or "нет ответа").strip()
    if "error:" in reason:
        reason = reason.split("error:", 1)[1].strip()
    reason = reason.splitlines()[0] if reason else "нет ответа"
    if "(choose from" in reason:
        reason = reason.split("(choose from", 1)[0].strip()
    item.update({"error": reason[:200], "code": 400})
    return item


def cmd_batch(args):
    commands = []
    if args.stdin or not args.commands:
        if not args.stdin and sys.stdin.isatty():
            fail("Укажите --commands или передайте команды в stdin", error_code=400)
        raw = sys.stdin.read()
        if raw.strip():
            try:
                data = json.loads(raw)
                if isinstance(data, list):
                    commands = [str(item) for item in data]
                elif isinstance(data, str):
                    commands = [data]
            except ValueError:
                commands = [line.strip() for line in raw.splitlines() if line.strip()]
    else:
        commands = [part.strip() for part in args.commands.split(",") if part.strip()]

    if not commands:
        fail("Нет команд для выполнения", error_code=400)
    if len(commands) > 50:
        fail("Слишком много команд в batch (максимум 50)", error_code=400)
    emit({"ok": True, "results": [_run_inner(cmd) for cmd in commands]})


SSH_KEY_TYPES = (
    "ssh-ed25519",
    "ssh-rsa",
    "ecdsa-sha2-nistp256",
    "ecdsa-sha2-nistp384",
    "ecdsa-sha2-nistp521",
)


def _key_fingerprint(blob_b64: str) -> str:
    try:
        raw = base64.b64decode(blob_b64.encode("ascii"), validate=True)
    except Exception:
        return ""
    return "SHA256:" + base64.b64encode(hashlib.sha256(raw).digest()).decode("ascii").rstrip("=")


def _pubkey_auth_mode() -> str:
    code, out, _err = _sh(["sshd", "-T"], timeout=10)
    if code != 0:
        return "unknown"
    for line in out.splitlines():
        if line.lower().startswith("pubkeyauthentication "):
            return line.split()[-1].strip().lower()
    return "unknown"


def cmd_setup_access(args):
    """SSH-доступ по ключу: пользователь, authorized_keys и sudoers только на pctl."""
    user = (args.user or "").strip()
    if not re.match(r"^[a-z_][a-z0-9_-]{0,31}$", user):
        fail("Некорректное имя пользователя: %s" % user, error_code=400)
    parts = (args.key or "").strip().split()
    if len(parts) < 2 or parts[0] not in SSH_KEY_TYPES:
        fail("Ожидается публичный ключ вида «ssh-ed25519 AAAA... [комментарий]»", error_code=400)
    key_type, key_blob = parts[0], parts[1]
    key_comment = " ".join(parts[2:])
    fingerprint = _key_fingerprint(key_blob)
    if not fingerprint:
        fail("Публичный ключ повреждён (не base64)", error_code=400)
    from_addr = (getattr(args, "from_addr", "") or "").strip()
    if from_addr and not re.match(r"^[0-9A-Za-z.:,\-/ ]+$", from_addr):
        fail("Некорректный адрес в --from", error_code=400)
    if pwd is None or not hasattr(os, "geteuid") or os.geteuid() != 0:
        fail("Нужны права root: запустите через sudo", error_code=403)

    created_user = False
    row = pwd_row(user)
    if row is None:
        code, out, err = _sh(["useradd", "-m", "-s", "/bin/bash", user], timeout=30)
        if code != 0:
            fail(
                "Не удалось создать пользователя %s: %s" % (user, (err or out).strip()[:200]),
                error_code=500,
            )
        created_user = True
        row = pwd_row(user)
        if row is None:
            fail("Пользователь создан, но не найден: %s" % user, error_code=500)

    home = Path(row.pw_dir)
    ssh_dir = home / ".ssh"
    try:
        ssh_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(ssh_dir, 0o700)
        os.chown(ssh_dir, row.pw_uid, row.pw_gid)
    except OSError as exc:
        fail("Не удалось подготовить %s: %s" % (ssh_dir, exc), error_code=500)

    auth_file = ssh_dir / "authorized_keys"
    try:
        existing = auth_file.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        existing = ""
    except OSError as exc:
        fail("Не удалось прочитать %s: %s" % (auth_file, exc), error_code=500)

    prefix = 'from="%s"' % from_addr if from_addr else ""
    key_line = " ".join(part for part in (prefix, key_type, key_blob, key_comment) if part)
    already = any(key_blob in line for line in existing.splitlines())
    added = False
    if not already:
        content = existing
        if content and not content.endswith("\n"):
            content += "\n"
        content += key_line + "\n"
        try:
            auth_file.write_text(content, encoding="utf-8")
            os.chmod(auth_file, 0o600)
            os.chown(auth_file, row.pw_uid, row.pw_gid)
        except OSError as exc:
            fail("Не удалось записать authorized_keys: %s" % exc, error_code=500)
        added = True

    sudoers_written = False
    sudoers_path = Path("/etc/sudoers.d/parental-plugin")
    if not getattr(args, "no_sudoers", False):
        allowed = []
        for candidate in (
            "/opt/parental/pctl.py",
            "/opt/parental/pctl",
            "/usr/local/bin/pctl",
            str(Path(__file__).resolve()),
        ):
            if candidate not in allowed:
                allowed.append(candidate)
        content = (
            "# HD-PCU: удалённое управление parental-agent (только pctl)\n"
            "%s ALL=(root) NOPASSWD: %s\n" % (user, ", ".join(allowed))
        )
        # Временный файл — в том же каталоге, что и цель: os.replace атомарен
        # только в пределах одной ФС, а /tmp и /etc часто на разных ФС (EXDEV).
        try:
            sudoers_path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(
                prefix=".parental-plugin-", suffix=".tmp", dir=str(sudoers_path.parent)
            )
        except OSError as exc:
            fail("Не удалось подготовить %s: %s" % (sudoers_path, exc), error_code=500)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
            code, out, err = _sh(["visudo", "-cf", tmp_name], timeout=10)
            if code != 0:
                fail(
                    "Проверка sudoers не прошла: %s" % (err or out).strip()[:200],
                    error_code=500,
                )
            os.chmod(tmp_name, 0o440)
            os.replace(tmp_name, str(sudoers_path))
            sudoers_written = True
        except OSError as exc:
            fail("Не удалось записать %s: %s" % (sudoers_path, exc), error_code=500)
        finally:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass

    emit({
        "ok": True,
        "message": "Доступ по ключу настроен" if added else "Ключ уже был установлен",
        "user": user,
        "created_user": created_user,
        "key_added": added,
        "key_fingerprint": fingerprint,
        "authorized_keys": str(auth_file),
        "sudoers": str(sudoers_path) if sudoers_written else None,
        "sudoers_skipped": bool(getattr(args, "no_sudoers", False)),
        "pubkey_authentication": _pubkey_auth_mode(),
    })


# --------------------------------------------------------------------------
# Разбор аргументов
# --------------------------------------------------------------------------

def build_parser():
    parser = argparse.ArgumentParser(
        prog="pctl",
        description="Агент родительского контроля для Ubuntu. Все команды печатают JSON.",
    )
    parser.add_argument("--state-dir", help=argparse.SUPPRESS)
    parser.add_argument("--version", action="version", version="pctl " + VERSION)
    parser.add_argument(
        "--envelope",
        action="store_true",
        help="обернуть ответ в {ok, data, error, code} (для HD-PCU; Android читает обычный формат)",
    )
    parser.add_argument(
        "--audit-log",
        action="store_true",
        help="писать вызовы в аудит-лог (путь: PCTL_AUDIT_LOG, иначе /var/log/parental/audit.log)",
    )
    sub = parser.add_subparsers(dest="command", metavar="КОМАНДА")

    item = sub.add_parser("status", help="текущее состояние")
    item.add_argument("--user")
    item.set_defaults(func=cmd_status)

    item = sub.add_parser("add-time", help="добавить время на сегодня")
    item.add_argument("--minutes", type=int, required=True)
    item.add_argument("--user")
    item.set_defaults(func=cmd_add_time)

    item = sub.add_parser("sub-time", help="отнять время на сегодня")
    item.add_argument("--minutes", type=int, required=True)
    item.add_argument("--user")
    item.set_defaults(func=cmd_sub_time)

    item = sub.add_parser("set-limit", help="дневной лимит в минутах")
    item.add_argument("--minutes", type=int, required=True)
    item.add_argument("--user")
    item.set_defaults(func=cmd_set_limit)

    item = sub.add_parser("set-schedule", help="разрешённые часы")
    item.add_argument("--start", default="08:00")
    item.add_argument("--end", default="21:00")
    item.add_argument("--days", default=",".join(DAYS))
    item.add_argument("--enabled", type=int, default=1)
    item.add_argument("--user")
    item.set_defaults(func=cmd_set_schedule)

    item = sub.add_parser("set-enabled", help="включить/выключить контроль для пользователя")
    item.add_argument("--enabled", type=int, required=True)
    item.add_argument("--user")
    item.set_defaults(func=cmd_set_enabled)

    item = sub.add_parser("lock", help="заблокировать экран")
    item.add_argument("--user")
    item.set_defaults(func=cmd_lock)

    item = sub.add_parser("logout", help="завершить сеанс")
    item.add_argument("--user")
    item.set_defaults(func=cmd_logout)

    item = sub.add_parser("block-app", help="заблокировать приложение")
    item.add_argument("--id", default="")
    item.add_argument("--pattern", default="")
    item.add_argument("--label", default="")
    item.add_argument("--user")
    item.set_defaults(func=cmd_block_app)

    item = sub.add_parser("unblock-app", help="снять блокировку приложения")
    item.add_argument("--id", required=True)
    item.add_argument("--user")
    item.set_defaults(func=cmd_unblock_app)

    item = sub.add_parser("set-app-limit", help="лимит времени на приложение")
    item.add_argument("--pattern", default="")
    item.add_argument("--minutes", type=int, required=True)
    item.add_argument("--label", default="")
    item.add_argument("--id", default="")
    item.add_argument("--user")
    item.set_defaults(func=cmd_set_app_limit)

    item = sub.add_parser("remove-app-limit", help="снять лимит времени с приложения")
    item.add_argument("--id", required=True)
    item.add_argument("--user")
    item.set_defaults(func=cmd_remove_app_limit)

    item = sub.add_parser("reset-app-limit", help="сбросить израсходованное время приложения")
    item.add_argument("--id", required=True)
    item.add_argument("--user")
    item.set_defaults(func=cmd_reset_app_limit)

    item = sub.add_parser("running-apps", help="запущенные графические приложения")
    item.add_argument("--user", required=True)
    item.set_defaults(func=cmd_running_apps)

    item = sub.add_parser("kill-app", help="закрыть запущенное приложение (kill)")
    item.add_argument("--pid", required=True)
    item.add_argument("--user", required=True)
    item.set_defaults(func=cmd_kill_app)

    item = sub.add_parser("screenshot", help="снимок экрана пользователя")
    item.add_argument("--user", required=True)
    item.set_defaults(func=cmd_screenshot)

    item = sub.add_parser("install-tools", help="доустановить средства снятия экрана")
    item.set_defaults(func=cmd_install_tools)

    item = sub.add_parser("block-site", help="заблокировать сайт")
    item.add_argument("--domain", required=True)
    item.set_defaults(func=cmd_block_site)

    item = sub.add_parser("unblock-site", help="разблокировать сайт")
    item.add_argument("--domain", required=True)
    item.set_defaults(func=cmd_unblock_site)

    item = sub.add_parser("power", help="выключить или перезагрузить")
    item.add_argument("--action", required=True)
    item.set_defaults(func=cmd_power)

    item = sub.add_parser("selftest", help="самопроверка агента")
    item.set_defaults(func=cmd_selftest)

    item = sub.add_parser("version", help="версия")
    item.set_defaults(func=cmd_version)

    item = sub.add_parser("ping", help="быстрая проверка связи")
    item.set_defaults(func=cmd_ping)

    item = sub.add_parser("batch", help="выполнить несколько команд за один вызов")
    item.add_argument(
        "--commands",
        default="",
        help='команды через запятую, например "status,running-apps --user kid"',
    )
    item.add_argument("--stdin", action="store_true", help="читать JSON-массив команд из stdin")
    item.set_defaults(func=cmd_batch)

    item = sub.add_parser("setup-access", help="SSH-доступ по ключу: authorized_keys и sudoers только на pctl")
    item.add_argument("--user", required=True)
    item.add_argument("--key", required=True, help="публичный ключ: ssh-ed25519 AAAA... [комментарий]")
    item.add_argument("--from", dest="from_addr", default="", help="ограничить адрес в authorized_keys (from=)")
    item.add_argument("--no-sudoers", action="store_true", help="не трогать sudoers")
    item.set_defaults(func=cmd_setup_access)

    item = sub.add_parser("daemon", help="цикл контроля (systemd)")
    item.add_argument("--interval", type=int, default=20)
    item.set_defaults(func=cmd_daemon)

    return parser


def main(argv=None):
    global ENVELOPE, AUDIT_ENABLED, AUDIT_COMMAND, AUDIT_ARGV
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = build_parser()
    raw_argv = list(sys.argv[1:]) if argv is None else list(argv)
    args = parser.parse_args(argv)
    ENVELOPE = bool(getattr(args, "envelope", False))
    AUDIT_ENABLED = bool(getattr(args, "audit_log", False))
    AUDIT_COMMAND = getattr(args, "command", "") or ""
    AUDIT_ARGV = raw_argv
    if getattr(args, "state_dir", None):
        configure_paths(args.state_dir)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2

    if args.command != "daemon":
        if not DEV_MODE and pwd is not None and hasattr(os, "geteuid") and os.geteuid() != 0:
            fail("pctl нужно запускать через sudo (нужны права root)", error_code=403)

    try:
        args.func(args)
    except SystemExit:
        raise
    except Exception as exc:  # pragma: no cover
        traceback.print_exc(file=sys.stderr)
        fail("Внутренняя ошибка: %s" % exc, error_code=500)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
