# MBE7000 spare hardware test — learnings and incident notes (2026-12-23)

Status: **generic-`bootm` secure-boot bypass PROVEN on retail hardware; this
spare is currently unreachable due to a rootfs build-copy bug.** Stock slot A,
BOOTCONFIG, APPSBL, and the eMMC are intact; only slot B (OpenWrt) and `u_env`
p21 were changed. The unit needs UART RX or eMMC access to recover/retry.

Test unit: spare MBE7000 (model `MBE70`), serial `59A10M27E01946`,
stock firmware `1.0.14.216607`, standalone master, fused (`qfprom/authenticate=1`).

Artifacts directory for this test:

- `built/` — original (broken-rootfs) images used in the test.
- `built-fixed/` — corrected images (not yet hardware-tested).
- `logs/uart-boot-2026-12-23.log` — first boot with UART capture.
- `logs/uart-boot-reset-held-2026-12-23.log` — power-on with reset button held
  (same behavior; no bootloader recovery mode triggered).

---

## 1. Executive summary

### What worked

- The retail APPSBL generic `bootm` has **no secure-boot fuse guard**.
- U-Boot loaded the bare FIT from **Slot B** (`0:HLOS_1` p30, block
  `0x0010ea22` = 1,108,514, 16384 blocks = 8 MiB), verified its FIT
  `crc32+sha1` hashes, uncompressed the arm64 kernel, and transferred control
  through the AArch64 monitor path.
- OpenWrt Linux `6.18.38` booted on the retail fused unit and mounted the
  squashfs rootfs on `/dev/mmcblk0p31`.
- The test env was valid: CRC32 `d32464e9`, only `bootcmd` changed
  (`bootipq` → `run bootpart2 || bootipq`), `boot_part=1` and `ethaddr` kept.
- App install/rollback mechanics worked: slot B kernel/rootfs writes matched
  SHA-256 readback; restoring `p21.raw` returned `bootcmd=bootipq`.

### What failed

- OpenWrt userspace was missing base-files and target scripts because the
  container build source had **every `bin/` directory stripped** during the
  `/work` → `/build` copy.
- Missing from the squashfs rootfs:
  - `/bin/board_detect`
  - `/bin/config_generate`
  - `/bin/ipcalc.sh`
  - `/usr/bin/mbe7000-bootslot`
  - `/usr/bin/mbe7000-led`
- Also missing: `mkfs.f2fs`, `fsck.f2fs`, and `kmod-fs-f2fs` (the target
  default package list selected only `e2fsprogs`/`kmod-fs-ext4`, while fstools
  chooses F2FS for overlay partitions with >100 MiB free).
- Consequences on boot:
  - preinit could not create `/tmp/board.json`;
  - `config_generate` never created `/etc/config/network` or `/etc/config/system`;
  - netifd had no LAN/WAN configuration, so `lan1..lan4` and `wan` stayed
    `(uninitialized)` with random MACs;
  - overlay on `/dev/loop0` failed (`mkfs.f2fs: not found`) and fell back to a
    tmpfs overlay;
  - no IP address, no SSH, no JNAP, so the app’s reboot poll timed out.

### What this means for recovery

- The spare currently boots the broken OpenWrt from Slot B on every power-on.
- `bootcmd=run bootpart2 || bootipq` ignores `BOOTCONFIG`/`boot_part`; U-Boot’s
  auto-recovery cannot redirect it to Slot A.
- No serial RX (TX-only capture) and no eMMC writer are available.
- Holding the reset button during power-on did **not** change U-Boot behavior
  (verified in `logs/uart-boot-reset-held-2026-12-23.log`).
- Therefore there is **no software recovery path from the Mac** for this unit.
  Recovery requires UART RX, direct eMMC access, or hardware rework; otherwise
  the spare is unrecoverable in its current state.

---

## 2. Test timeline

1. Built `linksys_mbe7000_bootm` in container `owrt-build`; copied artifacts to
   `mbe7000-bootm-prep/built/`; verified FIT layout with `check_image.py`.
2. Connected Mac to the spare on the USB Ethernet adapter (`en8`).
   - macOS Internet Sharing initially captured `en8` into `bridge100`
     (`192.168.2.1`), so `192.168.1.1` timed out. Turning Internet Sharing off
     and bouncing the network service restored `en8` to `192.168.1.224`.
3. Verified unit identity/role with JNAP: serial `59A10M27E01946`, master.
4. Read-only audit:
   - `bootcmd=bootipq`, `boot_part=1`, `boot_part_ready=3`, `auto_recovery=yes`;
   - `qfprom/authenticate=1`;
   - p18 APPSBL SHA-256 matched the tested build;
   - BOOTCONFIG p3/p4 raw bytes at 128/148/168 were all `0` (Slot A active);
   - `/proc/boot_info` `upgradepartition` = `0:HLOS_1` / `rootfs_1`;
   - inactive target = Slot B: p30 (8 MiB) and p31 (500 MiB).
