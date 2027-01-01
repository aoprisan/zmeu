#!/usr/bin/env python3
"""Fails if this repository could send a command that is not in the list below, or open a drive for writing.

Usage: tools/readonly.py [--self-test] [ROOT]

It compares the source with the list here, instead of looking for known bad opcodes: an opcode that nobody thought of
is refused as well. To widen the list, change it here and in docs/DESIGN.md, and ask the maintainer first.
"""
import pathlib, re, shutil, sys, tempfile

# Every constant of command.blood. An opcode can only get into a command through one of them.
COMMAND = {
    "NVME_IDENTIFY": 0x06, "NVME_GET_LOG_PAGE": 0x02,
    "CNS_NAMESPACE": 0x00, "CNS_CONTROLLER": 0x01,
    "LOG_SMART": 0x02, "LOG_SANITIZE": 0x81, "LOG_RETAIN_EVENT": 0x8000, "LOG_512_BYTES": 0x007F0000, "NSID_ALL": 0xFFFFFFFF,
    "SCSI_INQUIRY": 0x12, "SCSI_SERVICE_ACTION_IN": 0x9E, "ACTION_READ_CAPACITY": 0x10, "SCSI_ATA_PASS_THROUGH": 0x85,
    "INQUIRY_EVPD": 0x01, "PAGE_SUPPORTED": 0x00, "PAGE_SERIAL": 0x80, "PAGE_IDENTIFICATION": 0x83, "PAGE_CHARACTERISTICS": 0xB1,
    "PASS_PIO_IN": 0x08, "PASS_ONE_WAY_IN": 0x0E, "PASS_ONE_BLOCK": 0x01,
    "ATA_IDENTIFY_DEVICE": 0xEC, "ATA_IDENTIFY_PACKET_DEVICE": 0xA1, "ATA_SMART": 0xB0,
    "SMART_READ_DATA": 0xD0, "SMART_READ_THRESHOLDS": 0xD1, "SMART_LBA_MID": 0x4F, "SMART_LBA_HIGH": 0xC2,
    "IDENTIFY_BYTES": 0x1000, "BLOCK_BYTES": 0x200, "INQUIRY_BYTES": 0x24, "PAGE_BYTES": 0xFC, "LARGE_PAGE_BYTES": 0x1000,
    "CAPACITY_BYTES": 0x20, "LOW_BYTE": 0xFF, "ONE_BYTE": 0x08,
}
# Numbers that the builders may contain: zero, the two CDB sizes, and the size of a block layer value.
LITERALS = {0, 6, 8, 16}
# The constants of linux.blood that reach the kernel.
KERNEL = {
    "OPEN_FLAGS": 0x80800, "MEMORY_ACCESS": 0x3, "MEMORY_KIND": 0x22,
    "IOCTL_SG_IO": 0x2285, "IOCTL_NVME_ADMIN": 0xC0484E41,
    "IOCTL_BLOCK_BYTES": 0x80081272, "IOCTL_BLOCK_LOGICAL": 0x1268, "IOCTL_BLOCK_PHYSICAL": 0x127B,
    "FROM_DEVICE": -3, "SENSE_BYTES": 96, "SENSE_AT": 0x200, "DATA_AT": 0x1000, "PAGE": 0x1000,
    "TYPE_MASK": 0xF000, "TYPE_BLOCK": 0x6000, "TYPE_CHARACTER": 0x2000,
}
# The only ways into the kernel, with the exact text that uses them.
CALLS = {
    "Sys.open(": ["Sys.open(name, OPEN_FLAGS)"],
    "Sys.sg_io(": ["Sys.sg_io(fd, IOCTL_SG_IO, mut h)"],
    "Sys.nvme_admin(": ["Sys.nvme_admin(fd, IOCTL_NVME_ADMIN, mut a)"],
    "Sys.number(": ["Sys.number(fd, request, mut n)"],
    "SgIoHdr {": ["pub struct SgIoHdr {", "let h = SgIoHdr {"],
    "NvmeAdminCmd {": ["pub struct NvmeAdminCmd {", "let a = NvmeAdminCmd {"],
    "run_scsi(": ["priv fn run_scsi(fd: i32, c: command.Scsi, timeout: Timeout)", "run_scsi(fd, c, timeout)"],
    "run_nvme(": ["priv fn run_nvme(fd: i32, c: command.Nvme, timeout: Timeout)", "run_nvme(fd, c, timeout)"],
    "run_block(": ["priv fn run_block(fd: i32, what: command.Block)", "run_block(fd, b)"],
}
SYMBOLS = ["open", "close", "ioctl", "mmap", "munmap", "memcpy"]
NUMBER = r"(?<![\w.])-?(?:0x[0-9a-fA-F_]+|0b[01_]+|\d[\d_]*)(?![\w.])"
SOURCES = (".c", ".h", ".cc", ".cpp", ".S", ".s", ".rs", ".zig", ".go", ".o", ".a", ".so")


