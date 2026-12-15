#!/usr/bin/env bash
# Установщик агента родительского контроля pctl для Ubuntu/Debian.
#
# Использование (на ноутбуке, из каталога с pctl.py):
#     sudo bash install.sh
#
# Скрипт идемпотентен: его можно запускать повторно для обновления.

set -euo pipefail

PREFIX="/opt/parental"
STATE_DIR="/var/lib/parental"
UNIT_PATH="/etc/systemd/system/parental-agent.service"
SUDOERS_PATH="/etc/sudoers.d/parental-agent"
BIN_LINK="/usr/local/bin/pctl"

say()     { printf '  %s\n' "$*"; }
section() { printf '\n== %s ==\n' "$*"; }
die()     { printf '\nОШИБКА: %s\n' "$*" >&2; exit 1; }

if [[ "${EUID}" -ne 0 ]]; then
    die "нужны права root: sudo bash $0"
fi

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ -f "${SRC_DIR}/pctl.py" ]] || die "рядом со скриптом нет pctl.py (искал в ${SRC_DIR})"

command -v python3 >/dev/null 2>&1 || die "не найден python3. Установите: sudo apt install python3"
command -v systemctl >/dev/null 2>&1 || die "нужен systemd (это Ubuntu?)"

python3 - <<'PY' || die "python3 слишком старый: нужен 3.8+"
import sys
if sys.version_info < (3, 8):
    sys.exit(1)
PY

section "Установка агента"
install -d -m 0755 "${PREFIX}"
install -m 0755 "${SRC_DIR}/pctl.py" "${PREFIX}/pctl.py"
ln -sfn "${PREFIX}/pctl.py" "${BIN_LINK}"
say "агент: ${PREFIX}/pctl.py"
say "ссылка: ${BIN_LINK}"

install -d -m 0750 -o root -g root "${STATE_DIR}"
say "состояние: ${STATE_DIR}"

section "Правило sudo"
# Приложению нужно запускать только pctl без пароля. Полный sudo не выдаётся.
TMP_SUDOERS="$(mktemp)"
{
    echo "# Разрешает приложению Parental Control запускать агент без пароля."
    echo "# Удалить: rm ${SUDOERS_PATH}"
    echo "Cmnd_Alias PCTL_CMDS = ${PREFIX}/pctl.py, ${PREFIX}/pctl, ${BIN_LINK}"
    if [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
        echo "${SUDO_USER} ALL=(root) NOPASSWD: PCTL_CMDS"
    fi
    echo "%sudo ALL=(root) NOPASSWD: PCTL_CMDS"
} > "${TMP_SUDOERS}"
chmod 0440 "${TMP_SUDOERS}"
if ! visudo -cf "${TMP_SUDOERS}" >/dev/null 2>&1; then
    rm -f "${TMP_SUDOERS}"
    die "не удалось проверить правило sudoers"
fi
install -m 0440 -o root -g root "${TMP_SUDOERS}" "${SUDOERS_PATH}"
rm -f "${TMP_SUDOERS}"
say "создано: ${SUDOERS_PATH}"

section "Служба systemd"
cat > "${UNIT_PATH}" <<'UNIT'
[Unit]
Description=Parental control agent (pctl)
Documentation=file:///opt/parental/pctl.py
After=multi-user.target network.target
Wants=network.target

[Service]
Type=simple
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 /opt/parental/pctl.py daemon --interval 20
Restart=always
RestartSec=5
Nice=5

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable parental-agent.service >/dev/null 2>&1 || true
systemctl restart parental-agent.service
sleep 1
if systemctl is-active --quiet parental-agent.service; then
    say "служба запущена: parental-agent.service"
else
    say "ВНИМАНИЕ: служба не запустилась, смотрите: journalctl -u parental-agent -n 50"
fi

section "Самопроверка"
"${PREFIX}/pctl.py" selftest || true

section "Готово"
cat <<'DONE'
  Проверить вручную:
      sudo pctl status
      sudo pctl status --user ИМЯ_УЧЁТНОЙ_ЗАПИСИ

  Полезное:
      sudo pctl add-time --minutes 15 --user ИМЯ
      sudo pctl block-app --id steam --pattern steam --user ИМЯ
      journalctl -u parental-agent -f

  Удалить агент: sudo bash uninstall.sh
DONE