5. App `prepare_install` downloaded raw `p21.raw`, `p3.raw`, `p4.raw` in 32 KiB
   base64 chunks, verified sizes/CRCs/slot bytes, and generated `env-test.bin`.
6. CLI pre-test:
   - installed firmware + env-test to Slot B, readback passed;
   - confirmed fresh audit showed `bootcmd=run bootpart2 || bootipq`;
   - restored stock p21; confirmed `bootcmd=bootipq` again.
7. Rebuilt/restarted Tauri app with 5-step flow
   (Connect → Check → Firmware → Install → Test boot).
   - First app connection hit a role-lookup race/unknown and UI mislabeled it
     “satellite”; fixed with retries and explicit unknown handling.
   - Connection succeeded on retry (logged in
     `~/Library/Application Support/mbe7000-tool/connect.log`).
8. User ran app flow: Back up & prepare → Install to Slot B → Restart.
   - App reported install/readback complete; after reboot it timed out after
     2 minutes because OpenWrt had no network.
9. Connected USB-serial TX from router to adapter RX at 115200 8N1.
   - Interactive `tio` logged the successful U-Boot → Linux boot.
   - Failures in preinit/userspace identified as missing `/bin` scripts.
10. Stopped trying software recovery; user tested power-on with reset held —
    identical boot into OpenWrt.
11. Diagnosed container source copy missing all `bin/` dirs; restored them in
    `/build`; added F2FS packages; rebuilt and verified `built-fixed/`.

---

## 3. Hardware proof: generic `bootm` bypass works

From `logs/uart-boot-2026-12-23.log`:

```text
U-Boot 2016.01 (Feb 20 2024 - 05:18:49 +0000)
CBT U-Boot ver: 7.0.25  ([IPQ9574].[SPF12.1].[CS1])

> parittion 1 is active
auto-recovery enabled:1, boot_part:1, boot_part_ready:3

#### auto_recovery ####
#### boot_count = 0 ####

Updating boot_count ... Done
Hit any key to stop autoboot:  3 ... 0

MMC read: dev # 0, block # 1108514, count 16384 ... 16384 blocks read: OK
## Loading kernel from FIT Image at 4d100000 ...
   Using 'config@1' configuration
   Trying 'kernel-1' kernel subimage
     Description:  ARM64 OpenWrt Linux-6.18.38
     Type:         Kernel Image
     Compression:  gzip compressed
     Data Start:   0x4d1000e8
     Data Size:    5985730 Bytes = 5.7 MiB
     Architecture: AArch64
     OS:           Linux
     Load Address: 0x41000000
     Entry Point:  0x41000000
   Verifying Hash Integrity ... crc32+ sha1+ OK
...
   Booting using the fdt blob at 0x4d6b57f4
   Uncompressing Kernel Image ... OK
   Loading Device Tree to 484f4000, end 484ffa3d ... OK
...
Starting kernel ...

Jumping to AARCH64 kernel via monitor
[    0.000000] Booting Linux on physical CPU 0x0000000000 [0x411fd090]
[    0.000000] Linux version 6.18.38 ... #0 SMP Thu Aug  6 21:50:39 2026
[    0.000000] Machine model: Linksys MBE7000
...
[    0.000000] Kernel command line: init=/sbin/init root=/dev/mmcblk0p31 ro rootfstype=squashfs rootwait
...
[    1.409449] VFS: Mounted root (squashfs filesystem) readonly on device 179:31.
[    1.415598] Run /sbin/init as init process
```

Key evidence:

- `MMC read ... block # 1108514` = `0x0010ea22` = env `altkern` (p30, Slot B).
- FIT loaded from RAM `0x4d100000` (`loadaddr`).
- Hash verification succeeded.
- `Jumping to AARCH64 kernel via monitor` confirms the compiled arm64 path in
  retail `bootm`.
- `root=/dev/mmcblk0p31` confirms Slot B rootfs.

This closes the previously unproven hardware question: **fused retail
MBE7000 + bare-FIT OpenWrt + `run bootpartN` via generic `bootm` boots the
kernel.**

---

## 4. Userspace failure details

From the same UART log:

```text
/etc/preinit: line 96: /bin/board_detect: not found
...
mount_root: overlay filesystem in /dev/loop0 has not been formatted yet
mount_root: no usable overlay filesystem found, using tmpfs overlay
...
sh: line 0: mkfs.f2fs: not found
...
grep: /etc/fw_env.config: No such file or directory
- generating board file -
/etc/preinit: line 8: /bin/board_detect: not found
mv: can't rename '/tmp/board.json': No such file or directory
/etc/preinit: line 11: /bin/config_generate: not found
...
qcom_ppe 3a000000.ethernet lan1 (uninitialized): GMAC1 Using random MAC address ...
qcom_ppe 3a000000.ethernet lan2 (uninitialized): ...
qcom_ppe 3a000000.ethernet lan3 (uninitialized): ...
qcom_ppe 3a000000.ethernet lan4 (uninitialized): ...
qcom_ppe 3a000000.ethernet wan (uninitialized): ...
...
[   16.279911] MTD: Attempt to mount non-MTD device "/dev/loop0"
```

