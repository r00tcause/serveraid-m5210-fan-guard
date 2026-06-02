#!/usr/bin/env python3
"""
roc-fan-guard - adaptive RAID-controller (ROC) thermal fan control for the
IBM/Lenovo System x3650 M5 with a ServeRAID M5210 (LSI/Broadcom SAS3108) controller.

The M5210's RAID-on-Chip (ROC) runs hot. Under load the IMM2's default fan curve can
let it reach thermal-OCR territory (~77 C), which freezes I/O and crashes the host.
The aggressive IMM "performance + alternate cooling table" profile fixes the heat but
is loud. This guard keeps the box QUIET at idle and only ramps the fans when the ROC
actually gets hot:

    ROC >= HIGH  -> BOOST  (thermal -mode performance + table <id> 3,  ~60% fans)
    ROC <= LOW   -> QUIET  (thermal -mode normal      + table <id> 0,  ~40% fans)
    in between   -> hold current state (hysteresis, prevents flapping)

It RE-ASSERTS the intended state every cycle (so any external change is corrected),
and it fails SAFE: on stop/crash/signal, or repeated sensor-read failures, it forces
BOOST so the controller is never left under-cooled.

Dependencies on the host:
  * megacli (or storcli) to read the ROC temperature
  * sshpass + ssh to drive the IMM2 CLI (legacy crypto required on old IMM2 firmware)

Configuration is read from the environment (see roc-fan-guard.conf.example, loaded by
the systemd unit via EnvironmentFile). No secrets are hard-coded.
"""
import os
import sys
import time
import signal
import subprocess

HIGH = int(os.environ.get("ROC_HIGH", "70"))          # boost at/above this ROC temp (C)
LOW = int(os.environ.get("ROC_LOW", "57"))            # relax to quiet at/below this ROC temp (C)
POLL = int(os.environ.get("ROC_POLL", "25"))          # seconds between polls
TABLE_ID = os.environ.get("ROC_TABLE_ID", "1000005D")  # PCI vendor:device (SAS3108 = 1000:005D)
IMM_HOSTS = [h for h in os.environ.get("IMM_HOSTS", "192.168.0.10").split(",") if h]
IMM_USER = os.environ.get("IMM_USER", "USERID")
IMM_PASS = os.environ.get("IMM_PASS", "PASSW0RD")

# Legacy crypto: IMM2 only speaks ssh-rsa / dh-group14-sha1 / *-cbc ciphers.
SSH_OPTS = (
    "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "
    "-o PreferredAuthentications=password -o PubkeyAuthentication=no "
    "-o HostKeyAlgorithms=+ssh-rsa -o KexAlgorithms=+diffie-hellman-group14-sha1 "
    "-o Ciphers=+aes128-cbc,aes256-cbc,3des-cbc -o ConnectTimeout=8"
)


def log(msg):
    print(msg, flush=True)  # systemd captures stdout into the journal


def imm(cmd):
    """Run an IMM2 CLI command over SSH; try each configured IMM host until one answers."""
    for host in IMM_HOSTS:
        try:
            full = ["sshpass", "-p", IMM_PASS, "ssh"] + SSH_OPTS.split() + [f"{IMM_USER}@{host}", cmd]
            r = subprocess.run(full, capture_output=True, text=True, timeout=20)
            out = (r.stdout or "") + (r.stderr or "")
            if "ok" in out.lower() or "Tach" in out or "-mode" in out:
                return True
        except Exception:
            pass
    return False


def set_quiet():
    imm(f"thermal -table {TABLE_ID} 0")
    imm("thermal -mode normal")


def set_boost():
    imm("thermal -mode performance")
    imm(f"thermal -table {TABLE_ID} 3")


def roc_temp():
    """Read ROC temperature (C) via MegaCLI. Returns int or None on failure."""
    try:
        r = subprocess.run(["megacli", "-AdpAllInfo", "-aALL"], capture_output=True, text=True, timeout=20)
        for line in r.stdout.splitlines():
            if "ROC temp" in line:
                digits = "".join(ch for ch in line.split(":")[-1] if ch.isdigit())
                return int(digits) if digits else None
    except Exception:
        pass
    return None


def on_term(*_):
    log("guard stopping -> BOOST (safe default)")
    set_boost()
    sys.exit(0)


signal.signal(signal.SIGTERM, on_term)
signal.signal(signal.SIGINT, on_term)


def main():
    log(f"roc-fan-guard start (HIGH={HIGH} LOW={LOW} POLL={POLL} TABLE={TABLE_ID} IMM={IMM_HOSTS})")
    state = "boost"   # start conservative; first poll corrects it
    fails = 0
    while True:
        t = roc_temp()
        if t is None:
            fails += 1
            if fails >= 3:
                log(f"ROC read failed x{fails} -> BOOST (safe)")
                set_boost()
                state = "boost"
            time.sleep(POLL)
            continue
        fails = 0

        if t >= HIGH:
            desired = "boost"
        elif t <= LOW:
            desired = "quiet"
        else:
            desired = state   # hysteresis band: hold current state

        if desired != state:
            log(f"ROC {t}C -> {desired.upper()}")

        # Re-assert every cycle so external drift (manual change, stray script) is corrected.
        if desired == "boost":
            set_boost()
        else:
            set_quiet()
        state = desired
        time.sleep(POLL)


if __name__ == "__main__":
    main()
