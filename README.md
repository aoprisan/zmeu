# zmeu

A [Blood](https://blood-lang.org) library for Linux that opens real drives **read-only**, asks them a short, closed list of
questions, and hands the raw answers to [`zgriptor`](https://github.com/aoprisan/zgriptor), which decodes them. The program
`zmeu-info` prints the result.

Nothing in this repository can erase, write, format, lock or reconfigure a drive: there is no code for it, and a check in CI
fails if an opcode outside the list appears.

> **Real drives are untested.** So far this has run only on drives that QEMU emulates. See [What was tested](#what-was-tested).

## zmeu-info

```sh
blood pkg fetch
blood build zmeu_info.main -o zmeu-info.out
sudo ./zmeu-info.out /dev/sda
sudo ./zmeu-info.out --json /dev/nvme0n1
sudo ./zmeu-info.out --capture my-disk /dev/sda
```

[Releases](https://github.com/aoprisan/zmeu/releases) have the program ready for x86-64 Linux with glibc 2.34 or newer.

It takes a whole drive: `/dev/sda`, `/dev/nvme0n1`, `/dev/nvme0` or `/dev/sg0`. Partitions, device mapper volumes and
anything else are refused before they are opened. `lsblk -d` lists the drives.

Each value comes with the structure that it was read from, so a USB bridge and the disk behind it are both visible. `missing`
lists every query without an answer, and the reason. The exit status is 0 if the drive answered anything, 1 if not, and 2
for a wrong command line.

`--capture DIR` saves the raw answers as `zgriptor` fixtures. Serial numbers, World Wide Names, EUI-64, NGUIDs and the
subsystem name are overwritten, areas that only the vendor understands are set to zero, and checksums are recomputed. **Read the files
before you publish them:** an identifier in a place that no specification names is found only if it also
stands in a known one. Save them on another drive than the one you ask: the files are written like any others.

### Before you run it on a real drive

- A sleeping disk may **wake up** to answer. None of this stops or parks a disk.
- A drive may count a command that it does not know in its own error log. To keep that rare, VPD pages are asked only if the drive
  lists them, SMART only if it is on, and the sanitize log only if the controller has the Sanitize command.
- Some USB bridges are known to hang on commands that Linux itself avoids for them, READ CAPACITY(16) above all. Do not try
  it first on a USB disk that is in use.
- Linux raises SCSI timeouts under 7 seconds to 7 seconds. A drive that does not answer can take the time of `--timeout` for each
  of up to 10 commands.

### Permissions

| To get | Linux wants |
|---|---|
| anything | read access to the device file: root, or its group (`disk`) |
| ATA answers, from any SATA or USB disk | `CAP_SYS_RAWIO` |
| NVMe SMART and sanitize logs | `CAP_SYS_ADMIN` |

Without the last two you still get the rest, and `missing` says which one was needed. Write access is never asked for.

## The library

```blood
provide { zmeu.Sys, zmeu.Drive.Linux("/dev/sda") } {
    let a = zmeu.ask(.ScsiReadCapacity16, zmeu.DEFAULT_TIMEOUT)?
    let c = zgriptor.scsi.Capacity16.decode(a.data)?
}
```

The program also provides `std.sys.Fs`, for example with `std.sys.Host`, and needs `allow_ffi: true` on its dependency.
`zmeu.facts.survey` asks everything that fits the drive. `Drive.Fake` is a scripted drive for tests. The design is in
[`docs/DESIGN.md`](docs/DESIGN.md).

## What was tested

| | |
|---|---|
| Scripted drives | good, short and random data, timeouts, a drive that vanishes, CHECK CONDITION, a bridge without pass-through, every error |
| QEMU 8.2.2, Linux 6.8, x86-64 | 3 NVMe, 3 SATA, 1 SAS-like SCSI, 1 USB drive and 1 CD drive: every answer is the same, byte for byte, as from `nvme-cli`, `sg3_utils`; facts compared with `smartctl`. Also refused devices, and a user without capabilities |
| The drives in QEMU | not one byte changed (SHA-256 before and after) |
| Kernel structs and ioctl numbers | compared with the headers for x86-64 and arm64 |
| **Real drives** | **not tested** |
| **Running on arm64** | **not tested** |
| NVMe sanitize log, real timeouts, unplugging | only with scripted drives: QEMU 8.2.2 has no Sanitize command |

`just all` runs the checks and tests, `just abi` the comparison with the headers, and `just emulated` the one in QEMU.

It reports what drives say about themselves. That does not show that a drive is erased, healthy or compliant with anything.

MIT licence.