Other observations:

- `ath11k` loaded and reported QCA firmware; `ath12k_pci` (QCN9274) failed MHI
  firmware load with `ERROR_CODE 0xef0a0002` / `ret -5` / probe error `-110`.
  This did not affect the wired LAN failure but must be investigated before
  expecting working Wi-Fi on a future boot.
- The squashfs root itself mounted read-only and `/sbin/init` (procd) started,
  so the FIT/rootfs partition split and bootargs were correct.

### 4.1 Root cause: container source copy stripped every `bin/` directory

Evidence from the build container (`owrt-build`):

- `/work/package/base-files/files/bin` existed with
  `board_detect`, `config_generate`, `ipcalc.sh`.
- `/build/package/base-files/files/bin` did not exist at all.
- Comparing all `bin` directories under `package/`, `target/`, `tools/` in
  `/work` against `/build` showed missing:

```text
package/base-files/files/bin
package/network/config/qos-scripts/files/usr/bin
package/network/config/wifi-scripts/files-ucode/usr/bin
target/linux/qualcommbe/ipq95xx/base-files/usr/bin
target/linux/ath79/image/bin
target/linux/ipq806x/base-files/usr/bin
```

- `tools/missing-macros/src/bin` had already been copied manually earlier
  after a previous build failure, masking the pattern.
- The actual `/build` copy had an unanchored `bin` exclusion (every directory
  named `bin` was excluded at any depth). `rsync --exclude /bin` does not do
  this on macOS or Debian (tested), so the container copy step did not match
  the documented command. **Always diff `/work` vs `/build` before building.**
- The broken rootfs APK file list (`/lib/apk/packages/base-files.list`) did not
  contain `/bin/board_detect`, `/bin/config_generate`, or `/bin/ipcalc.sh`,
  confirming they were absent at package-build time, not lost at flashing time.
- The broken image's target `usr/bin/mbe7000-bootslot` and
  `usr/bin/mbe7000-led` were also absent; `usr/sbin/mbe7000-ledd` was present
  because `usr/sbin` was not stripped.

### 4.2 Missing F2FS overlay support

- fstools chooses F2FS for an unformatted overlay if the backing device has
  `> 100 MiB` free (`F2FS_MINSIZE`). The leftover space in the 500 MiB rootfs
  partition was about 488 MiB, so it ran `mkfs.f2fs`.
- The target package list added `e2fsprogs` and `kmod-fs-ext4`, but not
  `mkf2fs`, `f2fsck`, or `kmod-fs-f2fs`; `.config` had
  `# CONFIG_PACKAGE_mkf2fs is not set`, etc.
- Result: `mkfs.f2fs: not found`, `mount_root` fell back to tmpfs overlay.
  Network configuration was the immediate failure; overlay would also have
  been non-persistent.

### 4.3 Verification gap (why it was not caught)

The existing checks verified only:

- FIT magic at offset 0, totalsize, `config@1`, kernel `arm64`/`gzip`,
  decompressed `ARMd` at `0x38`, FDT arch;
- 8 MiB kernel pad + `hsqs` squashfs magic at `0x800000`;
- env blob CRC/entries and raw backup hashes;
- partition mapping and slot consistency.

Nothing verified the **inside of the squashfs rootfs** or the package list.
`check_image.py` reported OK for the broken image. This was the direct process
failure that allowed the write.

---

## 5. Current spare state and recovery analysis

### State

- U-Boot env p21 contains the test env (`bootcmd=run bootpart2 || bootipq`,
  `boot_part=1`, unchanged `ethaddr`, etc.).
- BOOTCONFIG p3/p4: unchanged, primaryboot bytes `0/0/0` (Slot A active).
- Slot A p28/p29: stock firmware intact.
- Slot B p30/p31: broken OpenWrt image (`built/...factory.bin`).
- APPSBL p18/p19: untouched.
- `s_env` boot counter: likely reset to 0 by OpenWrt’s `/etc/init.d/bootcount`
  during the booted userspace; even if it increments, auto-recovery only flips
  BOOTCONFIG, which the fixed `bootcmd=run bootpart2` ignores.

### Why there is no software recovery now

- OpenWrt never created `/etc/config/network`; LAN/WAN netdevs are
  `(uninitialized)` and down. No IP, no SSH, no JNAP.
- UART is TX-only (router TX → adapter RX); RX is not routed/found.
- U-Boot prompt cannot be interrupted without RX; `bootdelay=3`.
- Every power-on runs the same stored `bootcmd`.
- Holding reset during power-on did nothing (second UART log identical boot).
- No eMMC writer; eMMC is soldered and glued.

### Recovery paths (hardware)

