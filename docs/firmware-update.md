# Firmware update notes (x3650 M5 / IMM2 / UEFI / DSA)

Bringing an x3650 M5 (machine type 5462) current from its original 2015 firmware.
This is the part that actually fixes the crash root cause; the fan guard is the
noise optimization on top.

## Versions

| Component | Original (2015) | Updated to |
|-----------|-----------------|------------|
| IMM2 (BMC) | 1.72 (TCOO10H) | **5.90 (TCOO60A)** |
| UEFI | 1.10 (TCE106K) | **3.70 (TCE156A)** |
| DSA (diagnostics) | 10.2 (DSALA8) | **10.8 (DSALB8A)** |

Update chains (each component steps through prerequisites — do not skip):

- **IMM2:** 1.72 -> 3.75 -> 5.50 -> 5.90
- **UEFI:** 1.10 -> 1.20 -> 3.70  (UEFI 3.70 requires a minimum of UEFI 1.20 **and**
  IMM2 3.75 already present)
- **DSA:** -> 10.8

> UEFI versions **below 1.20** have a special stepping note (Lenovo HT118508). Review it
> before flashing UEFI from a very old baseline.

## The tooling catch-22

Lenovo XClarity Essentials **OneCLI / UpdateXpress 5.2** cannot talk to IMM2 firmware
1.72: it needs **Redfish (tcp/443)** or **CIM-HTTPS (tcp/5989)**, both of which the old
IMM doesn't serve (Redfish didn't exist yet; the secure web server was off). The IMM2
CLI on 1.72 can only toggle IPMI, not enable those interfaces. So the modern tool is
*newer than the firmware it would update.*

**Workaround:** flash the IMM2 first via the **IMM2 web GUI** (Server Management ->
Server Firmware -> Update Firmware), uploading the `.upd` image extracted from each
update package. The IMM2 web update is OS-independent, flashes the inactive bank, and
requires explicit activation (bank-safe). Once IMM2 is at 5.90, Redfish is available and
OneCLI works normally for anything else.

### Extracting the `.upd` from a package

The downloaded `.uxz` (or `.bin`) packages are ZIP archives containing the firmware
image plus metadata:

```
unzip -o lnvgy_fw_imm2_tcoo60a-5.90_anyos_noarch.uxz   # -> imm2_tcoo60a-5.90.upd
unzip -o lnvgy_fw_uefi_tce156a-3.70_anyos_32-64.uxz    # -> *.upd
```

Upload the `.upd` to the IMM2 web GUI.

## Sequencing (downtime)

- **IMM2 updates need NO host downtime** — the BMC reboots independently of the host;
  VMs keep running. (~3-5 min per step; the IMM web server takes a couple extra minutes
  to re-initialize after each restart — a cached "web server initializing" page is
  normal, hard-refresh it.)
- **UEFI updates require a host reboot** to apply at POST. On a large-memory config the
  POST/memory-training can take **20-30 minutes per reboot** — budget for it.
- **DSA flashes to the IMM** (no host reboot).

Always flash to the **primary** bank (the IMM auto-preserves the previous image in the
backup bank for rollback). Flashing the backup bank just leaves the new image unused.

## Gotchas worth knowing

- A cold BMC reset (or some updates) can reset the IMM **thermal mode** back to default
  and the **network/NIC mode** to default — re-apply your settings afterward.
- If your only remote path into the management subnet runs through a VM **on the host
  being flashed** (e.g. a Tailscale subnet-router VM), a host reboot for UEFI will cut
  your access to both the host and the IMM. Make sure you have a host-independent path
  (direct LAN, or a separate always-on subnet router) before taking the UEFI downtime.
- After updating, re-evaluate cooling — the whole point of the firmware fix is that the
  controller's fan management now works, which is what makes the quiet `roc-fan-guard`
  profile safe to run.
