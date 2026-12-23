# MBE7000 generic-`bootm` test prep

Status (2026-12-23): **the generic-`bootm` secure-boot bypass is hardware-proven
on retail spare `59A10M27E01946`.** U-Boot loaded the bare FIT from Slot B,
verified its hashes, jumped via the AArch64 monitor, and OpenWrt 6.18.38
booted and mounted the squashfs root. The first image was unusable in
userspace because the container build copy had stripped every `bin/` directory
(missing `board_detect`, `config_generate`, `ipcalc.sh`, MBE7000 scripts, and
F2FS overlay tools), leaving no network and no software recovery path on the
spare. The corrected image is in `built-fixed/`; see
`HARDWARE-TEST-LEARNINGS-2026-12-23.md` for the full incident report, log
evidence, recovery analysis, and the proposed conditional-`bootcmd` +
health-gated bootcount design for future runs.

Original context: the retail APPSBL's secure-boot fuse gate is inside
`bootipq`, not inside generic `bootm` (see `appsbl-bootm-findings.md`). This
directory contains the pieces for the hardware test and the learnings from the
first run.

## Contents

| Path | Purpose |
|---|---|
| `appsbl-bootm-findings.md` | Address-level proof: `bootm` has no fuse guard; arm64 `Image` magic is routed to the AArch64 monitor |
| `mkenv.py` | Build/verify a 256 KiB `u_env` image (`[CRC32 LE][key=val\0…]`, zero-padded) |
| `check_image.py` | Verify factory.bin layout: FIT at 0, 8 MiB pad, `hsqs` at 0x800000 |
| `fetch-built-image.sh` | Copy the built factory/initramfs out of the build volume and verify |
| `TEST-CHECKLIST.md` | Step-by-step hardware-session checklist |
| `BUILD-NOTES.md` | Exact macOS build setup, including the `CPATH` trap |
| `env/u_env_master_stock.bin` | Master template restore: `bootcmd=bootipq`, `boot_part=2` |
| `env/u_env_master_bootm_slotA.bin` | Master template test: `bootcmd=run bootpart1 \|\| bootipq`, `boot_part=2` |
| `env/u_env_template_bootm_slotB.bin` | Mirror template: `bootcmd=run bootpart2 \|\| bootipq`, `boot_part=1` (only when stock is slot A) |
| `env/u_env_master_cond_slotB.bin` | **Preferred** conditional template: `bootcmd=if test "$boot_part" = "1"; then bootipq; else run bootpart2 \|\| bootipq; fi`, `boot_part=2`. Honors BOOTCONFIG so the confirmed manual power-cycle flip actually recovers to stock. Regenerate from the target unit's own p21 before writing. |
| `patches/0001-ipq95xx-add-bootm-test-target.patch` | Adds `linksys_mbe7000_bootm` (bare FIT, no `mbn-wrap`) |

The target is already applied in `target/linux/qualcommbe/image/ipq95xx.mk`.
Revert it with `git checkout -- target/linux/qualcommbe/image/ipq95xx.mk`
(this does not touch the documentation edits).

## Built artifacts

### Corrected image — `built-fixed/` (2026-12-23, not yet hardware-tested)

Rebuilt after restoring all missing `bin/` directories in the container copy
and adding `mkf2fs f2fsck kmod-fs-f2fs` to the MBE targets. Verified to contain
`/bin/board_detect`, `/bin/config_generate`, `/bin/ipcalc.sh`,
`/usr/bin/mbe7000-bootslot`, `/usr/bin/mbe7000-led`, `/usr/sbin/mbe7000-ledd`,
`/usr/sbin/mkfs.f2fs`, `/usr/sbin/fsck.f2fs`, and `kmod-fs-f2fs`;
`check_image.py` passes.

| File | Size | SHA-256 |
|---|---|---|
| `built-fixed/openwrt-qualcommbe-ipq95xx-linksys_mbe7000_bootm-squashfs-factory.bin` | 21,430,272 B | `2351b7b10dff906523dbf51f36300237e036e0a397304865adfc239cf6e19f54` |
| `built-fixed/openwrt-qualcommbe-ipq95xx-linksys_mbe7000_bootm-initramfs-uImage.itb` | 21,665,700 B | `b4f3e37b08f444d6f4bc5c656ac02ecd35d3375c35cdb3ba8e475e9dd2b7e39a` |

Factory regions: kernel 8 MiB SHA-256
`2e268db8cb775e275930cac7031926778e307981e630f89510d8e373c6df6f16`;
rootfs 13,041,664 B (3,184 × 4 KiB) SHA-256
`5d5b40ed76f4afaf80237fe3338d57431c6ffb3291101a5fbe48d141d1e69919`.

