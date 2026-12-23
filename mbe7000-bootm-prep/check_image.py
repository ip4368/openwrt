#!/usr/bin/env python3
"""Sanity-check a linksys_mbe7000_bootm factory.bin without touching hardware.

Expected layout produced by the linksys_mbe7000_bootm target:
    [0x000000 .. 0x7fffff]  bare kernel FIT (d00dfeed), padded to 8 MiB
    [0x800000 .. EOF]       rootfs squashfs (hsqs)
"""
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile

KERNEL_SLOT = 8 * 1024 * 1024
FIT_MAGIC = b"\xd0\x0d\xfe\xed"
SQSH_MAGIC = b"hsqs"

# Files whose absence silently passed layout checks and left the 2026-12-23
# spare with no network and no recovery. Any missing one is a hard FAIL.
REQUIRED_ROOTFS_FILES = (
    "bin/board_detect",
    "bin/config_generate",
    "bin/ipcalc.sh",
    "etc/board.d/02_network",
    "usr/bin/mbe7000-bootslot",
    "usr/bin/mbe7000-led",
    "usr/sbin/mbe7000-ledd",
    "usr/sbin/mkfs.f2fs",
    "usr/sbin/fsck.f2fs",
)


def _norm(p):
    """Normalize a listed path to a rootfs-relative path with no leading /."""
    p = p.strip().replace("\\", "/")
    for prefix in ("squashfs-root/", "./", "/"):
        while p.startswith(prefix):
            p = p[len(prefix):]
    return p


def list_squashfs(sqfs_path):
    """Return a set of rootfs-relative paths, or None if no lister is available."""
    unsquashfs = shutil.which("unsquashfs")
    if unsquashfs:
        out = subprocess.run([unsquashfs, "-no-progress", "-ll", sqfs_path],
                             capture_output=True, text=True)
        if out.returncode == 0:
            paths = set()
            for line in out.stdout.splitlines():
                # `-ll` lines are "<mode> <owner> <size> <date> <time> <path>".
                # The path begins at the "squashfs-root" root name. Skip
                # directory entries (mode starts with 'd') so a dir named like
                # a required file cannot count as the file being present.
                idx = line.find("squashfs-root")
                if idx < 0:
                    continue
                if line[:1] == "d":
                    continue
                name = line[idx:]
                # Only a symlink entry (mode 'l') has a real " -> target" tail.
                if line[:1] == "l":
                    name = name.split(" -> ", 1)[0]
                paths.add(_norm(name))
            if paths:
                return paths
    sevenz = shutil.which("7z") or shutil.which("7zz")
    if sevenz:
        out = subprocess.run([sevenz, "l", "-ba", "-slt", sqfs_path],
                             capture_output=True, text=True)
        if out.returncode == 0:
            paths = set()
            cur = None
            for line in out.stdout.splitlines():
                if line.startswith("Path = "):
                    cur = _norm(line[len("Path = "):])
                elif line.startswith("Folder = "):
                    # Record the path only if this entry is NOT a directory,
                    # so a required path present only as a folder fails the check.
                    if cur is not None and line[len("Folder = "):].strip() != "+":
                        paths.add(cur)
                    cur = None
            if paths:
                return paths
    return None


def check_rootfs(rootfs_bytes):
    """Extract-list the squashfs and verify REQUIRED_ROOTFS_FILES. Returns bool."""
    tmp = tempfile.NamedTemporaryFile(prefix="mbe7000-rootfs-", suffix=".sqfs",
                                      delete=False)
    try:
        tmp.write(rootfs_bytes)
        tmp.close()
        paths = list_squashfs(tmp.name)
    finally:
        os.unlink(tmp.name)

    if paths is None:
        print("FAIL: no squashfs lister found (install squashfs-tools "
              "`unsquashfs` or `7z`); cannot verify rootfs contents.")
        print("      Re-run with --no-rootfs-check ONLY if you have verified "
              "the rootfs another way.")
        return False

    ok = True
    for f in REQUIRED_ROOTFS_FILES:
        present = f in paths
        print("rootfs has %-26s %s" % (f, present))
        if not present:
            ok = False
    if not ok:
        print("FAIL: rootfs is missing required file(s) above "
              "(stripped build? see HARDWARE-TEST-LEARNINGS-2026-12-23.md).")
    return ok


def main():
    argv = [a for a in sys.argv[1:] if a not in ("--no-rootfs-check",)]
    skip_rootfs = "--no-rootfs-check" in sys.argv[1:]
    if argv and argv[0] in ("-h", "--help"):
        print("usage: check_image.py [--no-rootfs-check] <factory.bin>")
        print("Verify: FIT at 0, zero pad to 8 MiB, squashfs at 0x800000,")
        print("and that the rootfs contains the required base/target files.")
        raise SystemExit(0)
    if len(argv) != 1:
        raise SystemExit("usage: check_image.py [--no-rootfs-check] <factory.bin>")
    path = argv[0]
    try:
        data = open(path, "rb").read()
    except OSError as e:
        raise SystemExit("cannot read %s: %s" % (path, e))
    print("file: %s" % path)
    print("size: %d (%.2f MiB)" % (len(data), len(data) / 1048576.0))
    if len(data) < 8:
        raise SystemExit("FAIL: file too small to be a factory image")

    ok = True
    if data[:4] != FIT_MAGIC:
        print("FAIL: offset 0 is not a FIT (%s)" % data[:4].hex())
        ok = False
    else:
        fit_size = struct.unpack_from(">I", data, 4)[0]
        print("FIT magic: OK, totalsize=%d (%.2f MiB)" % (fit_size, fit_size / 1048576.0))
        if fit_size > KERNEL_SLOT:
            print("FAIL: FIT totalsize exceeds the 8 MiB kernel slot")
            ok = False
        else:
            pad = data[fit_size:KERNEL_SLOT]
            if pad.strip(b"\x00"):
                print("FAIL: non-zero bytes between FIT end and 8 MiB")
                ok = False
            else:
                print("8 MiB pad: OK")
        blob = data[:fit_size]
        for s in (b"config@1", b"arm64", b"kernel", b"fdt"):
            print("FIT contains %-10s %s" % (s.decode(), s in blob))

    if len(data) <= KERNEL_SLOT:
        print("FAIL: no rootfs at 8 MiB")
        ok = False
    elif data[KERNEL_SLOT:KERNEL_SLOT + 4] != SQSH_MAGIC:
        print("FAIL: offset 0x800000 is not squashfs (%s)" %
              data[KERNEL_SLOT:KERNEL_SLOT + 4].hex())
        ok = False
    else:
        print("rootfs magic at 0x800000: OK")

    if len(data) > KERNEL_SLOT:
        k = hashlib.sha256(data[:KERNEL_SLOT]).hexdigest()
        r = hashlib.sha256(data[KERNEL_SLOT:]).hexdigest()
        print("sha256 kernel part (8 MiB): %s" % k)
        print("sha256 rootfs part       : %s" % r)

    if (len(data) > KERNEL_SLOT
            and data[KERNEL_SLOT:KERNEL_SLOT + 4] == SQSH_MAGIC):
        if skip_rootfs:
            print("rootfs content check: SKIPPED (--no-rootfs-check)")
        elif not check_rootfs(data[KERNEL_SLOT:]):
            ok = False

    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
