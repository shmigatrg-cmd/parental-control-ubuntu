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
а наружу телефон выставляет Tailscale. Сам ноутбук Tailscale не использует; если
Homedroid-телефон остаётся дома, он может раздавать в tailnet маршрут к LAN-адресу
ноутбука (см. шаг 6) — тогда снаружи заработает и обычное Android-приложение.

## Статус

**Готово и проверено на реальных устройствах:** HTTP-API, веб-интерфейс
(`ui.html`, раздел ниже), SSH-клиент Ed25519 + TOFU, Bearer-токен, allowlist,
аудит, генерация SSH-ключа, упаковка (родной модуль `apps.json` и
контейнер/Dockerfile, образ в GHCR), инструкция. Проверено end-to-end:
Homedroid 2.1.1 ↔ Ubuntu-ноутбук, в LAN и через Tailscale (API и веб-интерфейс
снаружи; subnet route к ноутбуку — чтобы снаружи работало и обычное
Android-приложение). Тесты: 105; `tools/smoke.py` — 8 проверок.

В версии **0.2.0** добавлены веб-интерфейс и эндпоинты разблокировки/лимитов
приложений и включения контроля.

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
  ui.html                 веб-интерфейс (браузер): состояние, время, расписание, приложения, сайты, экран, питание
  module.json             манифест HD-PCU (порт, health, run, env, data)
  apps.json               запись для родного модуля Homedroid
  Dockerfile              контейнерный вариант (Homedroid: Add container)
  tests/                  тесты (SSH не нужен; для test_setup нужна cryptography)
  README.md               этот файл