def code(text):
    """The text without comments and string contents."""
    out = []
    for line in text.splitlines():
        line = re.sub(r'"(?:\\.|[^"\\])*"', '""', line)
        out.append(line.split("//")[0])
    return "\n".join(out)


def constants(text):
    return {m[1]: int(m[2].replace("_", ""), 0) for m in re.finditer(rf"^(?:priv |pub )?const (\w+): \w+ = ({NUMBER})$", text, re.M)}


def differences(name, have, want):
    for k in sorted(have.keys() | want.keys()):
        if have.get(k) != want.get(k):
            yield f"{name}: constant {k} is {have.get(k)}, the list says {want.get(k)}"


def check(root):
    bad = []
    files = [p for p in sorted(root.rglob("*")) if p.is_file() and not {".git", ".blood"} & set(p.relative_to(root).parts)]
    for p in files:
        if p.suffix in SOURCES:
            bad.append(f"{p.relative_to(root)}: only Blood sources are allowed")
    blood = {str(p.relative_to(root)): p.read_text() for p in files if p.suffix == ".blood"}
    for need in ("command.blood", "linux.blood", "package.blood"):
        if need not in blood:
            return [f"{need} is missing"]

    # 1. The command builders.
    text = code(blood["command.blood"])
    bad += differences("command.blood", constants(text), COMMAND)
    if len(re.findall(r"\bconst\b", text)) != len(COMMAND):
        bad.append("command.blood: a constant that is not a plain number")
    body = re.sub(r"^.*\bconst\b.*$", "", text, flags=re.M)
    types = re.sub(r"\[u8; 16\]|\bu(?:8|16|32|64)\b", "", body)
    for m in re.finditer(NUMBER, types):
        if int(m[0].replace("_", ""), 0) not in LITERALS:
            bad.append(f"command.blood: the number {m[0]} in a builder; give it a name and add it to the list")
    if re.search(r"'", body):
        bad.append("command.blood: a character literal in a builder")
    ops = [o.strip() for o in re.findall(r"\bopcode:([^,\n}]*)", body)]
    if sorted(ops) != ["NVME_GET_LOG_PAGE", "NVME_IDENTIFY", "u8"]:
        bad.append(f"command.blood: NVMe opcodes {ops}")
    cdbs = [[x.strip() for x in c.split(", ")] for c in re.findall(r"\bcdb: \[([^;\n]*)\]$", body, re.M)]
    if sorted(c[0] for c in cdbs) != ["SCSI_ATA_PASS_THROUGH", "SCSI_INQUIRY", "SCSI_SERVICE_ACTION_IN"] or any(len(c) != 16 for c in cdbs):
        bad.append(f"command.blood: CDBs {cdbs}")
    if len(re.findall(r"\bcdb\b", body)) != len(cdbs) + 1:
        bad.append("command.blood: a CDB that is not written out")
    for c in cdbs:
        if c[0] == "SCSI_SERVICE_ACTION_IN" and c[1] != "ACTION_READ_CAPACITY":
            bad.append("command.blood: another service action")
        if c[0] == "SCSI_ATA_PASS_THROUGH" and c[14] != "ata":
            bad.append("command.blood: the ATA command is not in byte 14")
    sent = re.findall(r"\bpass_through\((\w+), (\w+),", body)
    allowed = {("ATA_IDENTIFY_DEVICE", "0"), ("ATA_IDENTIFY_PACKET_DEVICE", "0"), ("ATA_SMART", "SMART_READ_DATA"), ("ATA_SMART", "SMART_READ_THRESHOLDS")}
    if set(sent) != allowed or len(re.findall(r"\bpass_through\(", body)) != len(allowed) + 1:
        bad.append(f"command.blood: ATA commands {sent}")

    # 2. The system calls.
    text = code(blood["linux.blood"])
    bad += differences("linux.blood", constants(text), KERNEL)
    for start, uses in CALLS.items():
        if text.count(start) != len(uses) or any(text.count(u) != 1 for u in uses):
            bad.append(f"linux.blood: `{start}` is used in another way than expected")
    if re.findall(r"\bdirection\b.*", text) != ["direction: i32 = FROM_DEVICE"]:
        bad.append("linux.blood: a transfer direction other than from the device")
    got = re.findall(r'= "(\w+)"$', blood["linux.blood"], re.M)
    if sorted(set(got)) != sorted(SYMBOLS):
        bad.append(f"linux.blood: C functions {got}")
    send = re.findall(r"match command\.build\((\w+)\)", text)
    if send != ["query"]:
        bad.append("linux.blood: a command that does not come from a Query")
    want = "symbols: [" + ", ".join(f'"{s}"' for s in SYMBOLS) + "]"
    if want not in blood["package.blood"]:
        bad.append("package.blood: other C functions")

    # 3. Nothing like it anywhere else.
    for name, raw in blood.items():
        text = code(raw)
        if name != "linux.blood" and re.search(r"\bextern\b|@c_fn|@ptr\b", text):
            bad.append(f"{name}: C bindings belong in linux.blood")
        if re.search(r"std\.Unsafe|std\.sys\.Process|\bspawn\b", text):
            bad.append(f"{name}: raw memory access or another program")
        if name.endswith("_tests.blood"):
            continue
        if name != "command.blood" and re.search(r"\b(?:command\.)?(?:Scsi|Nvme) \{[^}]*\b(?:cdb|opcode)\b", text):
            bad.append(f"{name}: builds a command")
        if name not in ("command.blood", "linux.blood") and re.search(r"\bcdb\b|\bopcode:", text):
            bad.append(f"{name}: builds a command")
        for m in re.finditer(r"\bFs\.(\w+)", text):
            reads = {"resolve", "stat", "exists", "read_text", "read"}
            if m[1] not in reads and not (name == "zmeu-info/capture.blood" and m[1] in {"create_dir_all", "write"}):
                bad.append(f"{name}: Fs.{m[1]}")
    return bad


