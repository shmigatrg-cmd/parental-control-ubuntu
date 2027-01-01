# HD-PCU — плагин для Homedroid

HTTP-мост между телефоном и родительским контролем на ноутбуке:

```
Homedroid (Android, Alpine)            Ноутбук (Ubuntu)
┌─────────────────────────┐  SSH 22   ┌──────────────────────────┐
│ HD-PCU: HTTP-сервер      │ ────────▶ │ sshd                     │
│  Bearer-токен, allowlist │           │ пользователь pcu (ключ)  │
│  /api/ping, /api/status…  │ ◀──────── │ sudo -n pctl.py <команда>│
└─────────────────────────┘  JSON      │ /opt/parental/pctl.py    │
                                        └──────────────────────────┘
```

Плагин подключается к ноутбуку по локальному IP (телефон и ноутбук в одной LAN),
а наружу телефон выставляет Tailscale. Сам ноутбук Tailscale не использует.

## Статус

**Шаги 2–6 из 8 — готово:** HTTP-API со всеми эндпоинтами (проверено mock-SSH),
SSH-клиент Ed25519 + TOFU, Bearer-токен, allowlist, аудит, генерация SSH-ключа,
упаковка в двух вариантах (родной модуль `apps.json` и контейнер/Dockerfile).
Осталось: установка на телефон с Homedroid и end-to-end проверка.

## Решения

- **Язык:** Python 3 + paramiko (SSH) + `http.server` из стандартной библиотеки.
- **SSH:** вход по ключу Ed25519, пользователь `pcu`; sudo без пароля разрешён только
  на `/opt/parental/pctl.py`. Пароль не используется.
- **Порт:** 8787 (в Homedroid свободен; 8080/8800/8801 зарезервированы самим Homedroid).
- **Токен API:** создаётся случайным при первом запуске (`secrets.token_urlsafe(32)`),
  хранится в `$HD_PCU_DATA/token` (`0600`) и один раз печатается в лог модуля;
  переопределяется `PCU_TOKEN` или `api_token` в `config.json`.
- **SSH-ключ:** создаётся при первом запуске в `$HD_PCU_DATA/id_ed25519` (`0600`);
  публичная часть — `id_ed25519.pub` и `/api/setup`.
- **Упаковка:** оба варианта — родной модуль Homedroid (`apps.json`) и контейнер
  (`Dockerfile` → GHCR).

## Структура

```
HD-PCU/
  server.py               HTTP-сервер (stdlib): маршруты, Bearer, аудит
  pctl_client.py          SSH-клиент: Ed25519, TOFU, allowlist, вызов sudo -n pctl
  config.py               конфиг (config.json + env), токен API
  sshkey.py               генерация/чтение SSH-ключа Ed25519
  healthcheck.py          проверка /api/ping для Docker HEALTHCHECK
  module.json             манифест HD-PCU (порт, health, run, env, data)
  apps.json               запись для родного модуля Homedroid
  Dockerfile              контейнерный вариант (Homedroid: Add container)
  tests/                  тесты (SSH не нужен; для test_setup нужна cryptography)
  README.md               этот файл
```

## Запуск локально (для проверки)

```bash
cd HD-PCU
HD_PCU_DATA=./.data python3 server.py
# в другом терминале:
TOKEN=$(cat ./.data/token)
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8787/api/ping
```

Без настроенного SSH ответ будет `{"ok":true,"data":{"service":"hd-pcu",…,
"agent":{"configured":false,"reachable":false,…}}}`. При первом запуске в
`$HD_PCU_DATA` появятся `token`, `id_ed25519(.pub)`, `audit.log`. Для SSH-клиента
нужны `paramiko` и `cryptography` (в Alpine: `apk add py3-paramiko`).

Тесты (только стандартная библиотека, для `test_setup.py` — `cryptography`):

```bash
python3 HD-PCU/tests/test_skeleton.py
python3 HD-PCU/tests/test_api.py
python3 HD-PCU/tests/test_auth.py
python3 HD-PCU/tests/test_setup.py
```

## Настройки

Файл `$HD_PCU_DATA/config.json` (по умолчанию `/var/lib/hd-pcu/config.json`),
переменные окружения имеют приоритет.

| Переменная | Ключ config.json | По умолчанию |
|---|---|---|
| `HD_PCU_HOST` | `listen_host` | `0.0.0.0` |
| `HD_PCU_PORT` | `listen_port` | `8787` |
| `PCU_SSH_HOST` | `ssh_host` | — (нужно указать IP ноутбука) |
| `PCU_SSH_PORT` | `ssh_port` | `22` |
| `PCU_SSH_USER` | `ssh_user` | `pcu` |
| `PCU_SSH_KEY` | `ssh_key` | если не задан — `$HD_PCU_DATA/id_ed25519` |
| `PCU_USER` | `managed_user` | `kid` |
| `PCU_TOKEN` | `api_token` | если не задан — из `$HD_PCU_DATA/token` |
| `HD_PCU_PCTL` | `pctl_path` | `/opt/parental/pctl.py` |
| `HD_PCU_DATA` | — | `/var/lib/hd-pcu` |
| `HD_PCU_AUDIT_LOG` | `audit_log` | `$HD_PCU_DATA/audit.log` |