1. **Find/connect UART RX** to a USB-serial TX pin. Then at U-Boot prompt:
   - stop autoboot, run `printenv` to confirm env;
   - either `tftpboot` a fixed initramfs and `bootm`, or reflash via U-Boot
     `mmc` commands, or restore stock env/slot and power-cycle.
2. **Direct eMMC access** (probe/clip/rework) to write `p21.raw` and/or rewrite
   Slot B (`p30`/`p31`) with `built-fixed/...factory.bin`.
3. **Another spare unit** for the next test using `built-fixed/` and the new
   preflight checks.

Backups needed for recovery are on the Mac at:

`~/Library/Application Support/mbe7000-tool/backups/59A10M27E01946/`

- `p21.raw` — 262,144 B, SHA-256
  `c9115bc92c0a72d4dab46ba725a19b7a51d4dce60bfcfddea8cb65ba083ce7c7`,
  CRC32 `3efe323e`
- `p3.raw` — 262,144 B, SHA-256
  `4e3fe2e4ce32dcdb45a1e87b8afaee87916b6d55477f1ae5d4389e90f5d67230`
- `p4.raw` — 262,144 B, same SHA-256 as `p3.raw` in this dump
- `env-test.bin` — 262,144 B, SHA-256
  `b66fe7646100e6bfa30716269ddd7f41b9541ba76e421065155712e3857ed56f`,
  CRC32 `d32464e9`, 35 entries; only `bootcmd` differs from `p21.raw`.

---

## 6. Corrected image (`built-fixed/`)

Built after restoring all missing `bin/` directories into `/build` and
enabling `mkf2fs`, `f2fsck`, and `kmod-fs-f2fs`.

| File | Size | SHA-256 |
|---|---|---|
| `built-fixed/openwrt-qualcommbe-ipq95xx-linksys_mbe7000_bootm-squashfs-factory.bin` | 21,430,272 B | `2351b7b10dff906523dbf51f36300237e036e0a397304865adfc239cf6e19f54` |
| `built-fixed/openwrt-qualcommbe-ipq95xx-linksys_mbe7000_bootm-initramfs-uImage.itb` | 21,665,700 B | `b4f3e37b08f444d6f4bc5c656ac02ecd35d3375c35cdb3ba8e475e9dd2b7e39a` |

Factory image regions:

- `factory[0x000000..0x800000]`: kernel slot (8 MiB), SHA-256
  `2e268db8cb775e275930cac7031926778e307981e630f89510d8e373c6df6f16`
  (same kernel FIT as the broken image).
- `factory[0x800000..EOF]`: rootfs, 13,041,664 B = 3,184 × 4 KiB blocks,
  SHA-256 `5d5b40ed76f4afaf80237fe3338d57431c6ffb3291101a5fbe48d141d1e69919`.

Verified in the new rootfs (extracted via 7z and checked in build root):

- `/bin/board_detect`, `/bin/config_generate`, `/bin/ipcalc.sh`
- `/usr/bin/mbe7000-bootslot`, `/usr/bin/mbe7000-led`,
  `/usr/sbin/mbe7000-ledd`
- `/usr/sbin/mkfs.f2fs`, `/usr/sbin/fsck.f2fs`
- manifest packages: `mkf2fs`, `f2fsck`, `kmod-fs-f2fs`, `libf2fs6`
- `check_image.py` passes; layout still FIT at 0, 8 MiB pad, `hsqs` at
  `0x800000`.

Source changes made for the fixed build:

- `target/linux/qualcommbe/image/ipq95xx.mk`: added
  `mkf2fs f2fsck kmod-fs-f2fs` to `DEVICE_PACKAGES` for `linksys_mbe70`,
  `linksys_mbe7000`, and `linksys_mbe7000_bootm`.
- In `/build`, restored all missing `bin` dirs from `/work`, copied the updated
  `ipq95xx.mk`, removed stale `tmp/`, ran `make defconfig`, explicitly enabled
  `CONFIG_PACKAGE_mkf2fs=y`, `CONFIG_PACKAGE_f2fsck=y`,
  `CONFIG_PACKAGE_kmod-fs-f2fs=y` (the old `.config` had them explicitly
  disabled), then `FORCE_UNSAFE_CONFIGURE=1 make -j8 V=w`.
- Note: `~/openwrt` and `/Volumes/OpenWrtBuild/openwrt` are separate trees;
  edits in `~/openwrt` must be copied to the build volume/container.

Not yet hardware-tested. Do not assume success until a full boot with UART and
network is observed.

---

## 7. Future safer boot design (conditional `bootcmd`)

The original stock env on this unit had `bootcmd=bootipq` only (no `if`).
Other Linksys models use a scripted `bootcmd` referencing `auto_recovery` and
`boot_part`. U-Boot's hush shell supports `if`/`test`, and the unit already has
`bootpart1`, `bootpart2`, `boot_part`, `auto_recovery`, `boot_part_ready`.

### Why the tested bootcmd was less safe

