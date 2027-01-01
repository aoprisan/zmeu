#!/bin/sh
# Runs as init inside the virtual machine, never on the host. Every /dev name below is one of the emulated
# drives that run.sh creates. Nothing here writes to them, except to /dev/vda, which takes the results out.
export PATH=/bin HOME=/tmp
mount -t proc none /proc
mount -t sysfs none /sys
mount -t devtmpfs none /dev
for m in $(cat /modules/order); do insmod "/modules/$m.ko"; done
sleep 5
cd /out || poweroff -f
uname -r > kernel.txt

# zmeu-info, for one device: NAME ARGUMENTS...
info() {
    n=$1
    shift
    zmeu-info "$@" > "$n.out" 2> "$n.err"
    echo $? > "$n.status"
}

both() { # NAME DEVICE: a capture with every byte, and one with the identifiers redacted
    info "$1/info" --json --capture "$1/raw" --keep-identifiers --emulated "$2"
    info "$1/redacted" --json --capture "$1/redacted-files" --emulated "$2"
    info "$1/text" "$2"
}

nvme_drive() {
    read -r o < "/sys/class/nvme/$1/serial"
    mkdir "$o"
    for b in "/sys/class/nvme/$1/$1"*n*; do [ -e "$b/nsid" ] && break; done
    s=${b##*/}
    read -r id < "$b/nsid"
    echo "$id" > "$o/nsid"
    cat "/sys/block/$s/size" "/sys/block/$s/queue/logical_block_size" "/sys/block/$s/queue/physical_block_size" > "$o/linux.txt"
    nvme smart-log "/dev/$1" -o binary > "$o/nvme-smart.bin"
    both "$o" "/dev/$s"
    nvme id-ctrl "/dev/$1" -o binary > "$o/nvme-identify-controller.bin"
    nvme id-ns "/dev/$s" -o binary > "$o/nvme-identify-namespace.bin"
    nvme id-ctrl "/dev/$1" -o json > "$o/controller.json"
    nvme id-ns "/dev/$s" -o json > "$o/namespace.json"
    info "$o/controller" --json "/dev/$1"
    info "$o/named" --json --namespace "$id" "/dev/$1"
    info "$o/wrong-namespace" --json --namespace 77 "/dev/$1"
}

scsi_drive() {
    d=/dev/$1
    # Any name will do: compare.py reads the serial number from the capture.
    o=$1
    mkdir "$o"
    cat "/sys/block/$1/size" "/sys/block/$1/queue/logical_block_size" "/sys/block/$1/queue/physical_block_size" > "$o/linux.txt"
    both "$o" "$d"
    for g in "/sys/block/$1/device/scsi_generic/"*; do info "$o/generic" --json --capture "$o/generic-files" --keep-identifiers --emulated "/dev/${g##*/}"; done
    sg_inq --raw "$d" > "$o/scsi-inquiry.bin"
    sg_vpd --raw --page=0x00 "$d" > "$o/scsi-vpd-supported-pages.bin"
    sg_vpd --raw --page=0x80 "$d" > "$o/scsi-vpd-unit-serial.bin"
    sg_vpd --raw --page=0x83 "$d" > "$o/scsi-vpd-device-identification.bin"
    sg_vpd --raw --page=0xb1 "$d" > "$o/scsi-vpd-block-characteristics.bin"
    sg_readcap --16 --raw "$d" > "$o/scsi-read-capacity-16.bin"
    smartctl -i -A -j "$d" > "$o/smartctl.json"
    case $1 in
        sr*) sg_sat_identify --packet --raw "$d" > "$o/ata-identify-packet-device.bin" ;;
        *)
            sg_sat_identify --raw "$d" > "$o/ata-identify-device.bin"
            # SMART READ DATA (D0h) and SMART READ THRESHOLDS (D1h), both reads.
            sg_raw -r 512 -o "$o/ata-smart-data.bin" "$d" 85 08 0e 00 d0 00 01 00 00 00 4f 00 c2 00 b0 00
            sg_raw -r 512 -o "$o/ata-smart-thresholds.bin" "$d" 85 08 0e 00 d1 00 01 00 00 00 4f 00 c2 00 b0 00 ;;
    esac
}

# Things that are refused before anything is sent.
odd() {
    mkdir odd
    info odd/virtio --json /dev/vda
    info odd/null /dev/null
    info odd/console /dev/ttyS0
    info odd/missing /dev/nothing
    info odd/directory /dev
    for p in /sys/class/block/sd*; do [ -e "$p/partition" ] && info odd/partition "/dev/${p##*/}"; done
    read -r number < /sys/block/sda/dev
    mknod /tmp/copy b "${number%:*}" "${number#*:}"
    info odd/elsewhere /tmp/copy
}

# A user without capabilities: first without access to the files, then with read access. The modes belong to the
# device files of the guest.
unprivileged() {
    mkdir user
    chown 65534:65534 user
    cd user || return
    user() {
        n=$1
        shift
        # By its path, because the shell would take the one of BusyBox.
        /bin/setpriv --reuid 65534 --regid 65534 --clear-groups --bounding-set -all --inh-caps -all zmeu-info --json "$@" > "$n.out" 2> "$n.err"
        echo $? > "$n.status"
    }
    chmod 600 /dev/sda /dev/nvme0n1
    user closed-ata /dev/sda
    user closed-nvme /dev/nvme0n1
    for p in /sys/block/sd*; do
        chmod 444 "/dev/${p##*/}"
        user "${p##*/}" "/dev/${p##*/}"
    done
    chmod 444 /dev/nvme0n1
    user nvme /dev/nvme0n1
    cd ..
}

{
    for c in /sys/class/nvme/nvme*; do nvme_drive "${c##*/}" & done
    for p in /sys/block/sd* /sys/block/sr*; do [ -e "$p" ] && scsi_drive "${p##*/}" & done
    wait
    odd
    unprivileged
} 2> /tmp/errors.txt

cat /tmp/errors.txt > errors.txt
tar cf /tmp/out.tar .
dd if=/tmp/out.tar of=/dev/vda bs=64k 2>/dev/null
sync
echo GUEST-DONE
poweroff -f