Первое подключение к ноутбуку сохраняет отпечаток его SSH-ключа в
`$HD_PCU_DATA/known_hosts.json`; при смене ключа соединение отклоняется.

## Установка в Homedroid

Homedroid — https://github.com/sudiptacmd/homedroid. Его штатные модули описаны
записями в `app/src/main/assets/apps.json` внутри APK; «свои» модули пользователь
добавляет как OCI-контейнеры (Modules → Add container). Поэтому есть два пути.

### Вариант A — родной модуль Homedroid (Alpine)

1. Возьмите `HD-PCU/apps.json` — массив с одной записью `hd-pcu`
   (`id`, `port: 8787`, `install`/`uninstall`/`run`/`env`/`data`).
2. Скопируйте запись в `app/src/main/assets/apps.json` вашей сборки Homedroid
   (в конец массива) — свой форк или PR в `sudiptacmd/homedroid`.
3. Соберите Homedroid и установите APK. В разделе **Modules** появится карточка
   **HD-PCU**. Кнопка **Install** скачает `HD-PCU` из репозитория
   (`.../archive/refs/heads/main.tar.gz`), поставит `python3` и `py3-paramiko` и
   положит код в `/opt/hd-pcu`. Если репозиторий форкнут — поправьте URL (и при
   желании ветку/тег вместо `main`) в поле `install` записи `apps.json`.
4. **Start** — сервер слушает `0.0.0.0:8787`; данные (токен, ключ, конфиг, аудит)
   лежат в `/var/lib/hd-pcu`.

Homedroid передаёт процессу `env` из записи: `HD_PCU_DATA`, `HD_PCU_HOST`,
`HD_PCU_PORT`.

### Вариант B — контейнер (Modules → Add container)

Образ собирает GitHub Actions (`.github/workflows/hd-pcu-image.yml`) и публикует
в GHCR: `ghcr.io/shmigatrg-cmd/hd-pcu:latest` (linux/amd64 и linux/arm64).
В Homedroid: **Modules → Add container** → вставьте Compose-фрагмент:

```yaml
services:
  hd-pcu:
    image: ghcr.io/shmigatrg-cmd/hd-pcu:latest
    ports:
      - "8787:8787"
    volumes:
      - hd-pcu-data:/var/lib/hd-pcu
    environment:
      PCU_SSH_HOST: "192.168.1.50"
      PCU_USER: "kid"
```

Homedroid берёт первый сервис, порт 8787, именованный том `hd-pcu-data`
(→ `/var/lib/hd-pcu`) и переменные окружения. Сеть у контейнера общая с телефоном,
поэтому отдельного «проброса» портов нет: плагин сам слушает 8787. Если пакет
GHCR закрыт (private) — добавьте registry-логин GHCR в Homedroid либо сделайте
пакет публичным (Packages → hd-pcu → Package settings → Change visibility → Public).

### Первичная настройка (токен, ключ, IP ноутбука)

При первом запуске (оба варианта) плагин сам создаёт в `$HD_PCU_DATA`:

| Файл | Что |
|---|---|
| `token` | Bearer-токен API, `0600`; один раз печатается в лог модуля |
| `id_ed25519` | приватный SSH-ключ Ed25519, `0600` |
| `id_ed25519.pub` | публичный ключ |
| `known_hosts.json` | отпечаток ключа ноутбука (TOFU) |
| `audit.log` | аудит HTTP-вызовов (JSONL) |

1. Токен и публичный ключ видны в логе модуля (Homedroid → логи) и через API:
   ```bash
   TOKEN=$(cat /var/lib/hd-pcu/token)
   curl -H "Authorization: Bearer $TOKEN" http://<телефон>:8787/api/setup
   # → public_key, fingerprint, ssh_host, ssh_user, managed_user, pctl_path
   ```
2. На ноутбуке, от root:
   ```bash
   sudo pctl setup-access --user pcu \
     --key "ssh-ed25519 AAAA… hd-pcu@phone" \
     --from 192.168.1.0/24
   ```
   Команда создаёт пользователя `pcu` (если нужно), кладёт ключ в
   `~pcu/.ssh/authorized_keys` и пишет `/etc/sudoers.d/parental-plugin` — только на
   `pctl`. Ключ из `/api/setup` — публичная часть, её и передавайте.
