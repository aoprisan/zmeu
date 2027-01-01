#!/usr/bin/env python3
"""Compares what zmeu-info captured with nvme-cli, sg3_utils and smartctl in the same guest.

usage: compare.py OUT_DIRECTORY

The raw answers have to be the same bytes. The facts are compared with what smartctl, nvme-cli and the guest's
/sys say.
"""
import json
import pathlib
import sys

OUT = pathlib.Path(sys.argv[1])
passed, failed = 0, []


def check(where, got, want):
    global passed
    if got == want:
        passed += 1
    else:
        failed.append(f"{where}: zmeu {got!r}, expected {want!r}")


def fixture(path):
    """The header and the bytes of a fixture."""
    lines = path.read_text().splitlines()
    head = dict(x.split(": ", 1) for x in lines[1:6])
    data = bytes.fromhex("".join(x.split(": ")[1] for x in lines[7:]))
    check(f"{path} size", len(data), int(head["size"]))
    check(f"{path} first line", lines[0], "zgriptor-fixture 1")
    check(f"{path} kind", head["kind"], "emulated")
    return head, data


def load(path):
    return json.loads(path.with_suffix(".out").read_text())


def values(doc, key, source=None):
    """The reported values of one fact."""
    return [x["value"]["value"] for x in doc["drive"][key] if x["value"]["state"] == "reported" and source in (None, x["source"])]


def reasons(doc):
    return {m["query"]: m["reason"] for m in doc["missing"]}


def swapped(b):
    return bytes(b[i ^ 1] for i in range(len(b) & ~1))


def drive(d):
    name = d.name
    for run in ("info", "redacted", "text"):
        check(f"{name} {run} exit status", (d / f"{run}.status").read_text().strip(), "0")
    doc = load(d / "info")
    raw = {p.stem: fixture(p) for p in sorted((d / "raw").glob("*.hex"))}
    reference = {p.stem: p.read_bytes() for p in d.glob("*.bin") if p.stat().st_size}

    # 1. The bytes. The reference tools ask for more of the standard INQUIRY data than 36 bytes.
    if name.startswith("sr"):
        # A CD drive is not asked for its capacity, but QEMU's answers.
        reference.pop("scsi-read-capacity-16", None)
    if "scsi-read-capacity-16" in raw and "ata-identify-device" in raw:
        # Linux sends 16 of the 32 bytes for an ATA drive. sg_readcap does not say so, and writes zeros.
        check(f"{name} capacity length", len(raw["scsi-read-capacity-16"][1]), 16)
        check(f"{name} capacity rest", any(reference["scsi-read-capacity-16"][16:]), False)
        reference["scsi-read-capacity-16"] = reference["scsi-read-capacity-16"][:16]
    check(f"{name} structures", sorted(raw), sorted(reference))
    for q in sorted(raw.keys() & reference.keys()):
        want = reference[q][:36] if q == "scsi-inquiry" else reference[q]
        check(f"{name} {q} length", len(raw[q][1]), len(want))
        check(f"{name} {q} bytes", raw[q][1].hex(), want.hex())
        check(f"{name} {q} not redacted", raw[q][0]["redacted"], "none")
    check(f"{name} answered", sorted(a for a in doc["answered"] if not a.startswith("block-")), sorted(raw))

    # 2. What Linux says.
    sectors, logical, physical = map(int, (d / "linux.txt").read_text().split())
    check(f"{name} Linux sizes", [int(v["value"]) for v in doc["linux"].values()], [sectors * 512, logical, physical])

    # 3. Redaction.
    clean = {p.stem: fixture(p) for p in sorted((d / "redacted-files").glob("*.hex"))}
    check(f"{name} redacted structures", sorted(clean), sorted(raw))
    secrets = [s.encode() for s in values(doc, "serial")]
    secrets += [bytes.fromhex(i.split(":")[1]) for i in values(doc, "identifiers")]
    check(f"{name} has something to hide", bool(secrets), True)
    for q, (head, data) in clean.items():
        for s in secrets:
            check(f"{name} {q} free of {s!r}", s in data or s in swapped(data), False)
        check(f"{name} {q} same length", len(data), len(raw[q][1]))
        check(f"{name} {q} says what was replaced", head["redacted"] != "none", data != raw[q][1])
        if q in ("ata-identify-device", "ata-smart-data", "ata-smart-thresholds"):
            # IDENTIFY data without the signature A5h has no checksum to keep right.
            if data[510] == 0xA5 or q != "ata-identify-device":
                check(f"{name} {q} checksum", sum(data) % 256, 0)
    return doc


def nvme(d):
    doc, c, n = drive(d), json.loads((d / "controller.json").read_text()), json.loads((d / "namespace.json").read_text())
    shift = n["lbafs"][n["flbas"] & 15]["ds"]
    check(f"{d.name} serial", values(doc, "serial"), [c["sn"].strip()])
    check(f"{d.name} model", values(doc, "model"), [c["mn"].strip()])
    check(f"{d.name} firmware", values(doc, "firmware"), [c["fr"].strip()])
    check(f"{d.name} capacity", values(doc, "capacity_bytes"), [str(n["nsze"] << shift)])
    check(f"{d.name} block size", values(doc, "logical_block_bytes"), [str(1 << shift)])
    check(f"{d.name} identifiers", values(doc, "identifiers"), [f"{k}:{n[k]}" for k in ("nguid", "eui64") if set(n[k]) != {"0"}])
    # QEMU's controllers have no Sanitize command, so its log page is never asked for.
    check(f"{d.name} missing", reasons(doc), {"nvme-sanitize": "no_sanitize"})
    alone = load(d / "controller")
    check(f"{d.name} controller alone", reasons(alone), {"nvme-identify-namespace": "no_namespace", "nvme-sanitize": "no_sanitize",
          "block-bytes": "unsupported", "block-logical-size": "unsupported", "block-physical-size": "unsupported"})
    check(f"{d.name} controller and namespace", load(d / "named")["drive"], doc["drive"])
    check(f"{d.name} wrong namespace", "nvme-identify-namespace" in reasons(load(d / "wrong-namespace")), True)


