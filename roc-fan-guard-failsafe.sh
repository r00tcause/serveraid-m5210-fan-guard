#!/usr/bin/env bash
# Force aggressive cooling (IMM performance mode + alternate cooling table 3).
# Run by systemd as ExecStopPost so a stopped/failed guard never leaves the
# RAID controller under-cooled.
set -a
[ -f /etc/roc-fan-guard.conf ] && . /etc/roc-fan-guard.conf
set +a

O="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
-o PreferredAuthentications=password -o PubkeyAuthentication=no \
-o HostKeyAlgorithms=+ssh-rsa -o KexAlgorithms=+diffie-hellman-group14-sha1 \
-o Ciphers=+aes128-cbc,aes256-cbc,3des-cbc -o ConnectTimeout=8"

IFS=',' read -ra HOSTS <<< "${IMM_HOSTS:-192.168.0.10}"
for h in "${HOSTS[@]}"; do
  if sshpass -p "${IMM_PASS:-PASSW0RD}" ssh $O "${IMM_USER:-USERID}@$h" "thermal -mode performance" \
  && sshpass -p "${IMM_PASS:-PASSW0RD}" ssh $O "${IMM_USER:-USERID}@$h" "thermal -table ${ROC_TABLE_ID:-1000005D} 3"; then
    exit 0
  fi
done
exit 0
