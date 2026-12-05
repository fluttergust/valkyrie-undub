#!/usr/bin/env python3
"""Compile the subtitle routines: overlay.c -> overlay.bin (visions), fmvsub.S -> fmvsub.bin (ending FMV),
optmenu.S -> optmenu_rt.json (in-game Subtitles option, linked at both title module ends),
bsub.c -> bsub_rt.bin + bsub_rt.json (battle subtitles, static layout),
vcsub.c -> vcsub_rt.json (Voice Collection subtitles, linked after the option code of both title modules).

The build uses the committed .bin files, so it needs no compiler. Run this after changing overlay.c/.ld,
fmvsub.S/.ld or the FMV cues (needs clang, ld.lld, llvm-objcopy, llvm-nm, llvm-objdump with the mipsel
target; the FMV data is assembled with the font of the US disc 1 image, ./roms):

    python3 tools/subtitle_overlay.py            # rewrite overlay.bin and fmvsub.bin
    python3 tools/subtitle_overlay.py --check    # exit 1 if either .bin is not what its source compiles to

The battle runtime is compiled from the text, glyph subset and record layout of a build without battle
subtitles (both discs, built into a temporary folder: about ten minutes); its font tables are compiled apart
from the code (which sees only their declarations) and left zero (the build fills them from the disc). The Voice Collection code is compiled from the same build (its tables: text and
glyphs, filled by the build as well). ``--no-battle`` skips both.

``hook`` must stay at subtitles.patch.HOOK (update the constant if overlay.c moves it). For fmvsub.bin the
data addresses are printed as ``LAYOUT``; fmvsub.LAYOUT must match (``--check`` compares them).
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vpundub.subtitles import patch  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--no-battle", action="store_true", help="skip the battle runtime (bsub.c)")
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as t:
        code, syms = patch.compile_overlay(Path(t))
    if syms["hook"] != patch.HOOK:
        print(f"hook at {syms['hook']:#x}, expected {patch.HOOK:#x}")
        return 1
    target = patch.HERE / "overlay.bin"
    rc = 0
    if a.check:
        same = target.read_bytes() == code
        print(f"overlay.bin {'matches' if same else 'differs from'} overlay.c ({len(code)} bytes)")
        rc |= not same
    else:
        target.write_bytes(code)
        print(f"{target}: {len(code)} bytes, hook {syms['hook']:#x}, subdata {syms['subdata']:#x}")
    rc |= fmv(a.check)
    rc |= options(a.check)
    return rc if a.no_battle else rc | battle(a.check)


def battle_inputs(disc: int, work: Path):
    """(archive, plan JSON) the battle step of a default build of ``disc`` starts from."""
    import json
    from vpundub.build import _archive, _open, build_disc
    r = build_disc(disc, out_dir=work, patch=False, battle_subtitles=False, turbo=False, log=lambda m: None)
    arch, _ = _archive(_open(r.cue_path))
    return arch, json.loads((work / f"plan_disc{disc}.json").read_text())


def battle(check: bool) -> int:
    from vpundub.subtitles import battle as bt
    from vpundub.archive import slz
    from vpundub.subtitles import cues
    from vpundub.subtitles import options as O
    from vpundub.subtitles import vcsub as V
    hdrs, vch = {}, {}
    with tempfile.TemporaryDirectory(dir=Path("build")) as t:
        for disc in (1, 2):
            arch, plan = battle_inputs(disc, Path(t) / f"d{disc}")
            hdrs[disc] = bt.battle_header(arch, plan)
            st = bt.records(arch, plan)
            vc, _ = V.entries(slz.decompress(arch[O.OVL_SLOT]), st["vc_per"])
            tabs = V.pack(st["font"], vc, cues)
            vch[disc] = (V.header(*tabs), V.data_source(*tabs, pattern=True))
    if hdrs[1][0] != hdrs[2][0] or vch[1] != vch[2]:
        print("battle runtime: the discs need different runtimes (not supported)")
        return 1
    rc = voice_collection(V, vch[1], check)
    _, sub, scan, sidmap = hdrs[1]
    if check:
        old_bin, old_json = bt.RT_BIN.read_bytes(), bt.RT_JSON.read_text()
        try:
            with tempfile.TemporaryDirectory() as t:
                bt.write_committed(sub, scan, sidmap, Path(t))
            same = bt.RT_BIN.read_bytes() == old_bin and bt.RT_JSON.read_text() == old_json
        finally:
            bt.RT_BIN.write_bytes(old_bin)
            bt.RT_JSON.write_text(old_json)
        print(f"bsub_rt.bin {'matches' if same else 'differs from'} bsub.c ({len(old_bin)} B)")
        return rc | (0 if same else 1)
    with tempfile.TemporaryDirectory() as t:
        meta = bt.write_committed(sub, scan, sidmap, Path(t))
    print(f"bsub_rt.bin: {len(meta['regions'])} regions, {sum(n for _, n in meta['regions'])} B, "
          f"vsync_hook {meta['syms']['vsync_hook']:#x}, frame {meta['syms']['frame']:#x}, "
          f"{len(sub.glyphs)} glyphs, scan {scan:#x}")
    return rc


def voice_collection(V, src: tuple[str, str], check: bool) -> int:
    """vcsub_rt.json from the header and the pattern tables ``src`` (written, or compared with --check)."""
    import json
    old = V.RT_JSON.read_text() if V.RT_JSON.exists() else None
    try:
        with tempfile.TemporaryDirectory() as t:
            meta = V.write_committed(Path(t), *src)
        new = V.RT_JSON.read_text()
    finally:
        if check and old is not None:
            V.RT_JSON.write_text(old)
    if check:
        print(f"vcsub_rt.json {'matches' if new == old else 'differs from'} vcsub.c")
        return 0 if new == old else 1
    print(f"{V.RT_JSON}: " + ", ".join(f"{k}: {len(v['code']) // 2} B code, end {v['syms']['bss_end']:#x}"
                                       for k, v in meta["images"].items()))
    return 0


def fmv(check: bool) -> int:
    from vpundub.build import DEFAULT_CUE, _archive, _open
    from vpundub.subtitles import fmvsub
    from vpundub.subtitles.font import Font, find_font
    us, _ = _archive(_open(Path(DEFAULT_CUE[("us", 1)])))
    with tempfile.TemporaryDirectory() as t:
        img, syms = fmvsub.compile(Path(t), Font(find_font(us)))
    lay = {k: syms[k] for k in fmvsub.LAYOUT}
    code = img[:syms["cols"] - fmvsub.HOOK]
    target = fmvsub.HERE / "fmvsub.bin"
    text = "LAYOUT = {" + ", ".join(f'"{k}": {v}' if k == "WT" else f'"{k}": {v:#010X}'.replace("0X", "0x")
                                    for k, v in lay.items()) + "}"
    if check:
        same = target.read_bytes() == code and lay == fmvsub.LAYOUT
        print(f"fmvsub.bin {'matches' if same else 'differs from'} fmvsub.S ({len(code)} B code, {len(img)} B "
              f"with data); {text}")
        return 0 if same else 1
    target.write_bytes(code)
    print(f"{target}: {len(code)} B code, {len(img)} B with data, "
          f"{fmvsub.RAM_ROOM - len(img)} B of RAM left (slot {fmvsub.SLOT} grows past {fmvsub.SLOT_LEN - fmvsub.DATA_END} B)")
    if lay != fmvsub.LAYOUT:
        print(f"update fmvsub.py: {text}")
        return 1
    return 0



def options(check: bool) -> int:
    import json
    from vpundub.subtitles import options as O
    with tempfile.TemporaryDirectory() as t:
        if check:
            meta = json.loads(O.RT_JSON.read_text())
            want = {f"{b:#x}": O.compile(Path(t) / f"{b:x}", b)[0].hex() for b in O.bases()}
            camp = O.compile_camp(Path(t) / "camp", O.CAMP_LINK)[0].hex()
            same = (meta["source"] == O.source_hash() and {k: v["code"] for k, v in meta["images"].items()} == want
                    and meta.get("camp", {}).get("code") == camp)
            print(f"optmenu_rt.json {'matches' if same else 'differs from'} optmenu.S / campmenu.S")
            return 0 if same else 1
        meta = O.write_committed(Path(t))
    print(f"{O.RT_JSON}: " + ", ".join(f"{k}: {len(v['code']) // 2} B" for k, v in meta["images"].items())
          + f", camp {meta['camp']['base']}: {len(meta['camp']['code']) // 2} B")
    return 0


if __name__ == "__main__":
    sys.exit(main())
