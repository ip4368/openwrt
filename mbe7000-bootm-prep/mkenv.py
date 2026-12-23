#!/usr/bin/env python3
"""
Build and verify a U-Boot environment image for the MBE7000 eMMC (u_env, p21).

Format (CONFIG_ENV_IS_IN_MMC, non-redundant, 0x40000 bytes):
    offset 0x00000: uint32 LE CRC32 over bytes [0x00004, 0x40000)
    offset 0x00004: NUL-terminated "key=value" strings, zero-padded

The CRC is the standard CRC-32 (same as zlib.crc32 / U-Boot crc32(0, ...)).
This tool never touches a device.
"""
import argparse
import hashlib
import os
import struct
import sys
import zlib

ENV_SIZE = 0x40000
CRC_SIZE = 4
DATA_SIZE = ENV_SIZE - CRC_SIZE


def parse_env_text(path):
    entries = []
    seen = set()
    with open(path, "r", encoding="utf-8") as f:
        for lineno, raw in enumerate(f, 1):
            line = raw.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                raise SystemExit("%s:%d: not key=value: %r" % (path, lineno, line))
            key, value = line.split("=", 1)
            if not key or key in seen:
                raise SystemExit("%s:%d: empty or duplicate key %r" % (path, lineno, key))
            seen.add(key)
            entries.append((key, value))
    if not entries:
        raise SystemExit("%s: no environment entries" % path)
    return entries


def serialize(entries):
    data = bytearray(DATA_SIZE)
    off = 0
    for key, value in entries:
        item = ("%s=%s" % (key, value)).encode("utf-8") + b"\0"
        if off + len(item) >= DATA_SIZE:
            raise SystemExit("environment too large")
        data[off:off + len(item)] = item
        off += len(item)
    # Explicit empty-string terminator, then zero padding (already zero).
    data[off] = 0
    crc = zlib.crc32(bytes(data)) & 0xFFFFFFFF
    return struct.pack("<I", crc) + bytes(data), crc


def parse_blob(blob):
    if len(blob) != ENV_SIZE:
        raise SystemExit("bad blob size %d (expected %d)" % (len(blob), ENV_SIZE))
    crc_stored = struct.unpack_from("<I", blob, 0)[0]
    data = blob[CRC_SIZE:]
    crc_calc = zlib.crc32(data) & 0xFFFFFFFF
    entries = []
    pos = 0
    while pos < len(data):
        end = data.find(b"\0", pos)
        if end < 0:
            raise SystemExit("unterminated environment at %d" % pos)
        if end == pos:
            break
        item = data[pos:end].decode("utf-8")
        if "=" not in item:
            raise SystemExit("bad entry at %d: %r" % (pos, item))
        key, value = item.split("=", 1)
        entries.append((key, value))
        pos = end + 1
    return crc_stored, crc_calc, entries


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="key=value text file, or a raw 0x40000 blob with --from-blob")
    ap.add_argument("outdir", help="output directory")
    ap.add_argument("--from-blob", action="store_true",
                    help="read the source as a raw 0x40000 u_env image")
    ap.add_argument("--bootcmd", default=None,
                    help="override bootcmd (e.g. 'run bootpart1 || bootipq')")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                    help="override/add any environment variable (repeatable)")
    ap.add_argument("--name", default="u_env.bin", help="output filename")
    ap.add_argument("--verify-only", action="store_true")
    args = ap.parse_args()

    out = os.path.join(args.outdir, args.name)

    if args.verify_only:
        with open(out, "rb") as f:
            rb = f.read()
        crc_stored, crc_calc, parsed = parse_blob(rb)
        if crc_stored != crc_calc:
            raise SystemExit("CRC verify FAILED: stored %08x calc %08x" %
                             (crc_stored, crc_calc))
        digest = hashlib.sha256(rb).hexdigest()
        print("%s  OK  size=%d  crc32=%08x  entries=%d  sha256=%s" %
              (out, len(rb), crc_calc, len(parsed), digest))
        return

    if args.from_blob:
        with open(args.source, "rb") as f:
            rb = f.read()
        crc_stored, crc_calc, entries = parse_blob(rb)
        if crc_stored != crc_calc:
            raise SystemExit("source blob CRC FAILED: stored %08x calc %08x" %
                             (crc_stored, crc_calc))
    else:
        entries = parse_env_text(args.source)
    if args.bootcmd is not None:
        entries = [(k, args.bootcmd if k == "bootcmd" else v) for k, v in entries]
    for override in args.set:
        if "=" not in override:
            raise SystemExit("--set expects KEY=VALUE, got %r" % override)
        key, value = override.split("=", 1)
        found = False
        updated = []
        for k, v in entries:
            if k == key:
                updated.append((k, value))
                found = True
            else:
                updated.append((k, v))
        if not found:
            updated.append((key, value))
        entries = updated
    blob, crc = serialize(entries)

    os.makedirs(args.outdir, exist_ok=True)
    with open(out, "wb") as f:
        f.write(blob)

    # Read back and verify independently.
    with open(out, "rb") as f:
        rb = f.read()
    crc_stored, crc_calc, parsed = parse_blob(rb)
    if crc_stored != crc_calc:
        raise SystemExit("CRC verify FAILED: stored %08x calc %08x" % (crc_stored, crc_calc))
    if parsed != entries:
        raise SystemExit("round-trip parse mismatch")
    digest = hashlib.sha256(rb).hexdigest()
    print("%s  size=%d  crc32=%08x  entries=%d  sha256=%s" %
          (out, len(rb), crc_calc, len(parsed), digest))


if __name__ == "__main__":
    main()