3. Укажите IP ноутбука — `PCU_SSH_HOST` в окружении или `ssh_host` в
   `$HD_PCU_DATA/config.json`:
   ```json
   {"ssh_host": "192.168.1.50", "ssh_user": "pcu", "managed_user": "kid"}
   ```
   (порт SSH — `ssh_port`, по умолчанию 22; путь агента — `pctl_path`).
4. Перезапустите модуль и проверьте:
   ```bash
   curl -s -H "Authorization: Bearer $TOKEN" http://<телефон>:8787/api/ping
   ```
   `agent.reachable: true`, `agent.version: "1.6.0"`. При первом подключении
   плагин запоминает ключ ноутбука в `known_hosts.json`; если ключ на ноутбуке
   сменится, соединение будет отклонено до удаления записи.

TLS нет — API рассчитан на LAN и Tailscale; не публикуйте порт плагина в интернет
напрямую. Скриншоты и токен не логируются; см. [docs/SECURITY.md](../docs/SECURITY.md).

## HTTP-API

Все ответы — JSON вида `{"ok": bool, "data": …, "error": …, "code": …}`.

**Все запросы** (включая `/api/ping`) требуют заголовок
`Authorization: Bearer <токен>`. Без него или с неверным токеном — `401`
`{"ok": false, "code": "unauthorized"}`.

Пример:

```bash
TOKEN=$(cat /var/lib/hd-pcu/token)
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8787/api/status?user=kid
```

Если пользователь не указан, берётся `managed_user` из конфига (по умолчанию
`kid`). Тело POST-запросов — JSON-объект.

| Эндпоинт | Метод | Параметры | Действие |
|---|---|---|---|
| `/api/ping` | GET | — | плагин + доступность `pctl ping` |
| `/api/setup` | GET | — | публичный SSH-ключ, отпечаток, IP/пользователь/путь pctl |
| `/api/status` | GET | `?user=` | `pctl status --user …` |
| `/api/time/add`, `/api/time/sub` | POST | `{"minutes": 15, "user": "kid"}` (1…600) | `add-time` / `sub-time` |
| `/api/limit/set` | POST | `{"minutes": 120, "user": "kid"}` (0…1440) | `set-limit` |
| `/api/schedule/set` | POST | `{"start": "08:00", "end": "21:00", "days": ["mon", "tue"], "enabled": true, "user": "kid"}` | `set-schedule` |
| `/api/apps/list` | GET | `?user=` | `running-apps` |
| `/api/apps/block` | POST | `{"process": "minecraft", "label": "…", "user": "kid"}` | `block-app` |
| `/api/apps/kill` | POST | `{"process": "firefox", "user": "kid"}` | ищет запущенную программу в `running-apps` и вызывает `kill-app` |
| `/api/sites/block` | POST | `{"domain": "example.com"}` | `block-site` |
| `/api/screen/lock` | POST | `{"user": "kid"}` (необязательно) | `lock` |
| `/api/screen/shot` | GET | `?user=` | `screenshot` (base64 PNG в `data.image`, `data.mime`) |
| `/api/power` | POST | `{"action": "shutdown"\|"reboot"\|"logout", "user": "kid"}` | `power` / `logout` |
| `/api/exec` | POST | — | всегда `403 forbidden`: произвольные команды запрещены |

Коды `code`: у ошибок агента — его числовой код (`400/403/404/500/502`), у ошибок
плагина — строка (`bad_request`, `method_not_allowed`, `not_found`, `internal_error`,
`unauthorized`, `forbidden`, `key_error`,
`not_configured`, `ssh_unreachable`, `ssh_auth_failed`, `host_key_changed`,
`agent_missing`, `agent_outdated`, `sudo_required`, `timeout`).

### Allowlist и аудит

- `PctlClient` выполняет только разрешённые команды: `ping`, `status`, `add-time`,
  `sub-time`, `set-limit`, `set-schedule`, `running-apps`, `block-app`, `unblock-app`,
  `kill-app`, `block-site`, `unblock-site`, `lock`, `logout`, `screenshot`, `power`.
  Любая другая команда — `403 forbidden` ещё до подключения по SSH; произвольных
  команд из HTTP-API нет.
- Каждый HTTP-вызов (включая `401` и `403`) пишется одной JSON-строкой в
  `$HD_PCU_DATA/audit.log` (`0600`, ротация после 2 МБ в `audit.log.1`): время,
  `client` (IP), `method`, `path`, имя команды `pctl`, `status`, `ok`, `code`,
  `error`, `duration_ms`. Токен в лог не пишется.
- На ноутбуке каждый вызов pctl дополнительно попадает в аудит агента
  (`/var/log/parental/audit.log`, см. [docs/API.md](../docs/API.md)).
