# Building `linksys_mbe7000_bootm` on macOS

This is the exact working setup used for the offline bootm-test image. It never
touches a router.

## 1. Case-sensitive filesystem

OpenWrt refuses to build on the default case-insensitive APFS volume. Use a
case-sensitive sparse image:

```
mkdir -p ~/openwrt-case
hdiutil create -type SPARSE -fs "Case-sensitive APFS" -size 40g \
    -volname OpenWrtBuild ~/openwrt-case/OpenWrtBuild.sparseimage
hdiutil attach ~/openwrt-case/OpenWrtBuild.sparseimage
rsync -aH --exclude '/staging_dir' --exclude '/build_dir' \
    --exclude '/tmp' --exclude '/bin' --exclude '/logs' \
    ~/openwrt/ /Volumes/OpenWrtBuild/openwrt/
```

Use **anchored** excludes (`/bin`, not `bin`). A bare `bin` also strips
`tools/missing-macros/src/bin` and breaks the host-tools build.

> **2026-12-23 build-copy incident:** a bare `bin` exclusion was used for the
> container `/build` copy (despite the note above) and stripped **every**
> directory named `bin` at any depth. That removed
> `package/base-files/files/bin` (`board_detect`, `config_generate`,
> `ipcalc.sh`) and `target/linux/qualcommbe/ipq95xx/base-files/usr/bin`
> (`mbe7000-bootslot`, `mbe7000-led`) from the built rootfs. The image booted
> the kernel but userspace had no network config. Always diff the source
> trees after copying (see §5b). Full incident notes:
> `HARDWARE-TEST-LEARNINGS-2026-12-23.md`.

## 2. Host tools

```
brew install bash coreutils findutils grep gnu-sed gawk gnu-tar diffutils \
    gnu-getopt make ncurses
```

Working PATH:

```
export PATH="/opt/homebrew/opt/coreutils/libexec/gnubin:\
/opt/homebrew/opt/findutils/libexec/gnubin:\
/opt/homebrew/opt/grep/libexec/gnubin:\
/opt/homebrew/opt/gnu-sed/libexec/gnubin:\
/opt/homebrew/opt/gawk/libexec/gnubin:\
/opt/homebrew/opt/gnu-tar/libexec/gnubin:\
/opt/homebrew/opt/diffutils/bin:\
/opt/homebrew/opt/gnu-getopt/bin:\
/opt/homebrew/opt/make/libexec/gnubin:\
/opt/homebrew/opt/ncurses/bin:/opt/homebrew/bin:$PATH"
```

## 3. Critical: strip the leaked include variables

The macOS shell in this environment exports:

```
CPATH=/usr/local/include:
CPPFLAGS=-I/usr/local/opt/ffmpeg-full/include
LDFLAGS=-L/usr/local/opt/ffmpeg-full/lib
PKG_CONFIG_PATH=/usr/local/opt/ffmpeg-full/lib/pkgconfig
```

The trailing colon in `CPATH` inserts the **current directory** into every
compiler include search. That makes patchelf's local `version` file shadow the
C++ `<version>` header, so its C++17 configure test fails with:

```
./version:1:1: error: expected unqualified-id
configure: error: *** A compiler with support for C++17 language features is required.
```

Unset all four before building:

```
unset CPATH CPPFLAGS LDFLAGS PKG_CONFIG_PATH \
      C_INCLUDE_PATH CPLUS_INCLUDE_PATH LIBRARY_PATH LD_LIBRARY_PATH
```

## 4. Host compiler: GNU GCC, not Apple clang

Apple clang is accepted by OpenWrt's prerequisite check, but the host `ncurses`
package calls `gcc -print-multi-os-directory`, which clang rejects:

```
clang++: error: unsupported option '-print-multi-os-directory'
ERROR: package/libs/ncurses [host] failed to build.
```

Install Homebrew GCC and point the staging host compiler at it:

```
brew install gcc
ln -sf /opt/homebrew/bin/gcc-15 staging_dir/host/bin/gcc
ln -sf /opt/homebrew/bin/g++-15 staging_dir/host/bin/g++
ln -sf /opt/homebrew/bin/gcc-15 staging_dir/host/bin/cc
ln -sf /opt/homebrew/bin/g++-15 staging_dir/host/bin/c++
rm -rf build_dir/hostpkg/ncurses-6.4
find staging_dir -maxdepth 3 -iname '*ncurses*' -delete
```