```

## Что нужно

- **Ноутбук** Ubuntu с `parental-agent` и агентом `pctl` **версии 1.6.1 или новее**
  (команды `--envelope`, `ping`, `batch`, `setup-access`, `--audit-log`) и работающим
  `sshd` (порт 22).
- **Телефон** с Homedroid ([sudiptacmd/homedroid](https://github.com/sudiptacmd/homedroid));
  HD-PCU ставится одним из двух способов ниже.
- Телефон и ноутбук в **одной локальной сети** (или есть маршрут между ними).
- Для доступа к API плагина извне — **Tailscale на телефоне** (Homedroid-овский
  tailscaled в userspace; ноутбуку Tailscale не нужен).

## Установка

### Шаг 1. Обновить агент на ноутбуке до 1.6.1

Проще всего — поставить APK **1.9.0** из репозитория (в нём уже лежит `pctl` 1.6.1)
и в приложении нажать **«Установить или обновить агент»**. Либо вручную на ноутбуке:

```bash
git clone https://github.com/shmigatrg-cmd/parental-control-ubuntu.git /tmp/parental-control-ubuntu
sudo bash /tmp/parental-control-ubuntu/server/install.sh
```

Проверка:

```bash
sudo pctl --envelope ping
# {"ok": true, "data": {"service": "pctl", "version": "1.6.1", "hostname": "…"}, …}
```

Если версия ниже 1.6.1 — плагин её не примет (`agent_outdated`). Прежний `sshd`
менять не нужно.

### Шаг 2. Установить HD-PCU на телефон

#### Вариант A — родной модуль Homedroid (Alpine)

Homedroid не умеет добавлять свои Alpine-модули из интерфейса: список модулей —
это `app/src/main/assets/apps.json` внутри APK.

1. Возьмите `HD-PCU/apps.json` — массив с одной записью `hd-pcu`
   (`id`, `port: 8787`, `install`, `uninstall`, `run`, `env`, `data`).
2. Скопируйте запись в `app/src/main/assets/apps.json` вашей сборки Homedroid
   (в конец массива) — свой форк или PR в `sudiptacmd/homedroid`.
3. Соберите Homedroid и установите APK. В **Modules** появится карточка **HD-PCU**.
   **Install** скачает `HD-PCU` из репозитория (`…/archive/refs/heads/main.tar.gz`),
   поставит `python3` и `py3-paramiko`, положит код в `/opt/hd-pcu`.
   Если репозиторий форкнут — поправьте URL (и при желании ветку/тег) в поле
   `install` записи.
4. **Start** — сервер слушает `0.0.0.0:8787`; данные (токен, ключ, конфиг, аудит) —
   в `/var/lib/hd-pcu`.

#### Вариант B — контейнер (Modules → Add container)

Образ собирает GitHub Actions и публикует в GHCR:
`ghcr.io/shmigatrg-cmd/hd-pcu:latest` (linux/amd64 и linux/arm64, публичный).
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
поэтому отдельного проброса портов нет: плагин сам слушает 8787. Свои контейнеры
Homedroid обновляет по кнопке **Update** (том с данными сохраняется).

### Шаг 3. Первый запуск: токен и SSH-ключ

При первом запуске (оба варианта) плагин сам создаёт в `$HD_PCU_DATA`
(`/var/lib/hd-pcu`):

| Файл | Что |
|---|---|
| `token` | Bearer-токен API, `0600`; один раз печатается в лог модуля |
| `id_ed25519` | приватный SSH-ключ Ed25519, `0600` |
| `id_ed25519.pub` | публичный ключ |
| `known_hosts.json` | отпечаток ключа ноутбука (TOFU; появится после первого подключения) |
| `audit.log` | аудит HTTP-вызовов (JSONL) |

Где посмотреть:

- **лог модуля**: Homedroid → карточка модуля → логи. Там строки
  `Создан API-токен HD-PCU: …`, `Создан SSH-ключ …` и публичный ключ
  `ssh-ed25519 AAAA… hd-pcu@phone`;
- **терминал Homedroid** (или SSH к телефону, порт 8022):
  `cat /var/lib/hd-pcu/token` и `cat /var/lib/hd-pcu/id_ed25519.pub`
  (для контейнера — из лога модуля);
- **через API** в LAN:
  ```bash
  TOKEN=$(cat /var/lib/hd-pcu/token)
  curl -H "Authorization: Bearer $TOKEN" http://<ip-телефона>:8787/api/setup
  ```
  → `public_key`, `fingerprint`, `ssh_host`, `ssh_user`, `managed_user`, `pctl_path`.

Сохраните токен в менеджере паролей — он нужен для всех запросов.

### Шаг 4. Разрешить плагину доступ к ноутбуку

На ноутбуке (от root/админа), подставив публичный ключ из шага 3:

```bash
sudo pctl setup-access --user pcu \
  --key "ssh-ed25519 AAAA… hd-pcu@phone" \
  --from 192.168.1.0/24
