# Настройка ноутбука (Ubuntu)

Всё, что нужно сделать на компьютере: включить SSH и поставить агент. Занимает пару минут.

## 1. SSH

```bash
sudo apt update
sudo apt install -y openssh-server
sudo systemctl enable --now ssh
systemctl status ssh --no-pager
```

Проверьте, что вход по паролю разрешён (по умолчанию так и есть):

```bash
sudo grep -E '^\s*(PasswordAuthentication|PermitRootLogin)' /etc/ssh/sshd_config
```

Должно быть `PasswordAuthentication yes` (или строка отсутствует — тогда действует
значение по умолчанию `yes`). После правки конфигурации: `sudo systemctl restart ssh`.

Узнайте адрес и логин:

```bash
hostname -I     # 192.168.1.42
whoami          # parent
```

> Совет: на роутере закрепите постоянный IP за ноутбуком (DHCP reservation), иначе адрес
> будет меняться и приложение перестанет подключаться.

## 2. Учётные записи

Нужны две роли:

| Роль | Пример | Права |
|---|---|---|
| администратор (для SSH из приложения) | `parent` | член группы `sudo` |
| ребёнок (под контролем) | `kid` | обычный пользователь, **без** `sudo` |

Создать детскую учётную запись:

```bash
sudo adduser kid
```

Проверьте, что `kid` не в группах `sudo`/`admin`:

```bash
groups kid
```

## 3. Установка агента

### Вариант А. Из приложения (проще)

Настройки → IP, логин, пароль → «Проверить подключение» → «Установить или обновить агент».
Приложение загрузит `pctl.py` и `install.sh` в `/tmp/parental-agent` и запустит установщик
через `sudo`.

### Вариант Б. Вручную

Скопируйте каталог `server/` на ноутбук и запустите установщик:

```bash
scp -r server "$USER"@192.168.1.42:/tmp/parental-agent
ssh "$USER"@192.168.1.42
sudo bash /tmp/parental-agent/install.sh
```

### Что делает установщик

1. Копирует агент в `/opt/parental/pctl.py` и делает ссылку `/usr/local/bin/pctl`.
2. Создаёт `/var/lib/parental` с правами `0750` для хранения состояния.
3. Добавляет `/etc/sudoers.d/parental-agent`:
   ```
   Cmnd_Alias PCTL_CMDS = /opt/parental/pctl.py, /opt/parental/pctl, /usr/local/bin/pctl
   %sudo ALL=(root) NOPASSWD: PCTL_CMDS
   ```
   То есть членам группы `sudo` разрешён без пароля **только** агент, а не любой root-доступ.
4. Создаёт и запускает службу `parental-agent.service` (цикл раз в 20 секунд).
5. Печатает результат самопроверки.

## 4. Проверка

```bash
sudo pctl selftest
sudo pctl status --user kid
```

`selftest` проверяет root, Python, каталог состояния, `/etc/hosts`, `loginctl` и службу.
Все пункты должны быть `OK`.

Первый `status --user kid` создаёт запись о контроле с лимитом 120 минут в день.

## 5. Служба и журналы

```bash
systemctl status parental-agent --no-pager
journalctl -u parental-agent -f
sudo systemctl restart parental-agent
```

Демон каждые 20 секунд:

- считает время активных графических сеансов пользователя;
- блокирует экран (`loginctl lock-session`), когда лимит исчерпан;
- принудительно завершает сеанс (`loginctl terminate-user`), если экран разблокируют
  и лимит всё ещё исчерпан (по умолчанию через 5 минут);
- блокирует экран вне разрешённых часов;
- закрывает процессы, попавшие под правила блокировки приложений;
- пишет события в журнал, который видно в приложении.

## 6. Полезные команды

```bash
sudo pctl status --user kid
sudo pctl add-time --minutes 30 --user kid
sudo pctl sub-time --minutes 15 --user kid
sudo pctl set-limit --minutes 90 --user kid
sudo pctl set-schedule --start 08:00 --end 20:30 \
    --days mon,tue,wed,thu,fri --enabled 1 --user kid
sudo pctl block-app --id minecraft --pattern 'minecraft|Minecraft' --label Minecraft --user kid
sudo pctl block-app --id firefox --pattern firefox --user kid
sudo pctl unblock-app --id firefox --user kid
sudo pctl running-apps --user kid
sudo pctl block-site --domain youtube.com
sudo pctl unblock-site --domain youtube.com
sudo pctl lock --user kid
sudo pctl logout --user kid
sudo pctl power --action shutdown
sudo pctl power --action reboot
```

