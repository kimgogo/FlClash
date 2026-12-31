#!/usr/bin/env python3
"""Fail if any x86_64 Mach-O slice in the given .app requires macOS > 10.15."""
import os
import struct
import sys

LIMIT = (10, 15)


def parse_minos(data, offset=0):
    """Return (cpu_type, minos tuple or None) for a thin Mach-O at offset."""
    magic = data[offset:offset + 4]
    if magic == b"\xcf\xfa\xed\xfe":  # MH_MAGIC_64 little endian
        endian = "<"
    elif magic == b"\xfe\xed\xfa\xcf":
        endian = ">"
    else:
        return None
    if len(data) < offset + 32:
        return None
    cpu_type, _sub, _ft, ncmds, _sizeofcmds, _flags, _res = struct.unpack_from(
        endian + "iiIIIII", data, offset + 4)
    pos = offset + 32
    minos = None
    for _ in range(ncmds):
        if pos + 8 > len(data):
            break
        cmd, cmdsize = struct.unpack_from(endian + "II", data, pos)
        if cmdsize < 8:
            break
        if cmd == 0x32:  # LC_BUILD_VERSION
            _platform, minos_raw = struct.unpack_from(endian + "II", data, pos + 8)
            minos = ((minos_raw >> 16) & 0xFFFF, (minos_raw >> 8) & 0xFF)
        elif cmd == 0x24:  # LC_VERSION_MIN_MACOSX
            minos_raw, = struct.unpack_from(endian + "I", data, pos + 8)
            minos = ((minos_raw >> 16) & 0xFFFF, (minos_raw >> 8) & 0xFF)
        pos += cmdsize
    return cpu_type, minos


def slices(data):
    magic = data[:4]
    if magic in (b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"):  # FAT
        endian = ">" if magic == b"\xca\xfe\xba\xbe" else "<"
        narch, = struct.unpack_from(endian + "I", data, 4)
        out = []
        pos = 8
        for _ in range(narch):
            cpu, _sub, off, _size, _align = struct.unpack_from(endian + "iiIII", data, pos)
            out.append((cpu, off))
            pos += 20
        return out
    if magic in (b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf"):
        parsed = parse_minos(data, 0)
        return [(parsed[0], 0)] if parsed else []
    return []


def main(root):
    bad = []
    checked = 0
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            path = os.path.join(dirpath, name)
            try:
                with open(path, "rb") as f:
                    data = f.read()
            except OSError:
                continue
            for cpu, off in slices(data):
                if cpu != 0x01000007:  # CPU_TYPE_X86_64
                    continue
                parsed = parse_minos(data, off)
                if not parsed:
                    continue
                checked += 1
                minos = parsed[1]
                rel = os.path.relpath(path, root)
                print(f"{rel}: x86_64 minos={minos}")
                if minos is None or minos > LIMIT:
                    bad.append((rel, minos))
    print(f"checked {checked} x86_64 slices")
    if checked == 0:
        print("FAIL: no x86_64 Mach-O found")
        return 1
    if bad:
        print("FAIL: slices above 10.15:")
        for rel, minos in bad:
            print(f"  {rel}: {minos}")
        return 1
    print("OK: all x86_64 slices <= 10.15")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