# (file, text, replacement): each of them has to be refused.
BREAKS = [
    ("command.blood", "NVME_IDENTIFY: u8 = 0x06", "NVME_IDENTIFY: u8 = 0x07"),
    ("command.blood", "opcode: NVME_IDENTIFY", "opcode: 0"),
    ("command.blood", "opcode: NVME_IDENTIFY", "opcode: NVME_IDENTIFY + 16"),
    ("command.blood", "opcode: NVME_IDENTIFY", "opcode: 0x7"),
    ("command.blood", "pass_through(ATA_SMART, SMART_READ_DATA", "pass_through(ATA_SMART, ATA_SMART"),
    ("command.blood", "pass_through(ATA_IDENTIFY_DEVICE, 0", "pass_through(PAGE_CHARACTERISTICS, 0"),
    ("command.blood", "cdb: [SCSI_INQUIRY", "cdb: [LOW_BYTE"),
    ("command.blood", "ACTION_READ_CAPACITY, 0", "ONE_BYTE, 0"),
    ("command.blood", "priv const CNS_NAMESPACE", "priv const EXTRA: u8 = 0x11\npriv const CNS_NAMESPACE"),
    ("linux.blood", "OPEN_FLAGS: i32 = 0x80800", "OPEN_FLAGS: i32 = 0x80802"),
    ("linux.blood", "Sys.open(name, OPEN_FLAGS)", "Sys.open(name, OPEN_FLAGS | 2)"),
    ("linux.blood", "FROM_DEVICE: i32 = -3", "FROM_DEVICE: i32 = -2"),
    ("linux.blood", "i32 = FROM_DEVICE", "i32 = -2"),
    ("linux.blood", "IOCTL_BLOCK_LOGICAL: u64 = 0x1268", "IOCTL_BLOCK_LOGICAL: u64 = 0x1267"),
    ("linux.blood", '= "close"', '= "write"'),
    ("linux.blood", "match command.build(query)", "match anything(query)"),
    ("package.blood", '"memcpy"]', '"memcpy", "write"]'),
    ("drive.blood", "namespace zmeu\n", "namespace zmeu\nextern service Other {}\n"),
    ("drive.blood", "namespace zmeu\n", "namespace zmeu\npriv fn f() needs { std.sys.Fs } { std.sys.Fs.write(\"\", []) }\n"),
    ("drive.blood", "namespace zmeu\n", "namespace zmeu\npriv fn f() -> command.Nvme { command.Nvme { opcode: 1, nsid: 0, cdw10: 0, room: 0 } }\n"),
]


def self_test(root):
    failed = 0
    with tempfile.TemporaryDirectory() as tmp:
        for i, (name, old, new) in enumerate(BREAKS):
            copy = pathlib.Path(tmp) / str(i)
            shutil.copytree(root, copy, ignore=shutil.ignore_patterns(".git", ".blood", "*.out"))
            text = (copy / name).read_text()
            assert old in text, f"the self-test no longer finds {old!r} in {name}"
            (copy / name).write_text(text.replace(old, new, 1))
            if not check(copy):
                print(f"readonly: not noticed in {name}: {new!r}", file=sys.stderr)
                failed += 1
        extra = pathlib.Path(tmp) / "c"
        shutil.copytree(root, extra, ignore=shutil.ignore_patterns(".git", ".blood", "*.out"))
        (extra / "x.c").write_text("")
        if not check(extra):
            print("readonly: a C file was not noticed", file=sys.stderr)
            failed += 1
    if failed:
        sys.exit(1)
    print(f"ok: readonly self-test, {len(BREAKS) + 1} changes refused")


args = [a for a in sys.argv[1:] if a != "--self-test"]
root = pathlib.Path(args[0] if args else pathlib.Path(__file__).resolve().parent.parent)
problems = check(root)
for p in problems:
    print(f"readonly: {p}", file=sys.stderr)
if problems:
    sys.exit(1)
if "--self-test" in sys.argv:
    self_test(root)
print("ok: readonly")
