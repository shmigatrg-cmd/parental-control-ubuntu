# Протокол между приложением и агентом

Приложение не содержит своей логики контроля: оно только подключается по SSH и запускает
`/opt/parental/pctl.py` с аргументами. Каждая команда печатает **один JSON-объект** в stdout
и завершается кодом `0` (успех) или `1` (ошибка).

> Начиная с 1.6.0 есть ещё конверт `--envelope` и команды `ping`, `batch`,
> `setup-access` для плагина HD-PCU — их контракт в [API.md](API.md). Формат
> ниже не меняется: его, как и раньше, читает Android-приложение (в ошибках
> лишь добавилось поле `code`).

## Как вызывается команда

```
LANG=C.UTF-8 LC_ALL=C.UTF-8 sudo -n /opt/parental/pctl.py status --user kid
```

- если в настройках указан пароль `sudo`, вместо `-n` используется `sudo -S -p ''`,
  а пароль пишется в stdin канала SSH (в командной строке он не появляется);
- все аргументы экранируются по правилам POSIX sh (`'...'` с заменой `'` на `'\''`);
- ошибки sudo (`a password is required`, `incorrect password attempt`) распознаются по stderr
  и превращаются в отдельный тип ошибки в приложении.

## Успешный ответ

Всегда содержит `"ok": true`. Команды, меняющие состояние, добавляют `"message"`
и свежий снимок `"user"` (тот же формат, что элементы `users` в `status`).

```json
{"ok": true, "message": "Добавлено 15 мин", "minutes": 15, "user": { ... }}
```

## Ошибка

```json
{"ok": false, "error": "На компьютере нет учётной записи «kidd»", "version": "1.0.0"}
```

Код выхода — `1`.

## `status`

```json
{
  "ok": true,
  "version": "1.0.0",
  "hostname": "ubuntu-pc",
  "now": "2026-12-01T20:20:00",
  "paused": false,
  "sites": ["youtube.com"],
  "system_users": ["kid", "parent"],
  "users": [
    {
      "user": "kid",
      "enabled": true,
      "limit_min": 120,
      "bonus_min": 15,
      "limit_total_min": 135,
      "used_min": 43.5,
      "remaining_min": 91.5,
      "exhausted": false,
      "used_date": "2026-12-01",
      "schedule": {"enabled": true, "from": "08:00", "to": "21:00", "days": ["mon", "tue"]},
      "in_schedule": true,
      "session_active": true,
      "session_locked": false,
      "blocked_apps": [{"id": "steam", "pattern": "steam", "label": "Steam"}],
      "app_limits": [
        {"id": "minecraft", "pattern": "minecraft", "label": "Minecraft",
         "limit_min": 45, "used_min": 12.5, "remaining_min": 32.5, "exhausted": false}
      ],
      "events": ["01.12 20:10 — Родитель добавил 15 мин"]
    }
  ],
  "managed_user": "kid",
  "agent_path": "/opt/parental/pctl.py"
}
```

`status` без `--user` не создаёт записей и возвращает только уже управляемых пользователей —
так приложение получает `system_users` для выбора учётной записи.

`status --user ИМЯ` заводит запись при первом обращении (лимит по умолчанию — 120 минут)
и проверяет, что такая учётная запись существует в системе.

## Команды

| Команда | Аргументы | Что делает |
|---|---|---|
| `status` | `[--user]` | снимок состояния |
| `add-time` | `--minutes N [--user]` | `bonus_min += N` |
| `sub-time` | `--minutes N [--user]` | `bonus_min -= N` (суммарный лимит не ниже 0) |
| `set-limit` | `--minutes N [--user]` | дневной лимит, 0…1440 |
| `set-schedule` | `--start ЧЧ:ММ --end ЧЧ:ММ --days mon,tue --enabled 0/1 [--user]` | расписание |
| `set-enabled` | `--enabled 0/1 [--user]` | включить/выключить контроль |
| `lock` | `[--user]` | `loginctl lock-session` для всех графических сеансов |
| `logout` | `[--user]` | `loginctl terminate-user` |
| `block-app` | `--id ID --pattern REGEX [--label] [--user]` | правило блокировки + сразу гасит совпадения |
| `unblock-app` | `--id ID [--user]` | удалить правило |
| `running-apps` | `--user` | графические процессы пользователя |
| `kill-app` | `--pid N --user` | закрыть приложение: завершает все процессы этой программы |
| `screenshot` | `--user` | снимок экрана компьютера в base64 |
| `install-tools` | — | доустановить `gnome-screenshot` и `grim` через apt |
| `set-app-limit` | `--pattern P --minutes N [--label] [--user]` | лимит времени в день на приложение |
| `remove-app-limit` | `--id ID [--user]` | снять лимит |
| `reset-app-limit` | `--id ID [--user]` | обнулить израсходованное сегодня |
| `block-site` | `--domain D` | добавить домен в `/etc/hosts` |
| `unblock-site` | `--domain D` | убрать домен |
| `power` | `--action shutdown\|reboot` | выключение/перезагрузка |
| `selftest` | — | проверки окружения |
| `version` | — | версия агента |
| `daemon` | `--interval 20` | цикл контроля (запускается systemd) |