### Original broken-rootfs image — `built/` (2026-11-29, used in first test)

Built in an arm64 Debian 12 container on a case-sensitive ext4 copy of the
tree, target `linksys_mbe7000_bootm`. **Do not flash this image**: its rootfs
lacks the base-files/target `bin/` scripts and F2FS tools.

| File | Size | SHA-256 |
|---|---|---|
| `built/openwrt-qualcommbe-ipq95xx-linksys_mbe7000_bootm-squashfs-factory.bin` | 21,299,200 B | `4eb82ba9193ac14c7713bdcbdca995dd52bad3a11bbdb30e5aecb762d6fd67a6` |
| `built/openwrt-qualcommbe-ipq95xx-linksys_mbe7000_bootm-initramfs-uImage.itb` | 21,517,400 B | `c0de5aa18e493af50193303183c4574df7fb2cf2273ba27bafe18ece17ab170f` |

Original factory layout (verified by `check_image.py` and by parsing the FIT;
those layout checks did **not** inspect rootfs contents — the 2026-12-23
failure):

- offset 0: FIT, totalsize 6,022,528 B (`d00dfeed`)
- offset 0x800000: squashfs rootfs (`hsqs`)
- FIT `config@1`: default, `kernel = "kernel-1"`, `fdt = "fdt-1"`
- `kernel-1`: `arch=arm64`, `os=linux`, `compression=gzip`, load/entry
  `0x41000000`, 5,985,730 B gzip payload at FIT offset `0xe8`
- decompressed kernel: 15,124,488 B, magic `ARMd` at offset `0x38`
  (the exact check the retail `bootm` AArch64 path performs)
- `fdt-1`: 35,390 B, arch arm64

Initramfs FIT: totalsize 21,517,400 B, `config@1`, arm64, gzip kernel at
load/entry `0x41000000` with the initramfs embedded in the kernel.

Full build notes and container commands: `BUILD-NOTES.md`.

## Env blob facts

**These are master-derived templates, not universal recovery images.** They
carry the master's `boot_part=2` slot state and `ethaddr`. For the bricked unit,
dump its raw p21 first and use that as the base; only change `bootcmd` (and
`boot_part` if its stock slot is A). Writing the master's slot state to a unit
whose stock rootfs is in slot A would make `bootipq` boot the wrong slot.

- Partition: `u_env` (GPT p21), 512 sectors = 256 KiB. GPT start LBA 24098
  (byte `0xBC4800` on the tested layout, but address it by partition name).
- Format: 4-byte little-endian CRC32 over the following 0x3FFFC bytes, then
  NUL-terminated `key=value` strings, zero-padded to 0x40000.
- The blobs are reconstructed from the live `fw_printenv` output. They are
  semantically identical to the current env, not guaranteed byte-identical.
  Before any write, dump the raw p21 and keep that as the primary backup.
- The blobs contain the master's `ethaddr=00:03:7f:ba:db:ad` (the QCA default;
  the boot log shows the ART MAC was invalid). For the bricked unit, prefer its
  own raw p21 backup and only change `bootcmd`. If you must start from these
  blobs, override `ethaddr` with the target's value (or leave it if the unit
  also uses the default):
  `--set ethaddr=00:03:7f:xx:xx:xx`.
- `u_env_master_bootm_slotA.bin` keeps `boot_part=2`, so if `run bootpart1` fails
  cleanly, `bootipq` falls back to the intact stock slot B. This is the intended
  first test: OpenWrt goes to the inactive slot A (p28/p29); stock stays on B
  (p30/p31).
- `u_env_template_bootm_slotB.bin` is the mirror case: stock on slot A
  (`boot_part=1`), OpenWrt on slot B, `bootcmd=run bootpart2 || bootipq`.
  It is not the master's slot state; use it only after confirming the unit's
  stock slot is A.
- `u_env_master_stock.bin` restores `bootcmd=bootipq` with the master's
  `boot_part=2` state. For a different unit, prefer its raw p21 backup, or
  regenerate from that unit's env text with `--set boot_part=<n>`.

Regenerate or verify:

```
python3 mkenv.py env/MBE7000_uboot_env_source.txt env \
    --name u_env_master_bootm_slotA.bin --bootcmd 'run bootpart1 || bootipq'
```

The script reads back its own output, checks the CRC with `zlib.crc32`, and
round-trips every key/value. To start from a raw p21 dump instead of the text
template, add `--from-blob`:
`python3 mkenv.py p21.raw env --from-blob --name u_env_unit_test.bin --set 'bootcmd=run bootpart1 || bootipq'`.