```

Команда:

1. создаёт пользователя `pcu`, если его ещё нет (`useradd -m -s /bin/bash pcu`);
2. создаёт `~/.ssh` (`0700`) и дописывает ключ в `~pcu/.ssh/authorized_keys`
   (`0600`, владелец `pcu`); повторный запуск ничего не дублирует;
3. пишет `/etc/sudoers.d/parental-plugin`:
   `pcu ALL=(root) NOPASSWD: /opt/parental/pctl.py, /opt/parental/pctl, /usr/local/bin/pctl`
   (полный sudo пользователю `pcu` не выдаётся), проверяя файл через `visudo -cf`;
4. сообщает `pubkey_authentication` из `sshd -T`.

`--from` ограничивает адреса, с которых принимается ключ (подсеть LAN; телефон
может менять IP в пределах подсети). Пароль SSH не используется.

Проверки на ноутбуке:

```bash
sudo -l -U pcu | grep -i pctl          # NOPASSWD только на pctl
sshd -T | grep -i pubkeyauthentication # должно быть yes
sudo cat /home/pcu/.ssh/authorized_keys
```

Если `pubkey_authentication` не `yes`, включите `PubkeyAuthentication yes` в
`/etc/ssh/sshd_config.d/…` и перезапустите `sshd` (`sudo systemctl reload ssh`).
Авторизованные ключи Ubuntu по умолчанию читает из `~/.ssh/authorized_keys` —
менять `AuthorizedKeysFile` не нужно.

### Шаг 5. Указать IP ноутбука и проверить по LAN

IP ноутбука в LAN: `hostname -I`. Задайте его в окружении модуля
(`PCU_SSH_HOST`) или в `$HD_PCU_DATA/config.json`:

```json
{"ssh_host": "192.168.1.50", "ssh_user": "pcu", "managed_user": "kid"}
```

Перезапустите модуль (Stop/Start или restart контейнера) и проверьте с телефона
или компьютера в той же LAN:

```bash
TOKEN=$(cat /var/lib/hd-pcu/token)   # или тот, что сохранили
curl -s -H "Authorization: Bearer $TOKEN" http://<ip-телефона>:8787/api/ping
```

Ожидается `"agent": {"configured": true, "reachable": true, "version": "1.6.1"}`.
`configured: false` — не заданы `ssh_host`/ключ; `reachable: false` — смотрите
`error` и раздел «Если что-то не работает». Затем:

```bash
curl -s -H "Authorization: Bearer $TOKEN" "http://<ip-телефона>:8787/api/status?user=kid"
```

— в `data.users` должно прийти состояние учётной записи ребёнка.

### Шаг 6. Доступ извне через Tailscale

1. На телефоне: Homedroid → **Tailscale** → включить и войти по ссылке (если
   используете свой Headscale — укажите его адрес в настройках Tailscale).
   Телефон получит адрес `100.x.y.z` (и имя MagicDNS, если включён).
2. Homedroid-овский tailscaled работает в userspace и **пробрасывает подключения
   на адрес телефона в tailnet на `127.0.0.1` с тем же портом** — поэтому модуль
   на 8787 доступен как `http://100.x.y.z:8787` (или `http://<имя>:8787`).
   Ноутбук в tailnet добавлять не нужно: плагин сам ходит к нему по LAN-IP.
3. С любого устройства в вашем tailnet:
   ```bash
   curl -s -H "Authorization: Bearer $TOKEN" http://100.x.y.z:8787/api/ping
   ```
   Токен берётся на телефоне (лог/Terminal) — сохраните его один раз.

#### Если Homedroid-телефон дома, а вы снаружи с другого устройства

Если телефон с плагином остаётся дома (в одной LAN с ноутбуком), а управлять
нужно снаружи с другого телефона/ПК, включите на Homedroid **subnet route**:

1. Homedroid → **Tailscale** → Settings → **Subnet routes**: укажите LAN-адрес
   ноутбука с маской `/32` (например, `192.168.1.50/32`) и сохраните.
2. В админке Tailscale: **Machines** → телефон → **Edit route settings** →
   включите этот маршрут (без подтверждения Tailscale его не примет).
3. На внешнем устройстве установите Tailscale, войдите в тот же tailnet. Теперь
   ноутбук доступен по своему обычному LAN-адресу — установленное Android-приложение
   работает без перенастройки (его SSH-адрес не меняется).

Маршрут `/32` открывает только ноутбук — это безопаснее, чем вся LAN (`/24`).
Без subnet route снаружи доступны API и веб-интерфейс плагина по tailnet-адресу
телефона; для этого на стороннем устройстве достаточно Tailscale и токена.

Если хотите закрыть LAN-доступ и оставить только Tailscale, задайте
`HD_PCU_HOST=127.0.0.1`: проброс tailnet всё равно приходит на loopback.
Не публикуйте порт 8787 в интернет напрямую — для этого и нужен Tailscale
(вход в API всё равно защищён токеном).

### Шаг 7. Проверка end-to-end

```bash
# состояние
curl -s -H "Authorization: Bearer $TOKEN" "http://<адрес>:8787/api/status?user=kid"

# добавить 15 минут
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"minutes": 15, "user": "kid"}' http://<адрес>:8787/api/time/add

# снимок экрана (base64 PNG в data.image)
curl -s -H "Authorization: Bearer $TOKEN" "http://<адрес>:8787/api/screen/shot?user=kid"

# запрещённая команда — 403
curl -s -o /dev/null -w "%{http_code}\n" -X POST -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"command":"id"}' http://<адрес>:8787/api/exec
```