`--pattern` — регулярное выражение (регистронезависимое) по строке
`<имя файла программы> <командная строка>`. Некорректное выражение трактуется как подстрока.

## `running-apps`

```json
{"ok": true, "user": "kid", "apps": [
  {"pid": 4242, "name": "firefox", "cmd": "/usr/lib/firefox/firefox -P default", "pattern": "firefox"}
]}
```

## `kill-app`

Аналог `kill` из терминала, но безопаснее: закрывает **все** процессы указанной программы
у этого пользователя (у браузеров и игр их обычно несколько). Системные процессы
из списка `NEVER_KILL` (рабочий стол, dbus, порталы, gvfs) не трогает и отвечает ошибкой.

```json
{"ok": true, "message": "Приложение закрыто", "name": "firefox", "pids": [4242, 4243, 4251]}
```

Сначала посылается `SIGTERM`, через 2 секунды выжившим — `SIGKILL`. Если процесса уже нет —
`{"ok": false, "error": "процесс уже не запущен"}`.

## Лимит времени на приложение

`app_limits` в записи пользователя — список правил вида
`{id, pattern, label, limit_min, used_min, used_date}`.

Демон каждые 20 секунд:

1. ищет процессы пользователя, попавшие под `pattern`;
2. если программа запущена, экран не заблокирован и сейчас разрешённые часы —
   добавляет к `used_min` прошедший интервал;
3. когда `used_min >= limit_min` — закрывает программу тем же механизмом, что `kill-app`,
   и продолжает закрывать её при каждом запуске до следующего дня.

В полночь `used_min` обнуляется вместе с общим счётчиком. Снять лимит —
`remove-app-limit`, обнулить счётчик вручную — `reset-app-limit`.

## `screenshot`

Снимок экрана пользователя. Агент подставляет окружение сеанса (`DISPLAY`,
`WAYLAND_DISPLAY`, `DBUS_SESSION_BUS_ADDRESS`) и пробует способы по очереди:

1. **портал рабочего стола** `org.freedesktop.portal.Screenshot` (через `xdg-desktop-portal`,
   скрипт на Python + Gio выполняется от имени пользователя) — основной путь для
   GNOME 45+ на Wayland, где `org.gnome.Shell.Screenshot` закрыт для сторонних вызовов;
2. D-Bus интерфейс GNOME Shell `/org/gnome/Shell/Screenshot` — новый и старый формат
   сигнатуры `Screenshot(include_cursor, flash, filename)` / `(filename, include_cursor)`;
3. `gnome-screenshot`, `grim`, `spectacle`, `xfce4-screenshooter`, `scrot`, `import`.

Снимок из портала сохраняется в `~/Изображения` (или `~/Pictures`), агент копирует его
в `/tmp` и удаляет исходный файл. Найденный файл по возможности уменьшается
до 1400 px и пережимается в JPEG (`convert` или `ffmpeg`), чтобы не гонять мегабайты по SSH.

```json
{"ok": true, "image": "<base64>", "mime": "image/png",
 "method": "portal", "bytes": 2623840, "at": "12:05:11"}
```

Если графического сеанса нет или ни один способ не сработал — `ok: false` с причиной.

## `install-tools`

Ставит утилиты, которыми агент делает снимок экрана: `gnome-screenshot` и `grim`
(через `apt-get install -y --no-install-recommends`, при необходимости с `apt-get update`).
Уже установленные пакеты пропускаются.

```json
{"ok": true, "message": "Установлено: gnome-screenshot, grim",
 "installed": ["gnome-screenshot", "grim"], "log": "$ apt-get install -y ...\n..."}
```

При ошибке возвращается `ok: false`, `error` и `log` с выводом apt — он показывается
в приложении.

## `selftest`

```json
{"ok": true, "version": "1.0.0", "hostname": "ubuntu-pc",
 "checks": [
   {"name": "root", "ok": true, "critical": true, "detail": "euid=0"},
   {"name": "hosts", "ok": true, "critical": true, "detail": "/etc/hosts"}
 ]}
```

`ok` равен `true`, если прошли все проверки с `"critical": true`.

## Состояние на диске

`/var/lib/parental/state.json` (права `0600`):

```json
{
  "version": 1,
  "paused": false,
  "sites": ["youtube.com"],
  "defaults": {"limit_min": 120, "poll_sec": 20, "term_after_min": 5},
  "users": {
    "kid": {
      "enabled": true, "limit_min": 120, "bonus_min": 0, "used_min": 0.0,
      "used_date": "2026-12-01",
      "schedule": {"enabled": false, "from": "08:00", "to": "21:00", "days": ["mon"]},
      "blocked_apps": [], "events": []
    }
  }
}
```

Доступ к файлу — только через `pctl` под блокировкой (`fcntl.flock`), поэтому параллельные
вызовы из приложения и из демона не теряют данные.