## Build the bare-FIT test image

The new target is `linksys_mbe7000_bootm` (menuconfig: *Linksys MBE7000
(bootm test)*). It is identical to `linksys_mbe7000` except the kernel FIT is
not wrapped in the Qualcomm ELF/MBN container.

```
cd ~/openwrt
make menuconfig
# Target: Qualcomm Atheros IPQ95xx (qualcommbe)
#   -> Linksys MBE7000 (bootm test)
# Target Images -> [*] Build initramfs image   (optional, for RAM-only test)
make -j$(sysctl -n hw.ncpu) V=s
```

Expected artifacts under `bin/targets/qualcommbe/ipq95xx/`:

- `*linksys_mbe7000_bootm*squashfs-factory.bin` — bare FIT + rootfs.
- `*linksys_mbe7000_bootm*initramfs-uImage.itb` — FIT with embedded initramfs
  (if `CONFIG_TARGET_ROOTFS_INITRAMFS=y`), for `tftpboot` + `bootm` without
  writing flash.

Verify the factory layout before writing:

```
xxd -l 4 factory.bin                 # d0 0d fe ed
xxd -s 0x800000 -l 4 factory.bin     # 68 73 71 73 ("hsqs")
```

## Hardware test options

### A. Serial RX works (best; no flash/env write)

At the U-Boot prompt:

```
tftpboot $loadaddr <initramfs-uImage.itb>
bootm $loadaddr#config@1
```

A power-cycle restores `bootcmd=bootipq`; nothing persistent changes. This is
the safest possible first test.

### B. eMMC writer (when the bricked unit is available)

1. Read and save the raw p21 (256 KiB) first. Keep it as the primary env
   backup; if you also want a full stock-slot backup, dump p28–p31 as well.
   Use the unit's own raw p21 as the base for the test env, not the master
   template, unless its `boot_part`/`ethaddr` are known to match.
2. Revive with the stock env (`bootcmd=bootipq`, correct `boot_part`) and
   confirm the stock firmware boots. Do not proceed until the writer/recovery
   path is proven.
3. Write OpenWrt to the **inactive slot A** only:
   ```
   dd if=factory.bin of=/dev/mmcblk0p28 bs=4M count=2
   dd if=factory.bin of=/dev/mmcblk0p29 bs=4M skip=2
   ```
   Verify the first 8 MiB has the FIT magic and the rootfs starts with `hsqs`.
   Do not touch p30/p31 (stock slot B) or BOOTCONFIG.
4. Write `env/u_env_master_bootm_slotA.bin` to p21 (offset 0, 0x40000 bytes).
5. Power on with serial TX attached. Expected outcomes:
   - `## Loading kernel from FIT` + OpenWrt boot → bypass works.
   - `Bad Magic` / auth error → clean failure; `|| bootipq` should fall back to
     stock slot B.
   - Hang/panic → no automatic fallback; restore p21 from its raw backup via
     the writer and power-cycle. The master stock template is only a fallback
     if the unit's `boot_part`/`ethaddr` match.
6. After a successful OpenWrt boot, record the slot state before anything else.
   Note that a fixed `bootcmd=run bootpart1` always boots slot A; OpenWrt's A/B
   sysupgrade will not switch slots automatically. Plan a slot-selecting
   `bootcmd` (read `boot_part`/BOOTCONFIG) before using sysupgrade.

## 2026-12-23 hardware test result

Tested on spare serial `59A10M27E01946` (slot A stock, slot B inactive):
`built/...factory.bin` was written to p30/p31 and `bootcmd` changed to
`run bootpart2 || bootipq`; UART TX log (`logs/uart-boot-2026-12-23.log`)
shows U-Boot loaded/verified the bare FIT, printed `Jumping to AARCH64 kernel
via monitor`, and OpenWrt 6.18.38 mounted the squashfs root on p31. Userspace
failed because the image was missing `board_detect`/`config_generate`/MBE7000
`bin` scripts and F2FS tools; the spare has no network or UART RX recovery.
See `HARDWARE-TEST-LEARNINGS-2026-12-23.md` for full details, the corrected
image, preflight checklist, and the proposed conditional `bootcmd` design.

## Safety constraints

- Do not run this on the live master `.1` or the satellite `.158`.
- Keep the stock slot intact; the test writes only the inactive slot.
- `|| bootipq` only catches a clean non-zero return. It does not catch a hang
  or kernel panic.
- Serial RX is not routed on the retail board, so the eMMC writer is the only
  recovery if the new `bootcmd` hangs.
- Never write p21 without a verified raw backup.