`--days` принимает `mon,tue,wed,thu,fri,sat,sun`.

## 7. Если что-то не работает

**`sudo: a password is required`**

Приложению не хватает правила sudoers. Либо установите агент кнопкой в приложении, либо
укажите пароль `sudo` в настройках приложения. Проверить правило:

```bash
sudo -n -l -U parent | grep -i pctl
```

**`Connection refused` / таймаут**

```bash
systemctl status ssh --no-pager
sudo ss -tlnp | grep :22
sudo ufw status          # если включён фаервол: sudo ufw allow 22/tcp
```

Убедитесь, что телефон и ноутбук в одной сети (не «гостевая» Wi-Fi-сеть с изоляцией клиентов).

**«Ключ сервера не подтверждён»**

Так и должно быть при первом подключении. Отпечаток в диалоге сверьте с:

```bash
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

Если ключ на ноутбуке переустанавливали (переустановка ОС), нажмите в приложении
«Забыть ключ» и подтвердите новый.

**Экран не блокируется**

Блокировка идёт через `loginctl lock-session`, это работает в GNOME и KDE. В лёгких
окружениях (i3, openbox) без менеджера блокировки экрана команда может ничего не делать —
тогда используйте «Завершить сеанс» либо настройте `xscreensaver`/`light-locker`.

**Время идёт, когда ребёнок отошёл**

Если рабочий стол не сообщает `LockedHint`, система считает сеанс активным. Точность
зависит от окружения.

**Ребёнок выключил контроль**

Проверьте, что `kid` не входит в группы `sudo`/`admin`:

```bash
groups kid
```

и что служба запущена: `systemctl is-active parental-agent`.

## 8. Удаление

```bash
sudo bash uninstall.sh           # убрать программу, настройки сохранить
sudo bash uninstall.sh --purge   # убрать всё
```

Блокировка сайтов из `/etc/hosts` снимается в любом случае.

## 9. Доступ для плагина HD-PCU (SSH-ключ, пользователь `pcu`)

Плагину HD-PCU не нужен пароль: он подключается по ключу Ed25519 отдельным
пользователем `pcu`, которому разрешён sudo только на `pctl`. Нужен агент
**1.6.1+** (проверьте `sudo pctl --envelope ping`).

1. Установите APK 1.9.0 (в нём уже агент 1.6.1) или обновите агент из
   репозитория: `sudo bash server/install.sh`.
2. Публичный ключ плагина — в логе модуля HD-PCU (`ssh-ed25519 AAAA… hd-pcu@phone`)
   или через `GET /api/setup` с Bearer-токеном.
3. На ноутбуке:

   ```bash
   sudo pctl setup-access --user pcu \
     --key "ssh-ed25519 AAAA… hd-pcu@phone" \
     --from 192.168.1.0/24
   ```

   Команда создаёт пользователя `pcu` (если нужно), кладёт ключ в
   `~pcu/.ssh/authorized_keys` (`0600`) и пишет `/etc/sudoers.d/parental-plugin`
   с NOPASSWD **только на pctl** (файл проверяется через `visudo -cf`). Повторный
   запуск не дублирует ключ.
4. Проверка:

   ```bash
   sudo -l -U pcu | grep -i pctl
   sshd -T | grep -i pubkeyauthentication
   sudo cat /home/pcu/.ssh/authorized_keys
   ```

   Если `pubkeyauthentication` не `yes`, включите `PubkeyAuthentication yes` в
   `/etc/ssh/sshd_config.d/…` и выполните `sudo systemctl reload ssh`.
5. Удалить доступ: уберите ключ из `~pcu/.ssh/authorized_keys` (или удалите
   пользователя `sudo userdel -r pcu`) и файл `/etc/sudoers.d/parental-plugin`.

IP ноутбука для плагина — адрес из `hostname -I` (локальная сеть). Полная
инструкция по плагину — [HD-PCU/README.md](../HD-PCU/README.md).
