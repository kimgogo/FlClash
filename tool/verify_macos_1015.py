#!/usr/bin/env python3
"""Fail if the given .app cannot run on macOS 10.15 x86_64.

Checks: expected binaries present, every Mach-O has an x86_64 slice,
every x86_64 slice requires macOS <= 10.15, LSMinimumSystemVersion
<= 10.15, FLTEnableImpeller off. AppIcon.icns absence only warns.
"""
import os
import plistlib
import struct
import sys

LIMIT = (10, 15)
CPU_X86_64 = 0x01000007
EXPECTED = [
    "Contents/MacOS/FlClash",
    "Contents/MacOS/FlClashCore",
    "Contents/Library/LoginItems/FlClashHost.app/Contents/MacOS/FlClashHost",
    "Contents/Helpers/flc",
    "Contents/Frameworks/FlutterMacOS.framework/Versions/A/FlutterMacOS",
    "Contents/Frameworks/App.framework/Versions/A/App",
]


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
    """Return list of (cpu, offset), or 'fat64'/'thin32' markers."""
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
    if magic in (b"\xca\xfe\xba\xbf", b"\xbf\xba\xfe\xca"):
        return "fat64"
    if magic in (b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xce"):
        return "thin32"
    if magic in (b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf"):
        parsed = parse_minos(data, 0)
        return [(parsed[0], 0)] if parsed else []
    return []


def main(root):
    bad = []
    checked = 0
    for rel in EXPECTED:
        if not os.path.isfile(os.path.join(root, rel)):
            bad.append((rel, "missing expected binary"))
    plist_path = os.path.join(root, "Contents/Info.plist")
    try:
        with open(plist_path, "rb") as f:
            plist = plistlib.load(f)
    except Exception as e:
        plist = {}
        bad.append(("Contents/Info.plist", f"unreadable: {e}"))
    lsmin = plist.get("LSMinimumSystemVersion")
    print(f"LSMinimumSystemVersion={lsmin} FLTEnableImpeller={plist.get('FLTEnableImpeller')}")
    try:
        parts = tuple(int(x) for x in str(lsmin).split(".")[:2])
    except ValueError:
        parts = None
    if parts is None or parts > LIMIT:
        bad.append(("Contents/Info.plist", f"LSMinimumSystemVersion={lsmin}"))
    if plist.get("FLTEnableImpeller") is not False:
        bad.append(("Contents/Info.plist", "FLTEnableImpeller is not false"))
    if not os.path.isfile(os.path.join(root, "Contents/Resources/AppIcon.icns")):
        print("WARN: Contents/Resources/AppIcon.icns missing (generic icon on 10.15)")
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                continue
            try:
                with open(path, "rb") as f:
                    data = f.read()
            except OSError:
                continue
            rel = os.path.relpath(path, root)
            found = slices(data)
            if found in ("fat64", "thin32"):
                bad.append((rel, f"unsupported Mach-O form {found}"))
                continue
            if not found:
                continue
            if all(cpu != CPU_X86_64 for cpu, _off in found):
                bad.append((rel, "Mach-O without x86_64 slice"))
                continue
            for cpu, off in found:
                if cpu != CPU_X86_64:
                    continue
                parsed = parse_minos(data, off)
                if not parsed:
                    bad.append((rel, "unparseable x86_64 slice"))
                    continue
                checked += 1
                minos = parsed[1]
                print(f"{rel}: x86_64 minos={minos}")
                if minos is None or minos > LIMIT:
                    bad.append((rel, minos))
    print(f"checked {checked} x86_64 slices")
    if checked == 0:
        print("FAIL: no x86_64 Mach-O found")
        return 1
    if bad:
        print("FAIL:")
        for rel, why in bad:
            print(f"  {rel}: {why}")
        return 1
    print("OK: app can run on macOS 10.15 x86_64")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
