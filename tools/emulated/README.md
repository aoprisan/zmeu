# Emulated drives

Boots a small Linux in QEMU with nine emulated drives, runs `zmeu-info` on them, and compares the bytes with what `nvme-cli`,
`sg3_utils` and `smartctl` read in the same guest. Afterwards the drive images must have the same SHA-256 as before. They are
filled with a pattern first: on an empty drive nobody would see that something was erased.

**This is not a test on real hardware.** QEMU's drives follow the standards more closely than real ones, and have no
Sanitize command.

```sh
sudo apt-get install qemu-system-x86 busybox-static cpio zstd nvme-cli smartmontools sg3-utils
just emulated /tmp/zmeu-emulated     # about a minute
```

It needs an Ubuntu 24.04 x86-64 host. No device of the host is opened, not even `/dev/kvm`; the `/dev` names in
`guest-init.sh` exist only inside the guest. Adapted from `zgriptor`.
