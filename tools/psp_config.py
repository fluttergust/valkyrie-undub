#!/usr/bin/env python3
"""Copy a PSP EBOOT.PBP and replace or edit the POPS config in each disc's PSISOIMG header (+0x420, 272 bytes).

For PSP config experiments (TECHNICAL.md "PSP freeze after a PWS kill"). The config is two revision u32s, then
two sets (+0x08 and +0x8c) of 33 u32 values, one per POPS compatibility command (+0x08 = command 0xFFFFFFFF,
command n at +0x0c + 4n; 0xFFFFFFFF = not set; meanings: https://www.psdevwiki.com/psp/POPS). Valkyrie Profile's
(pop-fe pspconfigs) sets command 0x0B = 0x10004 (+0x38) and 0x11 = 0x800123CC (+0x50, clear the code cache when
the SLZ decompressor is recompiled), the same at +0xbc / +0xd4; Momotarou Densetsu 7's (SLPS-01156, the ID the
retrogametalk EBOOT borrows) sets only command 0x00 = 7 (code analyzer flags, +0x0c and +0x90). Only the
uncompressed headers change.

    python3 tools/psp_config.py IN.PBP OUT.PBP [--config FILE] [--set 0x0c=7 --set 0x90=7] [--clear]
    python3 tools/psp_config.py EBOOT.PBP --inplace --set 0x0c=7 --set 0x90=7    (the fix, tools/psp_build.sh)
    python3 tools/psp_config.py IN.PBP --dump

Fix for the PWS-kill freeze (user's PSP tests, 2026-11-27): Valkyrie Profile's config plus Momotarou's command
0x00 = 7 (+0x0c, and +0x90 in the second set). Momotarou's config alone fixes the battle but hangs the Yumei scene.
"""
from __future__ import annotations

import argparse
import shutil
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from psp_discid import disc_offsets  # noqa: E402

BASE = 0x420
SIZE = 0x110


def dump(cfg: bytes) -> str:
    out = []
    for o in range(0, len(cfg) - 3, 4):
        v = struct.unpack_from("<I", cfg, o)[0]
        if v != 0xFFFFFFFF:
            out.append(f"+{o:#04x}={v:#x}")
    return " ".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("src", type=Path)
    ap.add_argument("dst", type=Path, nargs="?")
    ap.add_argument("--config", type=Path, help="272-byte config file to write (default: keep the current one)")
    ap.add_argument("--clear", action="store_true", help="no config (all zero), like vppsp --no-config")
    ap.add_argument("--set", action="append", default=[], help="OFF=VALUE, a u32 at that config offset")
    ap.add_argument("--dump", action="store_true")
    ap.add_argument("--inplace", action="store_true", help="edit IN.PBP itself (no dst)")
    a = ap.parse_args(argv)
    if a.dump:
        with open(a.src, "rb") as f:
            for o in disc_offsets(f):
                f.seek(o + BASE)
                print(f"disc at {o:#x}: {dump(f.read(SIZE))}")
        return 0
    if a.inplace:
        if a.dst is not None:
            ap.error("--inplace takes no dst")
        a.dst = a.src
    elif a.dst is None or a.src.resolve() == a.dst.resolve():
        ap.error("dst must be given and differ from src (or use --inplace)")
    sets = []
    for s in a.set:
        k, v = s.split("=")
        k, v = int(k, 0), int(v, 0)
        if k % 4 or not 0 <= k < SIZE:
            ap.error(f"bad offset {k:#x}")
        sets.append((k, v))
    new = a.config.read_bytes() if a.config else None
    if new is not None and len(new) != SIZE:
        ap.error(f"{a.config}: {len(new)} bytes, expected {SIZE}")
    if not a.inplace:
        a.dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(a.src, a.dst)
    with open(a.dst, "r+b") as f:
        for o in disc_offsets(f):
            f.seek(o)
            if f.read(12) != b"PSISOIMG0000":
                raise ValueError(f"no PSISOIMG at {o:#x}")
            f.seek(o + BASE)
            cfg = bytearray(f.read(SIZE))
            old = dump(cfg)
            if a.clear:
                cfg = bytearray(SIZE)
            if new is not None:
                cfg = bytearray(new)
            for k, v in sets:
                struct.pack_into("<I", cfg, k, v)
            f.seek(o + BASE)
            f.write(cfg)
            print(f"disc at {o:#x}: [{old}] -> [{dump(cfg)}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
