# Retail MBE7000 APPSBL — generic `bootm` / AArch64 proof

Read-only analysis of the exact APPSBL dumped from a live retail unit.

- Partition: `0:APPSBL` (GPT p18), 786432 bytes
- SHA-256: `03a4684ab377057189263ee655c9a5c15df3c287d699ae06c6284905f8f41a4c`
- Banner: `U-Boot 2016.01 (Feb 20 2024)`, `CBT U-Boot ver 7.0.25`,
  `([IPQ9574].[SPF12.1].[CS1])`
- On-device fuse (master `192.168.1.1`):
  `/sys/devices/system/qfprom/qfprom0/authenticate` = `1`

All addresses below are virtual addresses in the APPSBL ELF (file offset =
vaddr − `0x4a400000` + `0x10000`). The image is stripped; function names are
inferred from the command table, strings, and the QCA source layout.

## 1. `bootm` has no secure-board guard

| Item | Address / value |
|---|---|
| `bootm` command table entry | `0x4a462bc0` |
| Name pointer | `0x4a4594a4` (`"bootm\0"`) |
| Handler | `0x4a4099ed` (Thumb entry `0x4a4099ec`) |
| `do_bootm_states` | `0x4a409dcc` |

The handler prologue parses `argc/argv`, handles the `#config@1`/sub-command
syntax, and calls `do_bootm_states`. It never loads `gd->board_type`, never
reads QFPROM, and never calls `reset_board`.

The QCA source string `Booting restricted without authentication!!` is absent
from the entire 768 KiB image, and there is no 4-byte `0x05ECB001` literal.
That guard exists in the newer `NHSS.QSDK.12.5.r6` tree, not in this Feb-2024
CBT 7.0.25 build.

## 2. The fuse gate is in `bootipq`

| Item | Address |
|---|---|
| `do_bootipq` command handler | `0x4a4034d9` (Thumb entry `0x4a4034d8`) |
| SCM fuse read | `0x4a4034f6` (args `r0=8, r1=7, r2=&buf, r3=1`) |
| Fuse compare | `0x4a403502`–`0x4a403508` (`ldrb; cmp #1`) |
| Signed path | `0x4a402f98` |
| Unsigned path | `0x4a402cf8` |
| Only caller of signed path | `0x4a403514` inside `do_bootipq` |

`0x4a402f98` contains the strings `Kernel image authentication failed` and
`Rootfs elf image authentication failed` (literal pools `0x4a403290`,
`0x4a4034b8`), so it is the authenticated path. `0x4a402cf8` is the
non-authenticated path. Nothing in `do_bootm_states` calls either function.

The standalone `check_secure_boot_fuse` helper at `0x4a4036a8` is called only
by the wrapper at `0x4a4036fc`; it is not in the `bootm` call graph.

## 3. AArch64 switch is compiled into `bootm`

This is the decisive part: the generic boot path explicitly recognizes a raw
arm64 Linux `Image` and switches to AArch64 through the QCA monitor stub.

| Item | Address / value |
|---|---|
| OS-state dispatcher | `0x4a40248e` |
| State `0x600` → jump routine | `0x4a402380` |
| AArch64 check | `0x4a4023f0`–`0x4a402408` |
| Kernel header magic load | `ldr r1, [r6, #0x38]` at `0x4a4023fa` |
| Magic constant | `0x644d5241` (`"ARM\x64"`, arm64 `Image` magic) |
| Compare / branch | `cmp r1, r3; bne 0x4a402414` |
| AArch64 monitor call | `bl 0x4a401e54` at `0x4a402408` |
| ARM32 fallback | `blx r6` at `0x4a40241a` |

`0x4a401e54` prints `Jumping to AARCH64 kernel via monitor`; the string is at
`0x4a4550c7`. The code at `0x4a4023f0` first loads an image-state field from
`[r5, #0xa4]`, then reads the 4-byte arm64 magic from kernel offset `0x38`.
If it matches `0x644d5241`, it calls the monitor with the kernel entry; if not,
it jumps with `blx r6` as a 32-bit ARM kernel.

Consequence: a FIT whose kernel payload is a valid arm64 `Image` (magic at
offset `0x38`) is routed to the AArch64 monitor by `bootm`. `booti` is absent
(`strings` has no `booti` command), but it is not required for `bootm`.

## 4. FIT verification

OpenWrt's FIT generator (`scripts/mkits.sh`) emits hash nodes only; it does not
emit `signature-*` nodes. The APPSBL contains both the hash path
(`Verifying Hash Integrity`, `Bad Data Hash`) and FIT signature property names
(`signature`, `key-name-hint`), but with no signature nodes and no `required`
property there is nothing for the RSA path to enforce. The hash check is the
one that applies to an OpenWrt FIT.

## 5. What this proves and what it does not

Proven offline:

- The retail `bootm` command is not blocked by the secure-boot fuse.
- The fuse enforcement is confined to `bootipq`.
- A raw arm64 `Image` inside a FIT is recognized and switched to AArch64 by
  `bootm`.

Not proven:

- An actual OpenWrt FIT has not been booted on this hardware through `bootm`.
- The FIT must be a bare FIT at offset 0 of the kernel slot. The stock slot
  contains an ELF/MBN wrapper and will fail `bootm` with a bad-magic error.
- A kernel hang/panic has no fallback: `run bootpartN` bypasses `bootipq`'s
  `auto_recovery`. Recovery requires an eMMC writer (or working serial RX).
