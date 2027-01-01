# zmeu

A Blood library for Linux that opens real drives read-only, sends a closed list of queries, and hands the raw answers to
`zgriptor`. The program `zmeu-info` prints or saves them.

## Hard rules

1. **Read-only by construction.** Callers choose from the closed `Query` enum. No public function takes a raw CDB,
   opcode or NVMe command. The complete list:
   - NVMe admin: Identify (06h) controller and namespace; Get Log Page (02h), pages 02h and 81h
   - ATA: IDENTIFY DEVICE (ECh), IDENTIFY PACKET DEVICE (A1h), SMART (B0h) with features D0h and D1h only
   - SCSI: INQUIRY (12h) standard and VPD 00h, 80h, 83h, B1h; READ CAPACITY(16) (9Eh, service action 10h)
   - Block layer: `BLKGETSIZE64`, `BLKSSZGET`, `BLKPBSZGET`
2. No encoder, constant, comment or example for a command that erases, writes, formats, locks or reconfigures.
   `tools/readonly.py` fails if anything outside the list appears.
3. **Never open anything under `/dev` on the development machine.** Test with `Drive.Fake` and in QEMU. If a real drive is
   needed, give the maintainer the exact command to run.
4. Open with `O_RDONLY | O_NONBLOCK | O_CLOEXEC`. Never ask for write access, even if a command fails without it.
5. Everything a device returns is untrusted: wrong lengths and garbage give a typed error, never a trap.
6. Struct layouts and ioctl numbers are verified against the kernel headers, command layouts against the standards.
   What cannot be verified goes into `OPEN_QUESTIONS.md`, not into the code.
7. Report facts only. No claim that a drive is erased, healthy or compliant.

Ask the maintainer before widening the command list, adding a C file, or adding a dependency other than `zgriptor` and
`verify`. Do not publish releases. Pushing a tag `v*` publishes
one (`.github/workflows/release.yml`), so leave tags to the maintainer.

## Layout

- `linux.blood` is the only file with C bindings, ioctl numbers and pointers.
- `command.blood` turns a `Query` into bytes, `drive.blood` judges replies, `fake.blood` is the scripted drive.
- `facts.blood` asks everything that fits a drive. `capture.blood` redacts and writes fixtures as text.
- `zmeu-info/` is the program. Only its `capture.blood` writes files. `docs/DESIGN.md` explains the rest.

## Toolchain

- Blood 0.0.30, pinned in `workspace.blood`. The language is pre-alpha: read `share/skill/SKILL.md` in the toolchain and
  `blood guide ffi`, and look signatures up with `blood map --sig`.
- Done means `just all`: `blood check --all-errors`, `blood test`, `blood lint`, the read-only check with its self-test.
- After a change to `linux.blood`, also `tools/abi.sh` and `tools/emulated` (see its README).
- Tests go in `*_tests.blood`. Never present made-up or emulated data as real.
