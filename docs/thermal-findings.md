# Thermal findings & root-cause analysis

Hardware: **Lenovo System x3650 M5** (machine type 5462), **ServeRAID M5210**
(LSI/Broadcom **SAS3108 "Invader"**, PCI `1000:005D`), managed by an **IMM2** BMC.

## Symptom

Recurring host hard-locks under load, frequently with no kernel panic captured.
The RAID controller event log showed repeated code `0x1f9` events
("temperature within normal range, full operation restored") paired with cache-policy
flips — i.e. the controller was repeatedly entering and leaving a thermal-protection
state. Combined with the kernel softdog watchdog, a thermal stall on the controller
would freeze I/O long enough to trip the watchdog and lock the box.

## Root cause

The SAS3108 RAID-on-Chip (ROC) runs hot, and **older IMM2 firmware did not drive the
fans hard enough for this controller**. Under sustained I/O the ROC reached ~77 C and
triggered a thermal **Online Controller Reset (OCR)**.

This is a **documented, fixed firmware bug.** The IMM2 changelog (later firmware)
lists, among others:

- **v5.11** — *"Fixed a problem where RAID temperature may become too high and cause
  the RAID controller to enter low performance mode."*
- **v5.30** — *"fan speed control may not be sufficient for rear HDD configuration"*
  and *"CPU may hit high temperatures in some corner cases."*
- **v5.61 / v5.60** — *"fan speed control may not be sufficient for ML2 configuration
  on x3650 M5."*
- **v3.50** — *"fans continue to run at high speed after temperature returns to normal
  on x3650 M5"* and *"added support for updating the thermal fan tables on the x3650 M5."*

In other words, the exact failure mode (insufficient ROC cooling, especially with an
ML2 mezzanine NIC and rear-HDD cages) was fixed across the IMM2 5.x line. Updating the
firmware is the real fix; this guard is the noise-optimization on top.

## The IMM thermal control surface

The IMM2 CLI exposes:

```
thermal -mode <normal | performance | minimal | efficiency | custom>
thermal -table <vendorID_deviceID> <0-3>
```

- `-mode performance` raises the overall fan floor.
- `-table 1000005D 3` applies the most aggressive **alternate cooling table** for the
  SAS3108 specifically (vendor `1000`, device `005D`).
- `-table 1000005D 0` disables the alternate table (quietest).

## Measured behavior (post firmware update, IMM2 5.90)

Single-host, ~14 production VMs. Approximate steady-state values:

| Profile | Fans | ROC (light load) | ROC (heavy I/O) |
|---------|------|-------------------|-----------------|
| `performance` + `table 3` | ~60% | ~58-59 C | ~59-63 C |
| `normal` + `table 2` | ~58% | ~58 C | — (≈ as loud as table 3) |
| `normal` + `table 0` | ~40% | ~65-68 C | ~68-69 C |

Dynamic rates (at `table 0`, ~40% fans, under load):

- **Rise:** ~6.5 C/min
- **Fall (recovery at `table 3`):** ~1.4 C/min (≈4.5x slower than the rise)
- **Overshoot on quiet->boost switch:** ~3 C (fans take ~30 s to spin up)

Key observations that shaped the guard design:

1. **`table 0` does not ramp fans with temperature** — it is a fixed ~40% floor. It
   holds ~65-68 C on this firmware (safe), but provides no active response if
   conditions get hotter. Hence the external guard with a boost threshold.
2. **`table 2` is not a useful middle ground** — it sits at ~58% fans, essentially as
   loud as `table 3`. The practical choice is binary: quiet `table 0` vs aggressive
   `table 3`.
3. Because recovery is much slower than the rise, the guard uses a **wide hysteresis
   band** to avoid flapping (boost at 70 C, relax at 57 C by default).

## What NOT to do: raw IPMI fan control

Direct raw fan override was tested and is **unsafe on this hardware**:

```
ipmitool raw 0x3a 0x07 <zone> <pwm>     # DO NOT USE
```

- **Sticky** — once set it does not auto-revert; a dead controller leaves fans frozen.
- **Does not track temperature** — set-and-forget; ROC runs away if load rises.
- **Non-deterministic encoding** — the same byte produced different PWM at different
  times; it also caps around the same ceiling as the supported profile anyway.
- **Can jam** — reached a state where neither re-sending raw commands nor changing the
  `thermal` mode would move the fans; only an `ipmitool mc reset cold` (BMC cold reset)
  recovered it (fans go to full-speed failsafe during the BMC reboot, host unaffected).

Use the IMM `thermal` profile API (what this guard does). It is the supported path.
