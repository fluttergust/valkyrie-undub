"""vpundub CLI.

  python -m vpundub build --disc 1 [--us US.cue] [--jp JP.cue] [--out build/out]
                          [--no-verify-input] [--no-patch] [--no-code-patches]
                          [--no-subtitles] [--no-camp-option] [--no-box-filter] [--driver wait|overlap] [--no-fit-clips] [--whole-sectors N]
                          [--jp-restore NAME,NAME] [--no-jp-restore [NAME ...]] [--list-restorations]

The JP restorations are on by default: --no-jp-restore turns all off, --no-jp-restore NAME... only those,
--jp-restore NAME,... keeps only the named ones.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import restore
from .build import BuildError, build_disc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m vpundub")
    sp = ap.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("build", help="build an undubbed disc image")
    b.add_argument("--disc", type=int, choices=(1, 2), action="append",
                   help="disc number (repeatable)")
    b.add_argument("--us", type=Path, help="US .cue/.bin (single disc only)")
    b.add_argument("--jp", type=Path, help="JP .cue/.bin (single disc only)")
    b.add_argument("--out", type=Path, default=Path("build/out"),
                   help="output folder (build/out is the default build's slot link: use tools/buildslots.py build)")
    b.add_argument("--no-verify-input", action="store_true")
    b.add_argument("--no-patch", action="store_true")
    b.add_argument("--no-code-patches", action="store_true",
                   help="experiment: leave the boot exe, battle and field engines unpatched")
    b.add_argument("--no-subtitles", action="store_true",
                   help="leave out the Spiritual Concentration subtitles")
    b.add_argument("--no-camp-option", action="store_true",
                   help="leave the Subtitles row off the camp menu's Configure page")
    b.add_argument("--no-box-filter", action="store_true",
                   help="battle subtitles also while the game's battle message window is up (needs LLVM)")
    b.add_argument("--turbo", action="store_true",
                   help="add the held-button turbo (L2 + R2 held together: frame waits cut to a third; off by default "
                        "since 2026-12-01)")
    b.add_argument("--no-turbo", action="store_true",
                   help="the default (no turbo); kept so older scripts still work")
    b.add_argument("--no-battle-subtitles", action="store_true",
                   help="leave out the battle subtitles (Purify Weird Soul, Great Magic, boss and results lines)")
    b.add_argument("--no-battle-quips", action="store_true",
                   help="no subtitles for the battle quips (short spell names, taunts, call-outs; slots 9-1020)")
    b.add_argument("--no-voice-collection", action="store_true",
                   help="no subtitles in the title menu's Sound Mode > Voice Collection (slot 1 keeps only the "
                        "Subtitles option)")
    b.add_argument("--no-jp-credits", action="store_true",
                   help="keep the US ending credits (default: the cast lists the JP voice actors next to the EN "
                        "ones, plus the JP voice recording crew; disc 2)")
    b.add_argument("--driver", choices=("wait", "overlap"), default="wait",
                   help="sound driver patch: wait (release: the next line waits for a voice stream) or "
                        "overlap (trial: no wait, but a whole clip can cut the stream, see TECHNICAL)")
    b.add_argument("--whole-sectors", type=int, default=15,
                   help="trial: battle voice clips of up to N sectors play whole instead of streamed "
                        "(default 15 = original engine limit)")
    b.add_argument("--no-fit-clips", action="store_true",
                   help="keep every JP clip as is (no resampling of FIT_CLIPS such as slot 1630)")
    b.add_argument("--jp-restore", metavar="NAMES",
                   help="only these JP restorations (comma list; default: all of "
                        + ", ".join(restore.RESTORATIONS) + ")")
    b.add_argument("--no-jp-restore", nargs="*", metavar="NAME",
                   help="leave out the named JP restorations (no name: all of them)")
    b.add_argument("--no-text-fix", action="store_true",
                   help='keep the US spelling "Nifleheim" (default: "Niflheim" in all 20 places, textfix.py)')
    b.add_argument("--list-restorations", action="store_true", help="list the JP restorations and exit")
    a = ap.parse_args(argv)
    if a.list_restorations:
        for n, d in restore.RESTORATIONS.items():
            print(f"{n:15} {d}")
        return 0
    if not a.disc:
        ap.error("--disc is required")
    if a.out.is_symlink() and a.out.name in ("out", "out_candidate"):
        ap.error(f"{a.out} is a build slot link (tools/buildslots.py): build a new candidate with "
                 "`python3 tools/buildslots.py build`, or pass another --out")
    names = set(restore.RESTORATIONS)
    if a.jp_restore:
        names = {n.strip() for n in a.jp_restore.split(",") if n.strip()}
    if a.no_jp_restore is not None:
        names = names - set(a.no_jp_restore) if a.no_jp_restore else set()
    try:
        restore.selection(names | set(a.no_jp_restore or ()))
    except restore.RestoreError as e:
        ap.error(str(e))
    if (a.us or a.jp) and len(a.disc) > 1:
        ap.error("--us/--jp can only be used with a single --disc")
    if a.turbo and a.no_turbo:
        ap.error("--turbo and --no-turbo contradict each other")
    try:
        for d in a.disc:
            build_disc(d, a.us, a.jp, a.out, not a.no_verify_input, not a.no_patch,
                       log=lambda m, d=d: print(f"[disc {d}] {m}", flush=True),
                       code_patches=not a.no_code_patches, subtitles=not a.no_subtitles,
                       driver=a.driver, fit_clips=not a.no_fit_clips,
                       whole_sectors=a.whole_sectors, jp_restore=names,
                       battle_subtitles=not a.no_battle_subtitles,
                       camp_option=not a.no_camp_option, box_filter=not a.no_box_filter,
                       turbo=a.turbo and not a.no_turbo, battle_quips=not a.no_battle_quips,
                       voice_collection=not a.no_voice_collection,
                       jp_credits=not a.no_jp_credits, text_fixes=not a.no_text_fix)
    except BuildError as e:
        print(f"BUILD FAILED: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
