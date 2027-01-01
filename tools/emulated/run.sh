#!/bin/sh
# Boots the guest, leaves what it captured in WORK/out, and checks that no drive changed. All drives are files
# that this script creates in WORK. No host device is used, not even /dev/kvm: the CPU is emulated too.
set -eu
work=$(cd "${1:?usage: run.sh WORK}" && pwd)
cd "$work"
rm -rf disks out
mkdir disks out
# Not zeros: on an empty drive nobody would see that something was erased.
for d in n0 n1 n2 a0 a1 a2 s0 u0 cd0; do yes "zmeu test pattern $d" | head -c 16M > "disks/$d.img"; done
# A partition table with one Linux partition, sectors 2048 to 10239, on the second ATA disk.
printf '\000\000\000\000\203\000\000\000\000\010\000\000\000\040\000\000' | dd of=disks/a1.img bs=1 seek=446 conv=notrunc 2>/dev/null
head -c 48 /dev/zero | dd of=disks/a1.img bs=1 seek=462 conv=notrunc 2>/dev/null
printf '\125\252' | dd of=disks/a1.img bs=1 seek=510 conv=notrunc 2>/dev/null
truncate -s 16M disks/out.img
images="n0 n1 n2 a0 a1 a2 s0 u0 cd0"
hashes() { for d in $images; do sha256sum "disks/$d.img"; done; }
hashes > before.txt
drive() { echo "-drive file=disks/$1.img,format=raw,if=none,id=$1"; }

# shellcheck disable=SC2046  # each drive() is two arguments
timeout 300 qemu-system-x86_64 -machine q35 -accel tcg,thread=multi -cpu max -smp 2 -m 1024 \
    -nodefaults -nographic -no-reboot -serial stdio \
    -kernel vmlinuz -initrd initrd.gz -append "console=ttyS0 quiet panic=-1" \
    $(drive out) -device virtio-blk-pci,drive=out \
    $(drive n0) -device nvme,serial=EMULATED-NVME-0,drive=n0,smart_critical_warning=5 \
    $(drive n1) -device nvme,id=c1,serial=EMULATED-NVME-1 \
    -device nvme-ns,drive=n1,bus=c1,nsid=5,logical_block_size=4096,physical_block_size=4096,eui64=0x1112131415161718 \
    $(drive n2) -device nvme,id=c2,serial=EMULATED-NVME-2 \
    -device nvme-ns,drive=n2,bus=c2,ms=8,mset=1,pi=2,pil=1,eui64=0x2122232425262728 \
    $(drive a0) -device ide-hd,bus=ide.0,drive=a0,serial=EMULATED-ATA-0,model=EMULATED-DISK,rotation_rate=7200,wwn=0x5001020304050607,physical_block_size=4096 \
    $(drive a1) -device ide-hd,bus=ide.1,drive=a1,serial=EMULATED-ATA-1,rotation_rate=1 \
    $(drive a2) -device ide-hd,bus=ide.2,drive=a2 \
    $(drive cd0),readonly=on -device ide-cd,bus=ide.3,drive=cd0,serial=EMULATED-CD-0 \
    -device virtio-scsi-pci \
    $(drive s0) -device scsi-hd,drive=s0,serial=EMULATED-SCSI-0,vendor=EMULATED,product=EMULATED-SCSI,logical_block_size=4096,physical_block_size=4096,rotation_rate=10000,wwn=0x5001020304050608,port_wwn=0x5001020304050609 \
    -device qemu-xhci $(drive u0) -device usb-storage,drive=u0,serial=EMULATED-USB-0 \
    < /dev/null > console.txt 2>&1 || { tail -20 console.txt >&2; exit 1; }
grep -q GUEST-DONE console.txt || { echo "run: the guest did not finish" >&2; tail -20 console.txt >&2; exit 1; }
hashes > after.txt
cmp before.txt after.txt || { echo "run: A DRIVE CHANGED" >&2; exit 1; }
echo "ok: all $(grep -c . after.txt) drives hold the same bytes as before"
tar xf disks/out.img -C out
echo "captured $(find out -type f | wc -l) files in $work/out"
