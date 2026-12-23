#!/bin/sh
# Copy the linksys_mbe7000_bootm artifacts out of the case-sensitive build
# volume and verify the factory layout. Offline only.
set -e

SRC=/Volumes/OpenWrtBuild/openwrt/bin/targets/qualcommbe/ipq95xx
HERE=$(cd "$(dirname "$0")" && pwd)
OUT="$HERE/built"
mkdir -p "$OUT"

factory=$(ls -1 "$SRC"/*linksys_mbe7000_bootm*factory.bin 2>/dev/null | head -1 || true)
initramfs=$(ls -1 "$SRC"/*linksys_mbe7000_bootm*initramfs* 2>/dev/null | head -1 || true)

if [ -z "$factory" ]; then
    echo "factory.bin not found under $SRC" >&2
    exit 1
fi

echo "factory:   $factory"
cp "$factory" "$OUT/"
python3 "$HERE/check_image.py" "$OUT/$(basename "$factory")"

if [ -n "$initramfs" ]; then
    echo "initramfs: $initramfs"
    cp "$initramfs" "$OUT/"
else
    echo "initramfs: not found (CONFIG_TARGET_ROOTFS_INITRAMFS?)"
fi

echo "--- sha256 ---"
shasum -a 256 "$OUT"/* 2>/dev/null || sha256sum "$OUT"/* 2>/dev/null
