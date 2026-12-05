#!/usr/bin/env python3
"""Import the battle subtitle text from vpsub into src/vpundub/subtitles/data/battle.json.

    python3 tools/import_bsub.py [--vpsub ../vpsub]

vpsub transcribed the US battle clips with faster-whisper (its build/battle/asr_{seq,clips,quips}_us.json,
language detection in lang_{seq,clips,quips}_us.json; quips = the short lines of slots 9-1020) and corrects them by
hand (src/vpsub/bsub_text.json). This tool applies the same rules as vpsub's tools/mkbsub.py (``load_asr`` and ``foreign``): wordless cries dropped and held letters
shortened (``bsub.clean_text``), one text per Great Magic chant (``bsub.unify_texts``), the hand-written lines
override, null removes a line, and clips not spoken in English get no subtitle unless written by hand. The result,
"slot/sid" -> text (sid in hex), is what the build reads; "_vc_only" (bsub_text.json's list, mkbsub ``vc_only``)
names the lines shown only in the title menu's Voice Collection, never in battle. ../vpsub is only read.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from vpundub.subtitles import bsub as B  # noqa: E402

OUT = ROOT / "src/vpundub/subtitles/data/battle.json"
ASR = ("build/battle/asr_seq_us.json", "build/battle/asr_clips_us.json", "build/battle/asr_quips_us.json")
LANG = ("build/battle/lang_seq_us.json", "build/battle/lang_clips_us.json", "build/battle/lang_quips_us.json")
FIXES = "src/vpsub/bsub_text.json"


def clip_key(stem: str) -> tuple[int, int] | None:
    """(slot, sample id) of a clip stem us_d<disc>_<slot>[_<item>]_<sid>."""
    m = re.fullmatch(r"us_d\d_(\d+)(?:_\d+)?_([0-9a-f]{4})", stem)
    return (int(m[1]), int(m[2], 16)) if m else None


def fixes(path: Path) -> dict[tuple[int, int], str | None]:
    out = {}
    for k, v in json.loads(path.read_text()).items():
        if not k.startswith("_"):
            slot, sid = k.split("/")
            out[(int(slot), int(sid, 16))] = v
    return out


def vc_only(path: Path) -> list[str]:
    """bsub_text.json's "_vc_only" keys, normalised to "slot/sid" (sid 4 hex digits)."""
    keys = {(int(k.split("/")[0]), int(k.split("/")[1], 16)) for k in json.loads(path.read_text()).get("_vc_only", [])}
    return [f"{slot}/{sid:04x}" for slot, sid in sorted(keys)]


def texts(asr: list[Path], lang: list[Path], fix: Path) -> dict[tuple[int, int], str]:
    out = {}
    for path in asr:
        for k, v in json.loads(path.read_text()).items():
            if (key := clip_key(k)) and (text := B.clean_text(v["text"].strip())):
                out[key] = text
    out = B.unify_texts(out)
    hand = fixes(fix)
    for key, v in hand.items():
        if v is None:
            out.pop(key, None)
        else:
            out[key] = v
    given = {k for k, v in hand.items() if v is not None}
    for path in lang:
        for k, v in json.loads(path.read_text()).items():
            if (key := clip_key(k)) and v["lang"] != "en" and key not in given:
                out.pop(key, None)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--vpsub", type=Path, default=ROOT.parent / "vpsub")
    a = ap.parse_args(argv)
    src = a.vpsub
    asr, lang, fix = [src / p for p in ASR], [src / p for p in LANG], src / FIXES
    t = texts(asr, lang, fix)
    head = subprocess.run(["git", "-C", str(src), "rev-parse", "--short", "HEAD"], capture_output=True,
                          text=True).stdout.strip()
    doc = {"_source": {"vpsub": head, "files": {str(p.relative_to(src)): hashlib.sha1(p.read_bytes()).hexdigest()[:12]
                                                for p in [*asr, *lang, fix]}},
           "_vc_only": vc_only(fix),
           **{f"{slot}/{sid:04x}": t[(slot, sid)] for slot, sid in sorted(t)}}
    OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(t)} battle lines ({len(doc['_vc_only'])} Voice Collection only) from vpsub {head} -> "
          f"{OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