```text
bootcmd=run bootpart2 || bootipq
```

- Always boots Slot B, ignoring `boot_part`/BOOTCONFIG.
- `|| bootipq` only catches a clean return from `run bootpart2`, not a kernel
  hang/panic/userspace failure.
- U-Boot's auto-recovery can flip BOOTCONFIG after repeated failed boots, but
  this `bootcmd` does not read BOOTCONFIG/`boot_part`, so the flip had no
  effect on which slot booted.

### Observed U-Boot auto-recovery behavior (from this unit and prior logs)

Before `bootcmd` runs, U-Boot:

1. Reads BOOTCONFIG primaryboot and prints `> parittion N is active`.
2. If `boot_part` env differs, syncs `boot_part` to the active partition and
   saves env to MMC (`#### Sync BOOTCONFIG to boot_part(1 -> 2) ####`).
3. Reads `s_env` boot counter (`#### boot_count = N ####`) and increments it
   (`Updating boot_count ... Done`).
4. If count reaches the threshold (`boot_part_ready=3` in the env), it flips
   primaryboot in both BOOTCONFIG copies (p3/p4), resets, and on the next boot
   syncs `boot_part` to the new active partition.

The sync-before-autoboot is directly logged (not inferred): see
`../MBE7000_trajectory.md:170-183`:

```text
> parittion 1 is active
auto-recovery enabled:1, boot_part:2, boot_part_ready:3
#### Sync BOOTCONFIG to boot_part(2 -> 1) ####
varname=boot_part, varvalue=1
Saving Environment to MMC... done
```

This proves BOOTCONFIG is authoritative: when the active partition and
`boot_part` disagree, U-Boot forces `boot_part` to the active partition and
persists it *before* `bootcmd` runs, so there is no window where `bootcmd` sees
the stale `boot_part`. The ping-pong-every-3-reboots failover is itself
hardware-verified (`../MBE7000_PORTING_NOTES.md:1604-1619`,
`../MBE7000_FLASHING_PLAN.md:122-127`).

### Proposed future conditional bootcmd

For stock in Slot A and OpenWrt in Slot B, and with install flipping
BOOTCONFIG/`boot_part` to Slot B so BOOTCONFIG is the single source of truth:

```text
bootcmd=if test "$boot_part" = "1"; then bootipq; else run bootpart2 || bootipq; fi
```

- `boot_part=1` → `bootipq` boots stock Slot A (authenticated MBN).
- `boot_part=2` → `run bootpart2` boots OpenWrt Slot B via generic `bootm`;
  `|| bootipq` catches only a *clean* `bootm` error return (bad magic, etc.).
- If OpenWrt fails, after 3 failed boots auto-recovery flips BOOTCONFIG back to
  A, `boot_part` syncs to 1, and `bootcmd` goes back to `bootipq`.
- Generalize for stock in Slot B / OpenWrt in Slot A accordingly, e.g.
  `if test "$boot_part" = "1"; then run bootpart1 || bootipq; else bootipq; fi`.

Generated blob (mirror layout, stock A / OpenWrt B): run
`python3 mkenv.py <unit-p21>.raw env --from-blob --name u_env_unit_cond_slotB.bin \
  --set 'boot_part=2' \
  --set 'bootcmd=if test "$boot_part" = "1"; then bootipq; else run bootpart2 || bootipq; fi'`.
A master-derived reference copy is checked in as
`env/u_env_master_cond_slotB.bin` (CRC32 verified; carries the master's
`boot_part`/`ethaddr`, so regenerate from the target unit's own raw p21 before
writing — do not write the master copy to another unit).

### Confirmed 2026-12-23: manual power-cycle forces the flip

Hand-tested on this hardware: **power-cycling the unit a few times, cutting
power after U-Boot increments the counter but *before* the kernel/userspace
`bootcount` reset at START=99, makes the count accumulate to the recovery
threshold and triggers the BOOTCONFIG flip.** This means:

- The human power-cycling *is* the health check. The automatic health-gated
  `bootcount` reset (below) is therefore **optional** for manual recovery; it is
  only needed for hands-off/unattended recovery.
- **But the flip only redirects the boot if `bootcmd` reads
  BOOTCONFIG/`boot_part`.** This is exactly why the current spare is still
  stuck: its deployed `bootcmd=run bootpart2 || bootipq` hardcodes Slot B, so
  the flip syncs `boot_part` 2→1 and then boots Slot B anyway (and `|| bootipq`
  never fires because `bootm` succeeds — only userspace is broken). Triggering
  the flip on the current spare is futile; fixing it needs a p21 rewrite via
  eMMC or UART RX.
- With the conditional `bootcmd` above, the same manual power-cycle trick is a
  **complete, tool-free recovery path** on future units: broken OpenWrt in B →
  3 early power-cycles → BOOTCONFIG flips to A → `boot_part` syncs to 1 →
  `bootipq` → stock. The single hard requirement for the next flash is therefore
  **never deploy the hardcoded `bootcmd` again**; always deploy the conditional
  one.