Быстрая приёмочная проверка (на ПК или телефоне с Python 3, по LAN или через
Tailscale):

```bash
python3 HD-PCU/tools/smoke.py --url http://<адрес>:8787 --token "$TOKEN" --user kid
```

Скрипт проверяет `/api/ping` (+ доступность ноутбука), `/api/setup`, `/api/status`,
валидацию, 401 без токена и 403 на `/api/exec`. Ожидаемый итог — «ИТОГ: OK»;
`--no-agent` — если ноутбук сейчас недоступен.

## Если что-то не работает

| Симптом / `code` | Причина | Что сделать |
|---|---|---|
| `401 unauthorized` | нет/неверный заголовок `Authorization: Bearer …` | проверьте токен в `$HD_PCU_DATA/token` (или `PCU_TOKEN`); после смены токена перезапустите модуль |
| `503 not_configured` | не заданы `ssh_host` или ключ | IP ноутбука в `PCU_SSH_HOST` / `config.json`; ключ — `PCU_SSH_KEY` или `$HD_PCU_DATA/id_ed25519` |
| `502 ssh_unreachable` / `504 timeout` | телефон не видит ноутбук | тот же ли Wi-Fi/подсеть; на ноутбуке `systemctl status ssh`; `nc -vz <ip> 22` с телефона (терминал Homedroid) |
| `502 ssh_auth_failed` | ключ не в `authorized_keys` или не тот пользователь | повторите `pctl setup-access` с актуальным публичным ключом; проверьте `ssh_user` (по умолчанию `pcu`) |
| `502 host_key_changed` | SSH-ключ ноутбука сменился | проверьте `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` на ноутбуке и удалите запись из `$HD_PCU_DATA/known_hosts.json` |
| `502 agent_missing` | нет `pctl` по `pctl_path` | установите агент (`sudo bash server/install.sh`) или укажите `HD_PCU_PCTL` |
| `502 agent_outdated` | агент < 1.6.1 | обновите агент (шаг 1) |
| `502 sudo_required` | нет NOPASSWD для pctl | выполните `sudo pctl setup-access --user pcu --key "…"` |
| `setup-access` упал на записи sudoers: `Invalid cross-device link` | баг агента 1.6.0 при `/tmp` на другой ФС | обновите агент до 1.6.1 (APK 1.9.0) |
| `500 key_error` | не создался SSH-ключ | смотрите лог модуля: нужна `cryptography` (ставится с `py3-paramiko`) |
| число `400/404` в `code` | ошибка агента (параметры, нет пользователя/лимита) | смотрите текст `error`; проверьте `user` |
| `404 not found` / `405` | нет такого эндпоинта / метода | сверьтесь с таблицей HTTP-API |
| порт 8787 занят | конфликт | смените `HD_PCU_PORT` и порт карточки/Compose |
| нет карточки HD-PCU (вариант A) | запись не попала в сборку Homedroid | проверьте, что `apps.json` скопирован до сборки APK |
| контейнер не тянет образ | нет сети до GHCR или пакет закрыт | проверьте интернет на телефоне; пакет `hd-pcu` в GHCR должен быть public или добавьте registry-логин |

## Запуск локально (для проверки)

```bash
cd HD-PCU
HD_PCU_DATA=./.data python3 server.py
# в другом терминале:
TOKEN=$(cat ./.data/token)
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8787/api/ping
```

Без настроенного SSH ответ будет `{"ok":true,"data":{"service":"hd-pcu",…,
"agent":{"configured":false,"reachable":false,…}}}`. Для SSH-клиента нужны
`paramiko` и `cryptography` (в Alpine: `apk add py3-paramiko`).

Тесты (только стандартная библиотека, для `test_setup.py` — `cryptography`):

