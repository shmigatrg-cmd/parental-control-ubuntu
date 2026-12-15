#!/usr/bin/env bash
# Удаление агента родительского контроля pctl.
#
#     sudo bash uninstall.sh           # удалить программу, оставить настройки
#     sudo bash uninstall.sh --purge   # удалить и настройки (/var/lib/parental)
#
# Блокировка сайтов из /etc/hosts снимается всегда.

set -euo pipefail

PREFIX="/opt/parental"
STATE_DIR="/var/lib/parental"
UNIT_PATH="/etc/systemd/system/parental-agent.service"
SUDOERS_PATH="/etc/sudoers.d/parental-agent"
BIN_LINK="/usr/local/bin/pctl"

[[ "${EUID}" -eq 0 ]] || { echo "нужны права root: sudo bash $0" >&2; exit 1; }

echo "== Остановка службы =="
systemctl disable --now parental-agent.service 2>/dev/null || true
rm -f "${UNIT_PATH}"
systemctl daemon-reload || true

echo "== Удаление файлов =="
rm -f "${BIN_LINK}"
rm -rf "${PREFIX}"
rm -f "${SUDOERS_PATH}"

echo "== Снятие блокировки сайтов =="
python3 - <<'PY' 2>/dev/null || true
from pathlib import Path
hosts = Path("/etc/hosts")
begin, end = "# BEGIN parental-control", "# END parental-control"
lines, skip = [], False
for line in hosts.read_text(encoding="utf-8", errors="replace").splitlines():
    if line.strip() == begin:
        skip = True
        continue
    if line.strip() == end:
        skip = False
        continue
    if not skip:
        lines.append(line)
hosts.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
PY
resolvectl flush-caches 2>/dev/null || true

if [[ "${1:-}" == "--purge" ]]; then
    echo "== Удаление настроек =="
    rm -rf "${STATE_DIR}"
else
    echo "Настройки оставлены в ${STATE_DIR} (удалить: --purge)"
fi

echo "Готово."
