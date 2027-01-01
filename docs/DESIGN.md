# Design

```text
Query ──command.build──> bytes ──Drive.send──> Reply ──judge──> Answer or Error ──facts.survey──> zgriptor.DriveFacts
                                   │
                     Drive.Linux or Drive.Fake
```

| File | What it does |
|---|---|
| `query.blood` | the closed list of questions |
| `command.blood` | `Query` to command bytes; pure |
| `drive.blood` | the `Drive` service, `judge` and `ask`, the error types |
| `linux.blood` | the only file with C bindings, ioctl numbers and pointers |
| `fake.blood` | a scripted drive |
| `facts.blood` | asks everything that fits a drive |
| `capture.blood` | redaction and the fixture format; pure |
| `explain.blood` | errors as text and as stable names |
| `zmeu-info/` | the program; only its `capture.blood` writes files |

## The complete list of commands

| Query | Command |
|---|---|
| `NvmeIdentifyController`, `NvmeIdentifyNamespace` | Identify 06h, CNS 01h and 00h |
| `NvmeSmartLog`, `NvmeSanitizeStatus` | Get Log Page 02h, pages 02h and 81h, with Retain Asynchronous Event set |
| `AtaIdentifyDevice`, `AtaIdentifyPacketDevice` | ECh, A1h in ATA PASS-THROUGH(16) |
| `AtaSmartData`, `AtaSmartThresholds` | B0h with features D0h, D1h in ATA PASS-THROUGH(16) |
| `ScsiInquiry`, and four pages | INQUIRY 12h, VPD 00h, 80h, 83h, B1h |
| `ScsiReadCapacity16` | 9Eh, service action 10h |
| `BlockBytes`, `BlockLogicalSize`, `BlockPhysicalSize` | `BLKGETSIZE64`, `BLKSSZGET`, `BLKPBSZGET`; nothing reaches the drive |

## Why nothing else can be sent

- `Query` has no case that carries bytes, an opcode or a CDB. Its only values are a namespace number and a choice of two
  buffer sizes.
- `Drive.Linux` builds commands only from a `Query`. The structs that the kernel reads have private fields, and the C functions are
  private to this package, although a program has to provide the service `zmeu.Sys` that holds them.
- Only transfers from the device exist, and the device is opened with `O_RDONLY | O_NONBLOCK | O_CLOEXEC`.
- A driver gets only its own ioctls: an NVMe ioctl never reaches a SCSI driver, nor the other way round.
- `tools/readonly.py` compares opcodes, numbers, open flags, ioctls and C functions in the source with its own list. It
  looks for what is allowed, not for what is known to be bad. `--self-test` changes copies of the source and expects each
  change to be refused. It reads text, so it protects against mistakes, not against someone who means to get around it.

## What a reply means

A call that returned is not a command that worked. `judge` checks, in this order:

1. SCSI: host status, driver status, SCSI status and sense data, then the count of missing bytes. NVMe: a positive
   return value is the status of the drive.
2. CHECK CONDITION after ATA PASS-THROUGH can mean success. It does if the sense key is NO SENSE or RECOVERED ERROR, and the
   returned registers say that the drive is ready without an error.
3. Length, a buffer of one repeated byte, ATA checksums, and whether `zgriptor` can decode it. Bridges report success and
   send nonsense. Data that only looks odd is not refused.

UNIT ATTENTION is asked again up to twice. Bytes after the end of a VPD page are cut off: they can be left over from an earlier
command.

Every error is one of: no permission (and which), not a drive, unsupported, timeout, gone, transport, device (with decoded sense
data), malformed, or another system error.

## Memory

The command, the sense data and the data buffer live in one private mapping. Its type is `linear`: code that forgets to unmap
it does not compile. Every copy in or out is checked against its size first. If the process is killed during a command, the
kernel owns the cleanup.

## Redaction

First every field that holds an identifier is overwritten, and vendor areas are set to zero. Then each identifier found is
searched for in all the other answers, as it is, with the bytes of each pair swapped, and written in hexadecimal. Lengths do not change,
an identifier of zeros stays zero, and two structures that agreed before still agree. `redacted:` in each file says
what was done.

## Sources

NVMe Base 2.1, ACS-3 Revision 5 (draft), T10/04-262r8a (ATA PASS-THROUGH), SPC-3 (draft) by way of `zgriptor`, and the Seagate SCSI
Commands Reference Manual 100293068 Rev. J. Kernel behaviour is from the source of Linux 6.8. No code was copied from any of
them.