(GCC 15 is what is installed here; any GCC >= 10 works.)

## 4b. Host ncurses / stale package metadata

The host `ncurses` package is pulled in by the toolchain `gdb`. If it fails with
`No rule to make target '../lib/libncurses.a'`, the toolchain gdb can be
disabled (the boot-test image does not need it). In the **build copy**:

- change the `config GDB` default in `toolchain/Config.in` from `y` to `n`
  (leave `config NEED_TOOLCHAIN` alone),
- run `make defconfig`,
- delete the stale metadata and regenerate it:
  `rm -f tmp/.packageinfo tmp/.packagedeps tmp/.config-package.in tmp/.config-target.in`
  then `make prepare`.

The `tmp/.packageinfo` timestamp is the trap: if it predates the `.config`
change, the build keeps scheduling host ncurses.

## 5. Configure and build

```
cd /Volumes/OpenWrtBuild/openwrt
make defconfig          # target qualcommbe/ipq95xx, device linksys_mbe7000_bootm
make SHELL=/opt/homebrew/bin/bash -j8 V=w
```

- `SHELL=/opt/homebrew/bin/bash` gives GNU bash 5. The `scripts/getver.sh:
  syntax error near ';&'` warning is from macOS `/bin/sh` being bash 3.2; it is
  cosmetic and does not stop the build.
- `CONFIG_TARGET_ROOTFS_INITRAMFS=y` (default) also builds the initramfs FIT.
- After a failed host-tool build, delete that tool's build dir and stamp before
  retrying, e.g.:
  `rm -rf build_dir/host/patchelf-0.18.0 staging_dir/host/stamp/.patchelf_installed`

## 5b. Linux container build (arm64 Debian 12)

The macOS host-tool path is fragile (host ncurses, clang vs GCC, `CPATH`). A
Linux arm64 container on the same case-sensitive volume is more reliable:

```
docker run -d --name owrt-build --user root \
    -v /Volumes/OpenWrtBuild/openwrt:/work -w /work \
    tube_status-app-api:latest sleep infinity
docker exec owrt-build sh -c 'apt-get update && apt-get install -y \
    build-essential clang flex bison g++ gawk gettext git libncurses-dev \
    libssl-dev python3-setuptools rsync unzip zlib1g-dev file wget curl bc \
    time cpio subversion mercurial autoconf automake libtool pkg-config \
    cmake ninja-build patch diffutils bzip2 xz-utils perl python3-pyelftools \
    swig libelf-dev'
```

Copy the source and `dl` cache into the container's local ext4 (the bind mount
is too slow for the package scanner):

```
docker exec owrt-build sh -c 'mkdir -p /build && rsync -a \
  --exclude /build_dir --exclude /staging_dir --exclude /tmp \
  --exclude /bin --exclude /logs /work/ /build/'
```

Use the leading slashes. A bare `--exclude bin` also strips
`tools/missing-macros/src/bin`, which later fails the host-tools build with
`install: cannot stat '.../missing-macros/bin/*'`. If it happens, copy that
directory in manually and remove `build_dir/host/missing-macros`.

**Verify the `/build` copy before building** (the 2026-12-23 incident happened
because this was skipped and `/build` was missing every `bin/` directory):

```
docker exec owrt-build bash -c 'cd /work; for d in $(find package target tools -type d -name bin); do [ -d "/build/$d" ] || echo "MISSING $d"; done'
```

Any `MISSING` line must be fixed by copying that directory from `/work` into
`/build` before configuring/building. Also verify `/build/package/base-files/files/bin`
exists. If you edit files in `~/openwrt`, copy them to the build volume
(`/Volumes/OpenWrtBuild/openwrt`) / `/build` too — those are separate trees.

