#!/usr/bin/env python3
"""Copy a PSP EBOOT.PBP and set the disc ID in each disc's PSISOIMG header (+0x400, "_SLPS_01156" style).

POPS keys its per-game behaviour on that ID. The retrogametalk psx2psp Valkyrie Profile (USA) EBOOT (2022) has no
POPS config and uses _SLPS_01156 for discs 1 and 2; without the config and with the US IDs the camp menu hangs,
with Sony's config the PWS kill can hang (see TECHNICAL.md "PSP freeze"). The game ID in PARAM.SFO and the PSAR head
(saves, XMB) is left alone. Only the uncompressed headers change; the disc data blocks are copied as they are.

    python3 tools/psp_discid.py IN.PBP OUT.PBP --id SLPS_01156 [--id SLPS_01156 ...]   (one per disc, or one for all)
"""
from __future__ import annotations

import argparse
import shutil
import struct
import sys
from pathlib import Path


def disc_offsets(f) -> list[int]:
    f.seek(0)
    hdr = f.read(0x28)
    if hdr[:4] != b"\0PBP":
        raise ValueError("not a PBP")
    psar = struct.unpack_from("<I", hdr, 0x24)[0]
    f.seek(psar)
    head = f.read(0x400)
    if head[:12] == b"PSISOIMG0000":
        return [psar]
    if head[:16] != b"PSTITLEIMG000000":
        raise ValueError("unknown PSAR type")
    offs = [struct.unpack_from("<I", head, 0x200 + 4 * i)[0] for i in range(5)]
    return [psar + o for o in offs if o]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("src", type=Path)
    ap.add_argument("dst", type=Path)
    ap.add_argument("--id", action="append", required=True, help="e.g. SLPS_01156 (no leading underscore)")
    a = ap.parse_args(argv)
    if a.src.resolve() == a.dst.resolve():
        ap.error("dst must differ from src")
    a.dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(a.src, a.dst)
    with open(a.dst, "r+b") as f:
        offs = disc_offsets(f)
        ids = a.id * len(offs) if len(a.id) == 1 else a.id
        if len(ids) != len(offs):
            ap.error(f"{len(offs)} discs, {len(ids)} IDs")
        for o, did in zip(offs, ids):
            raw = ("_" + did).encode()
            if len(raw) != 11:
                ap.error(f"bad ID {did!r}")
            f.seek(o)
            if f.read(12) != b"PSISOIMG0000":
                raise ValueError(f"no PSISOIMG at {o:#x}")
            f.seek(o + 0x400)
            old = f.read(11)
            f.seek(o + 0x400)
            f.write(raw)
            print(f"disc at {o:#x}: {old.decode()} -> {raw.decode()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