def scsi(d):
    doc, s = drive(d), json.loads((d / "smartctl.json").read_text())
    name = (values(doc, "serial") + ["no serial"])[0]
    if d.name.startswith("sr"):
        none = "not_for_device_type"
        check(f"{name} missing", reasons(doc), {"scsi-vpd-unit-serial": "not_listed", "scsi-vpd-block-characteristics": "not_listed",
              "scsi-read-capacity-16": none, "ata-smart-data": none, "ata-smart-thresholds": none})
    elif "ata-identify-device" in doc["answered"]:
        check(f"{name} missing", reasons(doc), {})
        check(f"{name} model", values(doc, "model", "ata_identify_device"), [s["model_name"]])
        check(f"{name} serial", values(doc, "serial", "ata_identify_device"), [s["serial_number"]])
        check(f"{name} firmware", values(doc, "firmware", "ata_identify_device"), [s["firmware_version"]])
        check(f"{name} capacity", set(values(doc, "capacity_bytes")), {str(s["user_capacity"]["bytes"])})
        check(f"{name} block size", set(values(doc, "logical_block_bytes")), {str(s["logical_block_size"])})
        check(f"{name} checksums", values(doc, "checksum_valid"), [True, True] if fixture(d / "raw/ata-identify-device.hex")[1][510] != 0xA5 else [True] * 3)
        check(f"{name} conflicts", doc["drive"]["conflicts"], [])
    else:
        check(f"{name} ATA", [reasons(doc)[q] for q in ("ata-identify-device", "ata-smart-data", "ata-smart-thresholds")], ["unsupported", "no_identity", "no_identity"])
    # The same drive as a SCSI generic device: the same answers, but nothing from the block layer.
    alone = load(d / "generic")
    check(f"{name} generic", alone["drive"], doc["drive"])
    check(f"{name} generic missing", reasons(alone), reasons(doc) | {q: "unsupported" for q in ("block-bytes", "block-logical-size", "block-physical-size")})
    for p in (d / "raw").glob("*.hex"):
        check(f"{name} generic {p.stem}", fixture(d / "generic-files" / p.name)[1], fixture(p)[1])
    return name


def outcome(path):
    return path.with_suffix(".status").read_text().strip(), path.with_suffix(".err").read_text().strip()


found = []
for d in sorted(OUT.iterdir()):
    if d.name.startswith("EMULATED-NVME"):
        nvme(d)
        found.append(d.name)
    elif d.name.startswith("s"):
        found.append(scsi(d))
expected = ["EMULATED-ATA-0", "EMULATED-ATA-1", "EMULATED-CD-0", "EMULATED-NVME-0", "EMULATED-NVME-1", "EMULATED-NVME-2",
            "EMULATED-SCSI-0", "EMULATED-USB-0", "QM00005"]
check("drives", sorted(found), expected)

kind = "not a drive: not a block device, an NVMe controller or a SCSI generic device"
for name, device, text in [("virtio", "/dev/vda", "not a drive: it takes neither NVMe nor SCSI commands"), ("null", "/dev/null", kind),
                           ("console", "/dev/ttyS0", kind), ("directory", "/dev", kind), ("elsewhere", "/tmp/copy", "not a drive: not directly in /dev"),
                           ("missing", "/dev/nothing", "system error 2: No such file or directory")]:
    check(f"odd {name}", outcome(OUT / "odd" / name), ("1", f"zmeu-info: {device}: {text}"))
status, text = outcome(OUT / "odd/partition")
check("odd partition", (status, text.endswith("not a drive: a partition; open the whole drive")), ("1", True))

# Without capabilities. First the files are closed, then they can be read.
for name in ("closed-ata", "closed-nvme"):
    status, text = outcome(OUT / "user" / name)
    check(f"user {name}", (status, "no permission to read the device file" in text), ("1", True))
check("user NVMe", reasons(load(OUT / "user/nvme")), {"nvme-smart": "no_permission_cap_sys_admin", "nvme-sanitize": "no_sanitize"})
for p in sorted((OUT / "user").glob("sd?.out")):
    r = reasons(load(p.with_suffix("")))
    check(f"user {p.stem}", [r.get(q) for q in ("ata-identify-device", "ata-smart-data", "ata-smart-thresholds")], ["no_permission_cap_sys_rawio", "no_identity", "no_identity"])
    check(f"user {p.stem} identity", "scsi-inquiry" in load(p.with_suffix(""))["answered"], True)

for line in failed:
    print("FAIL", line[:600])
print(f"{len(found)} drives, {passed} checks passed, {len(failed)} failed")
sys.exit(1 if failed or passed < 500 else 0)
