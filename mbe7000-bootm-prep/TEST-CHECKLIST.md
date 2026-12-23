# Hardware-session checklist (bricked MBE7000 + eMMC writer)

Do not start until the eMMC writer is verified on a disposable dump. Nothing
here is safe on a production node.

> **2026-12-23 update:** see
> `HARDWARE-TEST-LEARNINGS-2026-12-23.md` before using this checklist. The
> generic-`bootm` bypass is now hardware-proven, but the first image had a
> rootfs built without all `bin/` directories and left the spare without
> network or recovery. Use `built-fixed/`, extract and inspect the rootfs
> before flashing, and ensure UART RX or eMMC recovery exists before changing
> `bootcmd`.

## 0. Before touching the board

- [ ] Read `README.md` and `appsbl-bootm-findings.md`.
- [ ] Confirm the test unit is the bricked board, not `.1`/`.158`.
- [ ] Have a known-good eMMC read/write path and a verified full-disk backup
      (or at least p3/p4, p18/p19, p21, p28–p31).
- [ ] Have serial TX connected for observation.

## 1. Read the unit's state

- [ ] Dump raw `u_env` p21 (256 KiB). Keep it untouched as `p21.raw`.
- [ ] Parse `p21.raw`: confirm `boot_part` (1 = stock slot A, 2 = stock slot B)
      and `ethaddr`. Do not assume the master's values.
- [ ] Dump `BOOTCONFIG` p3/p4 (256 KiB each) and note the primaryboot bytes
      (offset 128 = HLOS, 148 = rootfs; 0 = A, 1 = B).
- [ ] Optional: dump p28–p31 for a full stock-slot image backup.
- [ ] Verify the board is the retail MBE7000 layout (GPT p18 APPSBL, p21 u_env,
      p28/p30 HLOS, p29/p31 rootfs).
- [ ] Revive with the unit's own stock env (`bootcmd=bootipq`, correct
      `boot_part`) and confirm the stock firmware boots. Do not proceed until
      this works; it proves the writer/recovery path and the stock slot.

## 2. Build and verify the bootm image

- [ ] Build target `linksys_mbe7000_bootm` (see `README.md`).
- [ ] Verify the container `/build` copy has all source `bin/` dirs (diff
      against `/work` for `package/`, `target/`, `tools/`).
- [ ] Run `python3 check_image.py <factory.bin>`; require exit 0. This now
      also lists the squashfs (via `unsquashfs`/`7z`) and FAILS if any of
      `bin/board_detect`, `bin/config_generate`, `bin/ipcalc.sh`,
      `etc/board.d/02_network`, `usr/bin/mbe7000-bootslot`,
      `usr/bin/mbe7000-led`, `usr/sbin/mbe7000-ledd`, `usr/sbin/mkfs.f2fs`,
      `usr/sbin/fsck.f2fs` are absent (the 2026-12-23 stripped-build gap). Do
      not pass `--no-rootfs-check` before a real flash.
- [ ] Confirm offset 0 is `d00dfeed`, offset 0x800000 is `hsqs`.
- [ ] Confirm `.config`/manifest include `mkf2fs f2fsck kmod-fs-f2fs` (or the
      chosen overlay filesystem tools + kernel module).
- [ ] Record the SHA-256 of the factory image and its two regions.
- [ ] Before writing, confirm a real recovery path exists: UART RX or eMMC
      access. A kernel that boots with broken userspace/network is NOT a clean
      `bootm` failure and will not fall back under `run bootpartN || bootipq`.
- [ ] Keep a UART TX capture running before the reboot; keep the log file.

## 3. Write the inactive slot only

Assume stock is slot B (`boot_part=2`); if the unit is the reverse, mirror the
slot numbers and use the slotB env template with `boot_part=1`.

- [ ] Write factory.bin first 8 MiB to p28 (slot A kernel).
- [ ] Write factory.bin from 8 MiB to p29 (slot A rootfs).
- [ ] Read back and verify the magics and SHA-256.
- [ ] Do not touch p30/p31 (stock) or p3/p4 (BOOTCONFIG).

## 4. Build and write the test env

Prefer the **conditional** `bootcmd` that honors BOOTCONFIG/`boot_part`, not a
hardcoded `run bootpartN`. The hardcoded form left the 2026-12-23 spare
unrecoverable: the manual power-cycle flip (confirmed to work) synced
`boot_part` but the hardcoded `bootcmd` still booted the broken slot. The
conditional form makes "power-cycle a few times" a complete tool-free recovery.

- [ ] **BRICK-RISK GATE: prove `if`/`test` runs on this U-Boot first.** The
      `test` command and `if/fi` are UNVERIFIED on this vendor build (only
      `run`/`&&`/`||`/`;` are proven). On a RECOVERABLE unit (UART RX or eMMC),
      type the exact `bootcmd` string at the U-Boot prompt and confirm it
      branches — do NOT write it to an unrecoverable unit until it has run once.
- [ ] Start from the unit's own `p21.raw`, not the master template.
- [ ] For stock in Slot A / OpenWrt in Slot B, set `boot_part=2` and the
      conditional `bootcmd`, keeping the unit's `ethaddr`:
      `python3 mkenv.py p21.raw env --from-blob --name u_env_unit_cond.bin --set 'boot_part=2' --set 'bootcmd=if test "$boot_part" = "1"; then bootipq; else run bootpart2 || bootipq; fi'`
      (mirror for the reverse slot: boot OpenWrt in A with
      `bootcmd=if test "$boot_part" = "1"; then run bootpart1 || bootipq; else bootipq; fi`).
      A master-derived reference is checked in as `env/u_env_master_cond_slotB.bin`.
- [ ] Verify the blob (`--verify-only`) and record its SHA-256.
- [ ] Write the 256 KiB blob to p21 offset 0.
- [ ] Read back p21 and verify the CRC and `bootcmd`.
- [ ] After install, set BOOTCONFIG/`boot_part` to the OpenWrt slot so the
      conditional `bootcmd` selects it (and a count-flip can select stock back).

## 5. Boot and observe

- [ ] Power on with TX serial attached.
- [ ] Record the full log.
- [ ] Expected success: `## Loading kernel from FIT`, arm64 switch, OpenWrt
      banner, rootfs mount.
- [ ] Expected clean failure: `Bad Magic`/auth error, then `bootipq` fallback to
      the stock slot. No persistent damage; restore p21 if desired.
- [ ] Hang/panic: no automatic fallback. Power off, restore `p21.raw` with the
      writer, verify, power-cycle.

## 6. After a successful boot

- [ ] Record the exact image/env that booted.
- [ ] Do not run `sysupgrade` yet: a fixed `run bootpart1` always boots slot A.
- [ ] Design a slot-selecting `bootcmd` (read `boot_part`/BOOTCONFIG) before
      relying on OpenWrt's A/B upgrade.
- [ ] Keep the stock slot and the raw p21 backup until the slot-selecting
      bootcmd is proven.
