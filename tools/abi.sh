#!/bin/sh
# Reads the struct layouts and ioctl numbers from the kernel headers, for x86-64 and arm64, and compares them with
# linux.blood and linux_tests.blood. Needs clang, linux-libc-dev and, for arm64, linux-libc-dev-arm64-cross and
# libc6-dev-arm64-cross. The C below is only compiled, never run or linked into anything.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

fields() { # type prefix: the offset asserts of linux_tests.blood, as C constants
    sed -n "s/.*offset_of<$1>(\"\([a-z0-9_]*\)\") == .*/\1/p" linux_tests.blood
}
c_name() { case $1 in direction) echo dxfer_direction ;; *) echo "$1" ;; esac; }

{
    echo '#include <stddef.h>
#include <fcntl.h>
#include <sys/mman.h>
#include <linux/types.h>
#include <linux/fs.h>
#include <linux/nvme_ioctl.h>
#include <scsi/sg.h>
#define A(n, v) const unsigned long long n = (v);
A(size_SgIoHdr, sizeof(struct sg_io_hdr))
A(size_NvmeAdminCmd, sizeof(struct nvme_passthru_cmd))
A(const_OPEN_FLAGS, O_RDONLY | O_NONBLOCK | O_CLOEXEC)
A(const_MEMORY_ACCESS, PROT_READ | PROT_WRITE)
A(const_MEMORY_KIND, MAP_PRIVATE | MAP_ANONYMOUS)
A(const_IOCTL_SG_IO, SG_IO)
A(const_IOCTL_NVME_ADMIN, NVME_IOCTL_ADMIN_CMD)
A(const_IOCTL_BLOCK_BYTES, BLKGETSIZE64)
A(const_IOCTL_BLOCK_LOGICAL, BLKSSZGET)
A(const_IOCTL_BLOCK_PHYSICAL, BLKPBSZGET)
A(const_FROM_DEVICE, -SG_DXFER_FROM_DEV)'
    for f in $(fields SgIoHdr); do echo "A(at_SgIoHdr_$f, offsetof(struct sg_io_hdr, $(c_name "$f")))"; done
    for f in $(fields NvmeAdminCmd); do echo "A(at_NvmeAdminCmd_$f, offsetof(struct nvme_passthru_cmd, $f))"; done
} > "$tmp/abi.c"

{
    sed -n 's/.*size_of<\([A-Za-z]*\)>() == \([0-9]*\)$/size_\1 \2/p; s/.*offset_of<\([A-Za-z]*\)>("\([a-z0-9_]*\)") == \([0-9]*\)$/at_\1_\2 \3/p' linux_tests.blood
    for c in OPEN_FLAGS MEMORY_ACCESS MEMORY_KIND IOCTL_SG_IO IOCTL_NVME_ADMIN IOCTL_BLOCK_BYTES IOCTL_BLOCK_LOGICAL IOCTL_BLOCK_PHYSICAL FROM_DEVICE; do
        v=$(sed -n "s/^priv const $c: [iu][0-9]* = -*\(.*\)$/\1/p" linux.blood)
        echo "const_$c $((v))"
    done
} | sort > "$tmp/ours"
[ "$(grep -c . "$tmp/ours")" -ge 51 ] || { echo "abi: too few values found" >&2; exit 1; }

for target in x86_64-linux-gnu aarch64-linux-gnu; do
    include=
    [ "$target" = aarch64-linux-gnu ] && include='-isystem /usr/aarch64-linux-gnu/include'
    # shellcheck disable=SC2086
    clang --target="$target" $include -S -emit-llvm -o "$tmp/ir" "$tmp/abi.c"
    sed -n 's/^@\([A-Za-z_0-9]*\) = .*constant i64 \([0-9]*\),.*/\1 \2/p' "$tmp/ir" | sort > "$tmp/theirs"
    diff "$tmp/ours" "$tmp/theirs" || { echo "abi: different on $target" >&2; exit 1; }
    echo "ok: abi $target, $(grep -c . "$tmp/ours") values"
done