- The threshold is `boot_part_ready=3` (an env var, not a guess) and the
  ping-pong-every-3 failover is hardware-verified
  (`../MBE7000_PORTING_NOTES.md:1604-1619`). The remaining unproven piece is the
  `if`/`test` primitive — see the brick-risk below.

### Important caveats

- **`if`/`test` primitive — PRESENT on a sibling CBT build (2026-12-23),
  retail binary still to confirm.** A read-only dump of a Linksys **MBE70**
  (`linksys,mbe70`, p18 `0:APPSBL`, sha256
  `3f28e410130f493214f6edb8afcc81ab664446f66757d7768125bc7d8437bf4d`,
  **U-Boot 2016.01 built Oct 02 2023**, CBT `[IPQ9574].[SPF12.1].[CS1]`) was
  analyzed offline. It contains: the hush parser (`HUSH_VERSION`,
  `HUSH_NO_EVAL`); the `test` command (its `cmd/test.c` help string
  `minimal test like /bin/sh`), plus `[` and `itest`; and the **complete hush
  keyword table** `if fi then else elif for in do done while until`. So
  `if test … fi` is compiled in and supported on this CBT build.
  - **Caveat — not a 1:1 transfer to the fused retail unit.** The retail
    MBE7000 APPSBL is a *different* binary: sha256
    `03a4684a…`, built **Feb 20 2024** (same CBT line
    `[IPQ9574].[SPF12.1].[CS1]`, 4 months later). `test`/`if` are fundamental
    features extremely unlikely to be dropped between builds, but the retail
    `appsbl-bootm-findings.md` never checked for them specifically.
  - **Gate CLOSED on the real retail binary (2026-12-24).** The first-bricked
    MBE7000's eMMC was desoldered and imaged; its p18 `0:APPSBL` is
    byte-identical to the fused master/spare (sha256 `03a4684a…`, Feb 20 2024).
    Offline analysis of that exact binary confirms: hush parser present
    (`HUSH_VERSION`), the `test` command present (`minimal test like /bin/sh`,
    plus `[`/`itest`), and the complete hush keyword set
    `if fi then else elif for in do done while until`. So `if test … fi` is
    supported on the fused retail U-Boot itself — the earlier sibling-build
    (MBE70) evidence is now corroborated on the real target. The conditional
    `bootcmd` brick-risk is retired. (Live execution still can't be tested: no
    UART RX on any unit. But command + keyword presence on the exact binary is
    the decisive static proof.)
  - Reassurance (hush semantics): even if `test` were absent, an unknown command
    returns nonzero, so `if test …` would take the *else* branch
    (`run bootpart2 || bootipq`) rather than drop to the prompt — degrade, not
    brick. The only genuine brick case is hush lacking `if`/`fi` parsing
    entirely, which the MBE70 sibling build directly contradicts (full keyword
    set present). A bare `bootpartN` without `run` DID brick a unit on
    2026-07-18 (`../mbe7000_vulnerability/MBE7000_flash_attempt INCIDENT.md:321`,
    `Unknown command 'bootpart1'`): always `run bootpartN`, never bare.
- **Deploy sequencing (two landmines):**
  - The checked-in `env/u_env_master_cond_slotB.bin` is a **master-derived
    reference, not a flashable artifact**: it carries the master's `boot_part=2`
    and the QCA-default `ethaddr`. The master's stock slot is B, so writing it
    to the master would invert the slots. Always regenerate from the *target
    unit's own* raw p21 (`--from-blob`, changing only `bootcmd`, and `boot_part`
    only if that unit's stock is A), and override `ethaddr` to the unit's real
    MAC if it isn't the QCA default.
  - **Never flip BOOTCONFIG to a slot until that slot is verified to hold a
    valid bootable FIT.** If BOOTCONFIG points at an empty/garbage slot, `bootm`
    fails → `|| bootipq` tries the same slot's bare FIT as a signed MBN → auth
    fail → prompt (recoverable only via the 3-power-cycle flip, which itself
    assumes the `if`/`test` gate above is cleared). Keep BOOTCONFIG on stock A
    until slot B is proven.
- **Boot-time `if` cannot detect a hang or broken userspace.** It only picks a
  command before booting. A kernel panic leaves U-Boot out of control unless
  the watchdog/user power-cycles; repeated resets let auto-recovery work.
- **OpenWrt currently resets the boot counter unconditionally** via
  `/etc/init.d/bootcount` (START=99, writes a zero count record to `s_env`).
  In this failed boot, the kernel and init started, so the counter was reset
  even though networking was broken. For *unattended* auto-recovery to cover
  “kernel boots but system unusable”, gate/delay that reset on an actual
  network health check (e.g. LAN interface up + SSH/dropbear reachable, or a
  time-delayed service health check). For *manual* recovery this gate is not
  required: cutting power before START=99 (see the confirmed finding above)
  preserves the increment regardless.