**F2FS overlay packages:** target defaults add `e2fsprogs`/`kmod-fs-ext4`, but
fstools chooses F2FS for overlay partitions with >100 MiB free
(`F2FS_MINSIZE`). The `linksys_mbe70`, `linksys_mbe7000`, and
`linksys_mbe7000_bootm` targets now include `mkf2fs f2fsck kmod-fs-f2fs` in
`DEVICE_PACKAGES`. Also check `.config` has
`CONFIG_PACKAGE_mkf2fs=y`, `CONFIG_PACKAGE_f2fsck=y`,
`CONFIG_PACKAGE_kmod-fs-f2fs=y`; old `.config` files can leave these
explicitly `# ... is not set` even after `make defconfig`.

**Verify the final rootfs inside the factory image** before flashing. For
example:

```
python3 - <<'EOF'
p='built-fixed/openwrt-qualcommbe-ipq95xx-linksys_mbe7000_bootm-squashfs-factory.bin'
d=open(p,'rb').read(); open('/tmp/rootfs.sqfs','wb').write(d[8*1024*1024:])
EOF
7z x -y -o/tmp/rootfs-check /tmp/rootfs.sqfs
ls -l /tmp/rootfs-check/bin/board_detect \
      /tmp/rootfs-check/bin/config_generate \
      /tmp/rootfs-check/usr/bin/mbe7000-bootslot \
      /tmp/rootfs-check/usr/sbin/mkfs.f2fs
```

The broken original build is preserved under `built/`; the corrected
2026-12-23 build is under `built-fixed/` (factory SHA-256
`2351b7b10dff906523dbf51f36300237e036e0a397304865adfc239cf6e19f54`,
21,430,272 B; initramfs SHA-256
`b4f3e37b08f444d6f4bc5c656ac02ecd35d3375c35cdb3ba8e475e9dd2b7e39a`).

The macOS build leaves a Mach-O `scripts/config/conf` in the source tree. Remove
it before configuring in Linux:

```
docker exec owrt-build sh -c 'rm -f /build/scripts/config/conf \
  /build/scripts/config/mconf /build/scripts/config/*.o'
```

If OpenWrt downloads fail with `Couldn't connect to server` while `apt` works,
the container is getting a private OrbStack DNS answer (e.g.
`192.168.40.1`) for the OpenWrt mirrors. Point the container at public DNS:

```
docker exec owrt-build sh -c 'printf "nameserver 1.1.1.1\nnameserver 8.8.8.8\n" \
  > /etc/resolv.conf'
```

The container’s public DNS can still time out under parallel downloads; pinning
the mirror A records in `/etc/hosts` is more reliable:

```
146.75.114.132 sources.cdn.openwrt.org downloads.openwrt.org
185.163.119.85 sources.openwrt.org
46.4.11.11    mirror2.openwrt.org
167.235.28.5  git.openwrt.org
212.71.239.96 w1.fi
```

Install `zstd` (the `.tar.zst` git packages need it), and pre-seed any tarball
whose mirror 404s from the host’s working `dl` cache (the primary CDN has
`ppp-2.5.3.tar.gz`, `nftables-1.1.6.tar.xz`, and
`broadcom-wl-4.150.10.5.tar.bz2`).

For git packages, OpenWrt mirrors the checkout as a `.tar.zst`; if
`DownloadMethod/rawgit` fails, fetch the mirror tarball instead and verify it
against the package Makefile’s `PKG_MIRROR_HASH`. These four were needed here:

```
fstools-2026.05.23~16718b6e.tar.zst
hostapd-2026.04.02~b004de0b.tar.zst
ubox-2025.10.30~6f78fa49.tar.zst
netifd-2026.07.08~6088f7b3.tar.zst
```

Configure and build. OpenWrt refuses to run `configure` as root; the container
escape hatch is `FORCE_UNSAFE_CONFIGURE=1`:

```
docker exec owrt-build sh -c 'cd /build && make defconfig'
docker exec owrt-build sh -c 'cd /build && FORCE_UNSAFE_CONFIGURE=1 \
  make -j8 V=w > build-linux.log 2>&1'
```

The container's `/build` is not the host volume; collect the image with
`docker cp` (see below).

## 6. Collect and verify

```
~/openwrt/mbe7000-bootm-prep/fetch-built-image.sh
```

This copies the factory/initramfs artifacts into `mbe7000-bootm-prep/built/`
and runs `check_image.py` on the factory image.
