# Plan

`zmeu` opens real drives on Linux, read-only, sends the few queries in `Query`, and gives the raw answers to
`zgriptor`, which decodes them. Each phase ends with `just all` clean and a commit.

| Phase | Content |
|---|---|
| 0 | Pinned package, `zgriptor` dependency, CI, licence, hard rules, the read-only check |
| 1 | `zmeu.command`, the `Drive` service, `Drive.Fake`, every error tested |
| 2 | `Drive.Linux` for NVMe |
| 3 | `Drive.Linux` for SCSI, then ATA through the SAT layer |
| 4 | `zmeu.facts` and the program `zmeu-info` |
| 5 | `zmeu-info --capture`, with identifiers redacted |

From phase 2 on the code is tested in a virtual machine against `nvme-cli`, `sg3_utils` and `smartctl`.

## Decisions

- The `zgriptor` tag `v0.1.0` did not exist when this was written. The dependency is pinned to the commit that
  should get the tag, and `package.blood` says what to change afterwards.
- A library in Blood cannot provide C functions by itself. So `zmeu.Sys` is public for a program to provide, but all
  its functions are private: a program cannot call them.
- A successful call proves little. One function, `judge`, decides what every reply means, and both the real and the
  scripted drive go through it.
- Redaction is part of the library and pure, so it is tested without a drive.

The result is described in `DESIGN.md`.
