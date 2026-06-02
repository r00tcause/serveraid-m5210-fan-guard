#!/usr/bin/env bash
# Install roc-fan-guard. Run as root on the host (Proxmox / Debian / etc.).
set -euo pipefail

cd "$(dirname "$0")"

MISSING=0
for dep in megacli sshpass ssh; do
  command -v "$dep" >/dev/null 2>&1 || { echo "MISSING dependency: $dep"; MISSING=1; }
done
if [ "$MISSING" = 1 ]; then
  echo "Install the missing dependencies first (megacli, sshpass, openssh-client)."
  exit 1
fi

install -m 0755 roc-fan-guard.py          /usr/local/bin/roc-fan-guard.py
install -m 0755 roc-fan-guard-failsafe.sh /usr/local/bin/roc-fan-guard-failsafe.sh
install -m 0644 roc-fan-guard.service     /etc/systemd/system/roc-fan-guard.service

if [ ! -f /etc/roc-fan-guard.conf ]; then
  install -m 0600 roc-fan-guard.conf.example /etc/roc-fan-guard.conf
  echo ">> Created /etc/roc-fan-guard.conf  --  EDIT IT (IMM address + credentials) before starting."
else
  echo ">> /etc/roc-fan-guard.conf already exists; leaving it untouched."
fi

systemctl daemon-reload
echo
echo "Installed. Next:"
echo "  1) edit /etc/roc-fan-guard.conf"
echo "  2) systemctl enable --now roc-fan-guard"
echo "  3) journalctl -u roc-fan-guard -f"
