# JSON-API агента pctl

Контракт для плагина **HD-PCU** (и любых других HTTP/SSH- Обёрток над `pctl`).
Введён в версии агента **1.6.0**. Android-приложение продолжает читать прежний
плоский формат — см. [PROTOCOL.md](PROTOCOL.md); там же описаны поля `data`
для каждой команды.

## Как вызывать

```
sudo pctl --envelope <команда> [аргументы]
```

`--envelope` — глобальный флаг, ставится **до** имени команды. Рядом можно
указать `--audit-log`:

```
sudo pctl --audit-log --envelope status --user kid
```

Каждая команда печатает в stdout **ровно один JSON-объект** (UTF-8, одна строка)
и завершается с кодом:

| Код выхода | Значение |
|---|---|
| `0` | успех |
| `1` | ошибка (в stdout — JSON с `"ok": false`) |
| `2` | ошибка разбора аргументов (`argparse`; stdout может быть пуст, текст в stderr) |

## Конверт ответа

Успех:

```json
{"ok": true, "data": {"version": "1.6.0", "hostname": "laptop"}, "error": null, "code": null}
```

Ошибка:

```json
{"ok": false, "data": null, "error": "Нет такой учётной записи: kid", "code": 404}
```

- `ok` — булево;
- `data` — результат команды (у ошибки всегда `null`);
- `error` — текст ошибки (у успеха `null`);
- `code` — семантический код ошибки (у успеха `null`).

Состав `data` для конкретных команд — в [PROTOCOL.md](PROTOCOL.md)
(это те же поля, что раньше были на верхнем уровне плоского ответа).

### Коды ошибок (`code`)

| `code` | Значение | Примеры |
|---|---|---|
| `400` | неверный запрос | плохой формат времени, неизвестный домен, не передан `--user` |
| `403` | запрещено | нет прав root, защищённый процесс, запрещённая операция |
| `404` | не найдено | нет учётной записи, нет такого лимита/приложения |
| `500` | внутренняя ошибка | не удалось записать состояние/`/etc/hosts`/снимок |
| `502` | внешняя среда недоступна | не удалось снять экран, не сработал `systemctl` |

Зарезервировано на будущее: `409` (конфликт состояния), `423` (заблокировано).

## ping

```
pctl --envelope ping
```

Лёгкая проверка связи (без чтения состояния и системных вызовов):

```json
{"ok": true, "data": {"service": "pctl", "version": "1.6.0", "hostname": "laptop"},
 "error": null, "code": null}
```

Без `--envelope`: `{"ok": true, "service": "pctl", "version": "…", "hostname": "…"}`.

## batch

Несколько команд за один SSH-вызов:

```
pctl --envelope batch --commands "status --user kid, version"
```

Команды разделяются запятой и разбираются как shell-слова (`shlex`). Если в
аргументах есть запятая (например, `--days mon,tue`), передайте массив через
stdin:

```
printf '["status --user kid", "set-schedule --days mon,tue --start 08:00 --end 21:00 --user kid"]' \
  | pctl --envelope batch --stdin
```

(или по одной команде на строку). Максимум 50 команд.

Ответ:

```json
{"ok": true, "data": {"results": [
  {"command": "status --user kid", "ok": true, "data": {…}, "error": null, "code": null},
  {"command": "version", "ok": true, "data": {…}, "error": null, "code": null}
]}, "error": null, "code": null}
```

- Внутри `results` — конверт каждой команды плюс исходная строка `command`.
- Ошибка одной команды не прерывает остальные (`ok` у неё `false`, свой `code`).
- `batch` и `daemon` запрещены внутри `batch` (код `400`).
- Внешний `ok` равен `true`, даже если отдельные команды не удались.
- Без `--envelope` внешний ответ плоский: `{"ok": true, "results": [...]}`.

## setup-access — SSH-доступ по ключу

На ноутбуке, от root:

```
sudo pctl --envelope setup-access --user pcu \
  --key "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAA… phone@hd-pcu"
```

Опции: `--from 192.168.0.0/24` (ограничить адрес в `authorized_keys`),
`--no-sudoers` (не трогать sudoers).

Что делает команда:

1. создаёт пользователя (если его ещё нет): `useradd -m -s /bin/bash <user>`;
2. создаёт `~/.ssh` (`0700`) и дописывает ключ в `~/.ssh/authorized_keys`
   (`0600`, владелец — этот пользователь); повторный запуск идемпотентен;
3. пишет `/etc/sudoers.d/parental-plugin` с правилом
   `<user> ALL=(root) NOPASSWD: /opt/parental/pctl.py, /opt/parental/pctl, /usr/local/bin/pctl`
   (только pctl, полный sudo не выдаётся), проверяя файл через `visudo -cf`;
4. сообщает, включена ли аутентификация по ключу (`sshd -T`).

Ответ `data`:

```json
{
  "user": "pcu",
  "created_user": true,
  "key_added": true,
  "key_fingerprint": "SHA256:…",
  "authorized_keys": "/home/pcu/.ssh/authorized_keys",
  "sudoers": "/etc/sudoers.d/parental-plugin",
  "sudoers_skipped": false,
  "pubkey_authentication": "yes"
}
```

Пароль SSH не используется. Ключ генерируется и хранится на телефоне (в HD-PCU).
Если `pubkey_authentication` не `yes`, включите `PubkeyAuthentication yes` в sshd.

## Аудит-лог

`--audit-log` (глобальный флаг) пишет по одной JSON-строке на каждый вызов.
Путь: `PCTL_AUDIT_LOG` или `/var/log/parental/audit.log` (права `0600`, root;
при размере больше 2 МБ файл прокручивается в `audit.log.1`).

```json
{"ts": "2027-01-01T16:50:46", "user": "parent", "command": "ping",
 "argv": ["--audit-log", "--envelope", "ping"], "ok": true, "error": "",
 "code": null, "exit": 0, "client": "192.168.0.55"}
```

- `user` — `SUDO_USER` (от кого запущен sudo), `client` — IP клиента SSH
  (`SSH_CONNECTION`, в том числе у родительских процессов);
- `batch` пишет **одну** строку (сам вызов), внутренние команды — нет;
- ошибки записи лога не ломают команду (предупреждение в stderr).

## Как плагин HD-PCU отображает коды в HTTP

| Ситуация | HTTP | `code` в теле |
|---|---|---|
| успех агента | `200` | `null` |
| `code` агента `400`/`403`/`404` | тот же | тот же |
| `code` агента `500`/`502` | `502` | исходный |
| нет SSH-конфигурации | `503` | `not_configured` |
| нет paramiko / ключа | `503` | `dependency_missing` / `key_missing` |
| ноутбук недоступен | `502` | `ssh_unreachable` |
| ключ SSH не принят | `502` | `ssh_auth_failed` |
| ключ сервера изменился | `502` | `host_key_changed` |
| агент не установлен / устарел | `502` | `agent_missing` / `agent_outdated` |
| sudo требует пароль | `502` | `sudo_required` |
| таймаут | `504` | `timeout` |
| нет/неверный Bearer-токен | `401` | `unauthorized` |
| эндпоинт/команда запрещены | `403` | `forbidden` |
| неверное тело запроса | `400` | `bad_request` |

## Обратная совместимость

- Без `--envelope` формат ответов прежний — Android-приложение не меняется.
- В плоские ошибки добавлено поле `code` (приложение его игнорирует).
- Новые команды (`ping`, `batch`, `setup-access`) и флаги (`--envelope`,
  `--audit-log`) старым приложением не используются.
