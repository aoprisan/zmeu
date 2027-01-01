default: all

check:
    blood check --all-errors

test:
    blood test

lint:
    blood lint

# Fails if an opcode, ioctl, open flag or C function outside the list appears.
readonly:
    python3 tools/readonly.py --self-test

# Compares structs and ioctl numbers with the kernel headers of x86-64 and arm64.
abi:
    tools/abi.sh

# Runs zmeu-info in a virtual machine and compares it with the reference tools. Needs QEMU.
emulated dir="/tmp/zmeu-emulated":
    blood build zmeu_info.main -o zmeu-info.out
    tools/emulated/build.sh ./zmeu-info.out {{dir}}
    tools/emulated/run.sh {{dir}}
    python3 tools/emulated/compare.py {{dir}}/out

all: check test lint readonly
