# serveraid-m5210-fan-guard

Adaptive RAID-controller thermal fan control for the **IBM/Lenovo System x3650 M5**
(and siblings) fitted with a **ServeRAID M5210** (LSI/Broadcom SAS3108 "Invader")
controller, driven through the **IMM2** baseboard management controller.

> **TL;DR** — the M5210's RAID-on-Chip (ROC) overheats and crashes the host under the
> stock fan curve. The fix is two parts: (1) bring the firmware current (the relevant
> fan/RAID cooling bugs were fixed in later IMM2 firmware), and (2) run this small
> systemd guard so the box is **quiet at idle and only ramps the fans when the ROC
> actually gets hot** — instead of running the fans loud 24/7.

---

## The problem

On the x3650 M5, the ServeRAID M5210's ROC runs hot. Under sustained I/O the IMM2's
default fan profile lets the ROC climb to **~77 C**, where the controller triggers a
thermal **Online Controller Reset (OCR)** — I/O freezes for tens of seconds, the
kernel softdog watchdog trips, and the host hard-locks. Classic symptom: a server
that "randomly" hangs under load, often with no kernel panic captured.

The brute-force fix is to force the IMM into an aggressive cooling profile
(`performance` mode + alternate cooling table 3), which pins the fans at ~60% and
keeps the ROC around 58-59 C. It works, but it's **loud all the time**.

## The solution

Two layers:

1. **Firmware update** (do this first) — later IMM2 firmware contains documented fixes
   for exactly this failure mode (insufficient fan response for the M5210, and for
   ML2 / rear-HDD configurations). See [`docs/firmware-update.md`](docs/firmware-update.md)
   and [`docs/thermal-findings.md`](docs/thermal-findings.md).

2. **`roc-fan-guard`** (this repo) — a ~90-line Python daemon + systemd unit that polls
   the ROC temperature and switches the IMM cooling profile with hysteresis:

   | ROC temperature | State | IMM setting | Fans (example) |
   |-----------------|-------|-------------|----------------|
   | `>= ROC_HIGH` (default 70 C) | **BOOST** | `thermal -mode performance` + `table <id> 3` | ~60% |
   | `<= ROC_LOW` (default 57 C) | **QUIET** | `thermal -mode normal` + `table <id> 0` | ~40% |
   | in between | hold (hysteresis) | — | — |

   Net effect: **quiet ~40% fans at normal load**, automatically boosting to full
   cooling only on real heat excursions, then relaxing back when it cools.

## How it works

The IMM2 exposes a `thermal` CLI command over SSH:

```
thermal -mode <normal | performance | minimal | efficiency | custom>
thermal -table <vendorID_deviceID> <0-3>   # alternate cooling table for a component
```

`<vendorID_deviceID>` is the PCI vendor+device of the controller — for the SAS3108
it's `1000005D` (vendor `1000`, device `005D`). Table `3` is the most aggressive
cooling table; table `0` disables the alternate table (quietest). The guard simply
flips between those two profiles based on the ROC temperature read from `megacli`.

It is deliberately conservative:

- **Re-asserts** the intended profile every poll, so any external change (a manual
  tweak, a stray script, a BMC reset) is corrected within one cycle.
- **Fails safe** — on stop, crash, SIGTERM, or 3 consecutive failed temperature reads
  it forces the aggressive profile. `systemd` `Restart=always` keeps it alive, and
  `ExecStopPost` forces cooling if the service is ever stopped.

## Requirements

- A Lenovo/IBM System x server with an **IMM2** and a **MegaRAID-based** controller
  (ServeRAID M5210 / SAS3108; adjust `ROC_TABLE_ID` for other controllers).
- On the host: `megacli` (or adapt to `storcli`), `sshpass`, `openssh-client`,
  `systemd`, Python 3.
- Network/USB reachability from the host to the IMM2, and the IMM2 SSH CLI enabled.
- IMM2 firmware new enough to manage the controller's cooling table sensibly
  (**strongly recommended** — see the firmware doc).

## Install

```bash
git clone https://github.com/r00tcause/serveraid-m5210-fan-guard
cd serveraid-m5210-fan-guard
sudo ./install.sh
sudo nano /etc/roc-fan-guard.conf          # set IMM address + credentials + thresholds
sudo systemctl enable --now roc-fan-guard
journalctl -u roc-fan-guard -f
```

## Configuration

All settings live in `/etc/roc-fan-guard.conf` (see
[`roc-fan-guard.conf.example`](roc-fan-guard.conf.example)): IMM address(es) and
credentials, the controller's `ROC_TABLE_ID`, the `ROC_HIGH` / `ROC_LOW` thresholds,
and the poll interval.

**Tuning the thresholds:** if you see the fans audibly surging up and down every few
minutes, your normal load is riding the boost trigger. Widen the hysteresis band by
lowering `ROC_LOW` (e.g. 63 -> 57) so the guard commits to each state longer. If even
that flaps under very heavy sustained load, you're better off pinning the aggressive
profile (constant cooling) — that load genuinely needs the airflow.

## Safety notes

- **Do not use raw IPMI fan control** (`ipmitool raw 0x3a 0x07 ...`) on this hardware.
  It is sticky, non-deterministic, ignores temperature, and can jam the fans low —
  recovery may require a BMC cold reset. The IMM `thermal` profile API used here is
  the supported, safe mechanism. Details in [`docs/thermal-findings.md`](docs/thermal-findings.md).
- This tool changes cooling behavior on real hardware. Understand the thresholds and
  keep the fail-safe in place. Provided **as-is, without warranty** (see `LICENSE`).

## Repository layout

```
roc-fan-guard.py             # the guard daemon
roc-fan-guard-failsafe.sh    # ExecStopPost: force aggressive cooling
roc-fan-guard.service        # systemd unit
roc-fan-guard.conf.example   # configuration template (copy to /etc/roc-fan-guard.conf)
install.sh                   # installer
docs/firmware-update.md      # how the IMM2/UEFI/DSA firmware was brought current
docs/thermal-findings.md     # root-cause analysis + measured thermal data
docs/runbook.md              # operational runbook (recovery, power-loss reapply)
```

## Acknowledgements / context

Built while chasing recurring crashes on an x3650 M5 (machine type 5462) homelab host.
The firmware update alone addressed the root cause; the guard recovers the noise budget
that the aggressive cooling profile otherwise spends 24/7.
