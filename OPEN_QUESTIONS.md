# Open questions

What is not verified is listed here, and not guessed in the code.

## Not tested

- **Real drives.** Nothing here has run on one.
- Running on arm64. The structs and numbers were only compared with its kernel headers.
- The NVMe sanitize log on any drive: QEMU 8.2.2 has no Sanitize command.
- Timeouts, unplugging and controller resets, other than with scripted drives.
- Kernels other than 6.8. Older ones may want `CAP_SYS_ADMIN` for every NVMe command.

## Not verified against the published standard

- SAT: read only as the proposal T10/04-262r8a. SAT-2 and later were not read.
- SPC and SBC: INQUIRY and READ CAPACITY(16) are from a vendor document, Seagate 100293068 Rev. J.
- SMART READ THRESHOLDS (D1h) is not in ACS-3. The feature number is from Linux and smartmontools, and QEMU answers it.
- ATA: from the draft ACS-3 Revision 5. ACS-4 and later were not read.
- Retain Asynchronous Event (Get Log Page, Dword 10 bit 15) came with NVMe 1.3. In older controllers the bit is reserved.
  They are expected to ignore it.

## Behaviour to confirm

- NVMe commands that time out and those that Linux cancels because of a reset both end with EINTR. Both are
  reported as a timeout.
- EINVAL from an ioctl is reported as "the driver does not know this request". In Linux 6.8 that is what drivers use it for;
  another cause was not found.
- Some USB bridges may hang on READ CAPACITY(16) or on VPD page 00h. Linux keeps lists of them; this program does not
  know these lists.
- CD drives are not asked for READ CAPACITY(16). MMC was not read.
- A page 83h longer than 4092 bytes of designators does not fit and is reported as malformed.
- A namespace that is not active answers with zeros, and is reported as malformed ("every byte is the same").
- Devices are recognised by their kernel names in `/dev`. Root can give a file there a wrong name.
- Vendor SMART attributes are kept in captures. Whether some drive hides an identifier in them is not known.

## For `zgriptor`

- It has no tag `v0.1.0` yet, so the dependency names the commit `36912d1`. Once that is tagged, change `rev` to
  `tag: "v0.1.0"` in `package.blood` and `zmeu-info/package.blood`, and run `blood pkg lock`.
- `scsi.Capacity16.decode` wants 32 bytes. Linux sends 16 for every ATA drive, and the rest is reserved. `zmeu.decode_capacity` fills them
  with zeros, but a capture keeps the 16 bytes as they came, and `zgriptor` refuses that fixture for now.