```bash
python3 HD-PCU/tests/test_skeleton.py
python3 HD-PCU/tests/test_api.py
python3 HD-PCU/tests/test_auth.py
python3 HD-PCU/tests/test_setup.py
python3 HD-PCU/tests/test_e2e.py   # нужны paramiko и cryptography; mock-SSH + реальный pctl.py
```

## Настройки

Файл `$HD_PCU_DATA/config.json` (по умолчанию `/var/lib/hd-pcu/config.json`),
переменные окружения имеют приоритет.

| Переменная | Ключ config.json | По умолчанию |
|---|---|---|
| `HD_PCU_HOST` | `listen_host` | `0.0.0.0` (только Tailscale — `127.0.0.1`) |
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

## Веб-интерфейс

Плагин отдаёт страницу управления по адресу **`http://<адрес>:8787/`**
(в LAN — `http://<ip-телефона>:8787/`, через Tailscale —
`http://100.x.y.z:8787/` или MagicDNS-имя). Откройте её в браузере телефона
или ПК, введите **токен** (`$HD_PCU_DATA/token` или строка `Создан API-токен
HD-PCU: …` в логе модуля) — он сохранится в этом браузере (localStorage).

Вкладки страницы:

- **Обзор** — остаток/лимит/использовано/бонус, контроль, сеанс, расписание,
  последние события;
- **Время** — `+5/+15/+30`, `−5/−15/−30`, своя величина, дневной лимит,
  включение/выключение контроля;
- **Расписание** — часы «с/по», дни недели, вкл/выкл;
- **Приложения** — заблокированные (разблокировать), лимиты времени
  (сбросить/снять/добавить), запущенные программы (закрыть/заблокировать/лимит);
- **Сайты** — список заблокированных, разблокировать, добавить домен;
- **Экран** — блокировка, завершение сеанса, снимок экрана (показывается тут же);
- **Питание** — выключить / перезагрузить / завершить сеанс (с подтверждением).

Сама страница — статический HTML без данных и отдаётся без токена; все
`/api/*` требуют `Authorization: Bearer`. Кнопка **«Выйти»** стирает токен из
браузера. По LAN страница идёт по HTTP — используйте доверенную сеть или
доступ через Tailscale (он шифрует трафик). Код интерфейса — `HD-PCU/ui.html`
(только стандартные HTML/CSS/JS, без внешних библиотек).

## HTTP-API

Все ответы — JSON вида `{"ok": bool, "data": …, "error": …, "code": …}`.

**Все запросы** (включая `/api/ping`) требуют заголовок
`Authorization: Bearer <токен>`. Без него или с неверным токеном — `401`
`{"ok": false, "code": "unauthorized"}`.

При ошибке агента возвращается её числовой код (`400/403/404/500/502`);
ошибки плагина — строка (`bad_request`, `method_not_allowed`, `not_found`,
`internal_error`, `unauthorized`, `forbidden`, `key_error`, `not_configured`,
`ssh_unreachable`, `ssh_auth_failed`, `host_key_changed`, `agent_missing`,
`agent_outdated`, `sudo_required`, `timeout`).