- **Clean `bootm` failure when BOOTCONFIG points to B**: `bootipq` on the
  OpenWrt slot would fail authentication because the bare FIT is not an
  MBN-wrapped signed kernel. Do not assume `|| bootipq` is an immediate
  fallback when active slot is B; rely on auto-recovery/boot counter or test
  a dedicated fallback mechanism on a recoverable unit.
- **Don’t run `sysupgrade` yet**: OpenWrt sysupgrade will write the other slot
  (currently the stock slot) and flip BOOTCONFIG. Keep stock Slot A intact
  until the conditional boot scheme and recovery path are proven.
- Test the new `bootcmd` first with UART TX and a known recovery method. Do not
  write it on an unrecoverable unit without a dry-run/review.

---

## 8. Pre-flight checklist additions for the next attempt

Before writing ANY image:

1. **Inspect the final rootfs from the actual factory image**, not just the
   build tree:
   - slice `factory[8 MiB..]`, extract with 7z/unsquashfs;
   - verify `/bin/board_detect`, `/bin/config_generate`, `/bin/ipcalc.sh`;
   - verify `/usr/bin/mbe7000-bootslot`, `/usr/bin/mbe7000-led`,
     `/usr/sbin/mbe7000-ledd`;
   - verify `/usr/sbin/mkfs.f2fs`, `/usr/sbin/fsck.f2fs`, and
     `kmod-fs-f2fs` (or explicitly force ext4 overlay and verify `mkfs.ext4`);
   - verify `/lib/apk/packages/base-files.list` contains the base scripts.
2. **Diff container source copy against `/work`**:
   `diff <(cd /work && find package target tools -type d -name bin | sort) <(cd /build && find ... )`
   — require zero missing dirs. Also check git status/untracked edits are in
   `/build`.
3. **Check `.config` package selections** for `CONFIG_PACKAGE_mkf2fs=y`,
   `f2fsck=y`, `kmod-fs-f2fs=y` (or ext4-only overlay decision) and manifest.
4. **DONE in `check_image.py`:** it now lists the squashfs (via
   `unsquashfs`/`7z`) and FAILS (exit 1) if any required base/target file is
   missing — verified to reject `built/` and pass `built-fixed/`. Do not pass
   `--no-rootfs-check` before a real flash. Still TODO: make the app validator
   list only `built-fixed/...factory.bin` and verify its rootfs hash.
5. **Rebuild the Tauri bundle** after changing `src/core.rs` firmware paths
   (`built-fixed` path was updated in source after the last debug bundle).
6. **Ensure backup p21/p3/p4 are downloaded and hashed** before writing, as
   the app already does; keep a copy off the app data dir if possible.
7. **Have UART TX connected before reboot** and a working capture command:
   interactive `tio` works; non-interactive `nohup tio` did not log reliably.
   A working non-interactive capture used:
   `sleep 7200 | script -q /dev/null tio -b 115200 -s 1 -p none -f none -L --log-file /tmp/mbe-boot.log /dev/tty.usbserial-AB0KOS50`
   (run under `nohup`).
8. **Confirm recovery path before first flash**: UART RX, eMMC access, or
   accept that a userspace failure after kernel boot is unrecoverable.

---

## 9. Tooling / environment learnings

### macOS networking + JNAP

- **Internet Sharing** can capture the USB Ethernet adapter (`en8`) into
  `bridge100` (`192.168.2.1`), hiding the router’s `192.168.1.1`. Turn Internet
  Sharing off in System Settings → General → Sharing. If `en8` still has no IP,
  bounce the service:
  `networksetup -setnetworkserviceenabled "USB 10/100/1000 LAN" off` then `on`.
- Verify the route to `192.168.1.1` uses `en8`, not the Wi-Fi default route.
- `192.168.0.1` seen during debugging was OPNsense on the Wi-Fi/default route,
  not the spare.

### App role detection

- Earlier UI showed “satellite” when `GetBackhaulInfo` failed/timed out
  transiently (`role=unknown`), because the UI treated any non-master as
  satellite. Fixed in `core.rs` to retry up to 4 times (20s timeout) and
  return an error if unknown; UI only says satellite on an explicit
  `NotInMasterMode`.
- Connect attempts are logged to
  `~/Library/Application Support/mbe7000-tool/connect.log` without password.
  The spare logged `connect ok: role=master serial=59A10M27E01946`.

### App install/restore/reboot tests

- Backend CLI install + restore passed on hardware before the live UI run:
  - kernel p30 readback hash `2e268db8...`
  - rootfs p31 readback hash matched broken image region
    `f0e71798...`
  - env readback hash `b66fe764...`
  - restored p21 readback hash `c9115bc9...`, `bootcmd=bootipq`.
- App’s `boot_status` detects OpenWrt by reading the Dropbear SSH banner on
  port 22 (`SSH-2.0-dropbear`) and stock by JNAP serial match. Stock port 22
  was closed (`nc -z 192.168.1.1 22` failed), so detection works when OpenWrt
  network is up.
