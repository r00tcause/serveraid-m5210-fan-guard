# Operational runbook

Quick reference for operating `roc-fan-guard` and recovering the IMM thermal state.
Replace `IMM_ADDR` with your IMM address and use your own credentials.

## IMM SSH (legacy crypto)

Old IMM2 firmware needs legacy SSH algorithms:

```bash
sshpass -p "$IMM_PASS" ssh \
  -o HostKeyAlgorithms=+ssh-rsa \
  -o KexAlgorithms=+diffie-hellman-group14-sha1 \
  -o Ciphers=+aes128-cbc,aes256-cbc,3des-cbc \
  "$IMM_USER@IMM_ADDR" '<command>'
```

Useful IMM CLI commands: `thermal`, `fans`, `vpd fw`, `ifconfig eth0`, `info`.

## Service control

```bash
systemctl status roc-fan-guard
systemctl enable --now roc-fan-guard      # start + on boot
systemctl restart roc-fan-guard           # after editing /etc/roc-fan-guard.conf
journalctl -u roc-fan-guard -f            # follow decisions (BOOST/QUIET transitions)
systemctl disable --now roc-fan-guard     # stop; ExecStopPost forces aggressive cooling
```

> Note: the service can take ~30-90 s to stop/restart, because both the SIGTERM handler
> and `ExecStopPost` make IMM SSH calls. That is expected.

## Reading temperatures

```bash
megacli -AdpAllInfo -aALL | grep "ROC temp"            # ROC temperature
<IMM_SSH> 'thermal'                                     # current mode + table
<IMM_SSH> 'fans'                                        # per-fan PWM %
ipmitool sensor list | grep -iE 'ambient|RAID RR'       # ambient / RAID rear ambient
```

## Manual thermal profiles

```bash
# Aggressive (cool/loud):
<IMM_SSH> 'thermal -mode performance'
<IMM_SSH> 'thermal -table 1000005D 3'

# Quiet:
<IMM_SSH> 'thermal -table 1000005D 0'
<IMM_SSH> 'thermal -mode normal'
```

(The guard manages these automatically; only do it by hand if the guard is stopped.)

## Recovering from jammed fans / thermal runaway

If the ROC is climbing toward danger and the fans will not respond to the `thermal`
commands (e.g. after someone used raw IPMI fan control), **cold-reset the BMC**:

```bash
ipmitool mc reset cold
```

The BMC reboots in ~75 s; during the reboot the fans go to **full-speed failsafe**
(rapid cooling), then the BMC reasserts its configured mode. The host and running VMs
are **not** affected by a BMC reset. After it comes back, re-run the aggressive profile
(a cold reset returns the IMM to its default mode) and confirm the guard is active.

## After a full AC power loss

A cold power cycle can reset the IMM thermal mode and NIC settings to defaults. The
`roc-fan-guard` service is `enabled` and will take over on boot, but verify:

```bash
systemctl is-active roc-fan-guard
<IMM_SSH> 'thermal'        # guard should have set normal+table0 (quiet) once cool
<IMM_SSH> 'ifconfig eth0'  # re-apply dedicated/static IMM network config if it reset
```

## Threshold tuning (flapping)

Symptom: fans audibly surge up/down every few minutes = normal load is riding the boost
trigger. Fix in `/etc/roc-fan-guard.conf`:

- Lower `ROC_LOW` (e.g. 63 -> 57) to widen the hysteresis band — fewer, longer cycles.
- If it still flaps under sustained heavy load, pin the aggressive profile instead
  (`systemctl disable --now roc-fan-guard`, then set `performance` + `table 3`) — that
  load genuinely needs the constant airflow.

Then `systemctl restart roc-fan-guard`.