| Эндпоинт | Метод | Параметры | Действие |
|---|---|---|---|
| `/api/ping` | GET | — | плагин + доступность `pctl ping` |
| `/api/setup` | GET | — | публичный SSH-ключ, отпечаток, IP/пользователь/путь pctl |
| `/api/status` | GET | `?user=` | `pctl status --user …` |
| `/api/time/add`, `/api/time/sub` | POST | `{"minutes": 15, "user": "kid"}` (1…600) | `add-time` / `sub-time` |
| `/api/limit/set` | POST | `{"minutes": 120, "user": "kid"}` (0…1440) | `set-limit` |
| `/api/enabled/set` | POST | `{"enabled": true, "user": "kid"}` | `set-enabled` |
| `/api/schedule/set` | POST | `{"start": "08:00", "end": "21:00", "days": ["mon", "tue"], "enabled": true, "user": "kid"}` | `set-schedule` |
| `/api/apps/list` | GET | `?user=` | `running-apps` |
| `/api/apps/block` | POST | `{"process": "minecraft", "label": "…", "user": "kid"}` | `block-app` |
| `/api/apps/kill` | POST | `{"process": "firefox", "user": "kid"}` | ищет запущенную программу в `running-apps` и вызывает `kill-app` |
| `/api/apps/unblock` | POST | `{"id": "minecraft", "user": "kid"}` | `unblock-app` |
| `/api/apps/limit/set` | POST | `{"process": "minecraft", "minutes": 45, "label": "…", "user": "kid"}` (1…1440) | `set-app-limit` |
| `/api/apps/limit/remove` | POST | `{"id": "minecraft", "user": "kid"}` | `remove-app-limit` |
| `/api/apps/limit/reset` | POST | `{"id": "minecraft", "user": "kid"}` | `reset-app-limit` |
| `/api/sites/block` | POST | `{"domain": "example.com"}` | `block-site` |
| `/api/sites/unblock` | POST | `{"domain": "example.com"}` | `unblock-site` |
| `/api/screen/lock` | POST | `{"user": "kid"}` (необязательно) | `lock` |
| `/api/screen/shot` | GET | `?user=` | `screenshot` (base64 PNG в `data.image`, `data.mime`) |
| `/api/power` | POST | `{"action": "shutdown"\|"reboot"\|"logout", "user": "kid"}` | `power` / `logout` |
| `/api/exec` | POST | — | всегда `403 forbidden`: произвольные команды запрещены |

Если пользователь не указан, берётся `managed_user` из конфига (по умолчанию
`kid`). Тело POST-запросов — JSON-объект.

### Allowlist и аудит

- `PctlClient` выполняет только разрешённые команды: `ping`, `status`, `add-time`,
  `sub-time`, `set-limit`, `set-schedule`, `set-enabled`, `running-apps`, `block-app`,
  `unblock-app`, `kill-app`, `set-app-limit`, `remove-app-limit`, `reset-app-limit`,
  `block-site`, `unblock-site`, `lock`, `logout`, `screenshot`, `power`.
  Любая другая команда — `403 forbidden` ещё до подключения по SSH; произвольных
  команд из HTTP-API нет.
- Каждый HTTP-вызов (включая `401` и `403`) пишется одной JSON-строкой в
  `$HD_PCU_DATA/audit.log` (`0600`, ротация после 2 МБ в `audit.log.1`): время,
  `client` (IP), `method`, `path`, имя команды `pctl`, `status`, `ok`, `code`,
  `error`, `duration_ms`. Токен в лог не пишется.
- На ноутбуке каждый вызов pctl дополнительно попадает в аудит агента
  (`/var/log/parental/audit.log`, см. [docs/API.md](../docs/API.md)).

## Обновление и бэкап

- **Родной модуль:** переустановите модуль (Install заново) — код обновится из
  репозитория, данные в `/var/lib/hd-pcu` сохранятся. Настройте бэкап модуля в
  Homedroid (**Backups** → `/var/lib/hd-pcu`).
- **Контейнер:** **Update** на карточке подтянет новый образ; том `hd-pcu-data`
  сохраняется.
- Если потеряли доступ: удалите `$HD_PCU_DATA/token` и перезапустите модуль —
  токен создастся заново и появится в логе. Для нового SSH-ключа удалите
  `id_ed25519`/`id_ed25519.pub` и заново выполните `pctl setup-access`.

## Безопасность

Подробно — [docs/SECURITY.md](../docs/SECURITY.md) и [docs/API.md](../docs/API.md):
отдельный пользователь `pcu`, sudo только на `pctl`, ключ Ed25519 в приватном
файле `0600`, Bearer-токен, allowlist, аудит на телефоне и ноутбуке, TOFU-проверка
ключа сервера. Не публикуйте порт 8787 в интернет напрямую.