- App post-reboot polling timed out after 2 minutes because OpenWrt had no
  network; this correctly reflected no response but could not distinguish
  “kernel booted with broken network” from “kernel hang”.
- App has backups, prepare, install, restore, reboot, and boot-status commands.
  `core.rs` firmware list/selftest now point to `built-fixed/`; the debug
  `.app` bundle needs rebuilding to pick that up.

### Serial capture

- Device: `/dev/tty.usbserial-AB0KOS50`, 115200 8N1, no flow control.
- User’s interactive `tio` command worked and wrote:
  `~/mbe7000_desktop/tio_tty.usbserial-AB0KOS50_2026-12-23T20:10:37.log`.
- A plain background/non-interactive `tio` did not produce log content in this
  environment; running `tio` under `script` with a held-open stdin worked and
  wrote `/tmp/mbe-boot2.log`. Preserved logs are under `logs/`.
- First boot log: 23,830 B, SHA-256
  `599ff2f20f674bba214d5b046f5461e6c4e9da09f6907e9759038bd913c37e46`.
- Reset-held log: 23,832 B, SHA-256
  `06f69b718ad7cb91bb4e2b3b4eb42a80f7dfed66bacf1e01ea60ceae90a1cdfc`.

---

## 10. Device facts for the record (spare `59A10M27E01946`)

- Model `MBE70`, hardware `1`, description `Linksys Velop Pro 7`, firmware
  `1.0.14.216607`, standalone master.
- APPSBL p18 SHA-256
  `03a4684ab377057189263ee655c9a5c15df3c287d699ae06c6284905f8f41a4c`;
  p19 SHA-256
  `599c1bb5ffd4b87229a81958f33f1060821cd01cd7aa7ccafa0d862f4522f3f6`.
- Fuse `/sys/devices/system/qfprom/qfprom0/authenticate` = `1`.
- Stock env key values: `bootcmd=bootipq`, `boot_part=1`,
  `boot_part_ready=3`, `auto_recovery=yes`, `boot_ver=7.0.25`,
  `prikern=0x00010a22`, `altkern=0x0010ea22`, `kernsize=0x00004000`,
  `loadaddr=4D100000`, `config_name=config@1`,
  `ethaddr=00:03:7f:ba:db:ad`,
  `partbootargs=init=/sbin/init root=/dev/mmcblk0p29 ro rootfstype=squashfs rootwait`,
  `partbootargs2=init=/sbin/init root=/dev/mmcblk0p31 ro rootfstype=squashfs rootwait`.
  (p21 raw backup has 35 entries including `boot_part_ready` and `boot_ver`.)
- Partition map (relevant):
  - p3 `0:BOOTCONFIG` 256 KiB; p4 `0:BOOTCONFIG1` 256 KiB
  - p18 `0:APPSBL`, p19 `0:APPSBL_1` 768 KiB each
  - p21 `u_env` 256 KiB; p22 `s_env` 256 KiB
  - p28 `0:HLOS` 8 MiB (slot A kernel, stock)
  - p29 `rootfs` 500 MiB (slot A rootfs, stock)
  - p30 `0:HLOS_1` 8 MiB (slot B kernel, OpenWrt broken)
  - p31 `rootfs_1` 500 MiB (slot B rootfs, OpenWrt broken; overlay tail
    ~488 MiB)
  - p33 `syscfg` ext4 mounted at `/tmp/var/config` on stock
- Raw BOOTCONFIG bytes p3/p4 at offset 128 (HLOS), 148 (rootfs), 168 (WIFIFW)
  were all `0` before the test; p3.raw and p4.raw were identical in this dump.
- Slot A stock firmware and BOOTCONFIG were never written by the app.
- During the test, app wrote Slot B p30/p31 and `u_env` p21 only.

---

## 11. Open items / next steps

1. Recover or replace the spare (UART RX or eMMC access needed); current unit
   cannot be reflashed from software.
2. If recovered, restore `p21.raw` and verify `bootcmd=bootipq`, then boot
   stock Slot A to confirm recovery path.
3. Flash `built-fixed/...factory.bin` to Slot B (never Slot A) and capture
   full UART boot; verify:
   - network config generated (`/etc/config/network`, LAN 192.168.1.1);
   - F2FS overlay formatted/mounted, `/overlay` persistent;
   - socket SSH/dropbear available; app `boot_status` shows OpenWrt;
   - ath12k/QCN9274 MHI failure investigated separately (Wi-Fi not required
     for LAN install).
4. Add rootfs-content verification to `check_image.py` and/or app validator
   before any future write.
5. Design/test the conditional `bootcmd` + gated `bootcount` recovery on a
   recoverable unit before relying on it.
6. Update `MBE7000_FLASHING_PLAN.md`, `README.md`, `BUILD-NOTES.md`,
   `TEST-CHECKLIST.md`, and app docs to reflect these findings.
