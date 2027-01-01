#!/bin/sh
# Builds the guest in WORK: an Ubuntu kernel plus an initramfs with zmeu-info and the reference tools.
# Packages are unpacked into WORK, not installed. Needs an Ubuntu 24.04 host with the packages
# that README.md lists. Adapted from zgriptor.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
info=${1:?usage: build.sh ZMEU-INFO WORK}
work=${2:?usage: build.sh ZMEU-INFO WORK}
mkdir -p "$work/debs" "$work/kernel"
work=$(cd "$work" && pwd)
root="$work/initrd"

image=$(apt-cache depends linux-image-virtual | awk '/Depends: linux-image-[0-9]/ { print $2; exit }')
[ -n "$image" ] || { echo "build: no kernel package found" >&2; exit 1; }
release=${image#linux-image-}
if [ ! -d "$work/kernel/lib/modules/$release" ]; then
    (cd "$work/debs" && apt-get download "$image" "linux-modules-$release")
    for deb in "$work"/debs/*"$release"_*.deb; do dpkg-deb -x "$deb" "$work/kernel"; done
fi
cp "$work/kernel/boot/vmlinuz-$release" "$work/vmlinuz"

rm -rf "$root"
mkdir -p "$root/bin" "$root/modules" "$root/proc" "$root/sys" "$root/dev" "$root/out" "$root/tmp"
cp "$(command -v busybox)" "$root/bin/busybox"
for applet in sh mount insmod tar cat sleep dd sync poweroff uname mkdir chmod chown mknod; do ln -s busybox "$root/bin/$applet"; done
add() { # file name
    cp -L "$1" "$root/bin/$2"
    for lib in $(ldd "$1" | grep -oE '/[^ ]+'); do
        [ -e "$root$lib" ] || { mkdir -p "$root$(dirname "$lib")"; cp -L "$lib" "$root$lib"; }
    done
}
add "$info" zmeu-info
for tool in setpriv nvme smartctl sg_raw sg_sat_identify sg_vpd sg_readcap sg_inq; do
    path=$(command -v "$tool") || { echo "build: $tool is not installed" >&2; exit 1; }
    add "$path" "$tool"
done
# In load order; guest-init.sh reads the same list.
modules="nvme/common/nvme-auth nvme/host/nvme-core nvme/host/nvme ata/libahci ata/ahci
usb/host/xhci-pci-renesas usb/host/xhci-pci usb/storage/usb-storage usb/storage/uas"
for m in $modules; do
    name=$(basename "$m")
    zstd -dqf "$work/kernel/lib/modules/$release/kernel/drivers/$m.ko.zst" -o "$root/modules/$name.ko"
    echo "$name" >> "$root/modules/order"
done
cp "$here/guest-init.sh" "$root/init"
chmod +x "$root/init"
(cd "$root" && find . | cpio -o -H newc --quiet | gzip -1) > "$work/initrd.gz"
