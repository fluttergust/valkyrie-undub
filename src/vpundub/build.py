"""End-to-end undub build: US disc + JP disc -> undubbed US disc (+ xdelta patch whose
source is the US and JP images joined, so it holds almost no game data).

    python -m vpundub build --disc 1            # default ROM paths (see README)
    python -m vpundub build --disc 2 --us X.cue --jp Y.cue --out build/out

Pipeline (each step is deterministic):
  1. verify input SHA-1 (Redump) unless --no-verify-input
  2. read VALKYRIE.BIN from both images (disc layer)
  3. voice plan (mapping.voicemap.build_plan) and apply it
  4. rebuild the archive keeping the US file size (filler tail absorbs growth)
  5. Spiritual Concentration subtitles: the world-map module (slot 4796) gets the
     subtitle overlay and pages timed by the undub's clips (subtitles/patch.py), the FMV
     player (pack 4616) the ending-FMV subtitle routine (subtitles/fmvsub.py), and
     the archive is rebuilt with it
  6. rebuild the disc from the US template (VALKYRIE.BIN and the boot
     executable's small code patch, see codepatch.py, change)
  7. verify the output: EDC/ECC, TOC, every replacement, invariants
  8. write <out>/<name>.bin/.cue, plan JSON, manifest JSON, xdelta3 patch
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .archive import slz
from .archive.archive import Archive
from .assets.voice import find_sounds, parse_pack, parse_sound, sound_bytes
from .codepatch import DRIVERS, EXE_NAME, SLOT_PATCHES, apply_slot_patches, patch_exe, whole_limit_patches, patched_slot_data, slot_patches
from .disc.image import DiscImage, write_cue
from .disc.iso9660 import parse, rebuild
from .mapping.scenefix import apply_scene_waits, by_slot, patched_item
from .mapping.voicemap import FIT_CLIPS, apply_plan, build_plan, jp_whole_clip, would_stream

REDUMP_SHA1 = {
    ("us", 1): "fa13cbde448a47fa87b6c7829df1c5e6215f5f66",
    ("us", 2): "7cc65766b46273b4ee166269170ecbaa433908fd",
    ("jp", 1): "463af3fc81befbbf92c89c47b16dac72fc85f30d",
    ("jp", 2): "b992244720af08b97e37c1fba8dc6e86790c7fbc",
}
DEFAULT_CUE = {
    ("us", n): Path(f"roms/us/Valkyrie Profile (USA) (Disc {n})/Valkyrie Profile (USA) (Disc {n}).cue")
    for n in (1, 2)
} | {
    ("jp", n): Path(f"roms/japan/Valkyrie Profile (Japan) (Disc {n})/Valkyrie Profile (Japan) (Disc {n}).cue")
    for n in (1, 2)
}
VERSION = "0.1.0"


class BuildError(RuntimeError):
    pass


def sha1_file(p: Path) -> str:
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def _open(p: Path) -> DiscImage:
    return DiscImage.from_cue(p) if p.suffix.lower() == ".cue" else DiscImage(p)


def _archive(img: DiscImage) -> tuple[Archive, int]:
    vol = parse(img)
    e = vol.find("VALKYRIE.BIN")
    return Archive.from_bytes(img.read_form1(e.lba, e.size), base_lba=e.lba), e.lba


def _voice_archive(us: Archive, jp: Archive, base: int) -> Archive:
    """The undub's archive with only the JP voices and scene waits (no code patches, no subtitles): what
    the subtitle timing reads its clip lengths from."""
    new = apply_scene_waits(us, apply_plan(us, jp, build_plan(us, jp)))
    return Archive.from_bytes(us.build(new, keep_size=True), base_lba=base)


def _other_disc(disc: int, verify_input: bool, log) -> tuple[int, Archive, Archive]:
    """``(disc, US archive, undub voice archive)`` of the other disc, from its default images: the
    subtitles take each vision from the disc that holds all its clips (subtitles.pages.merge_discs)."""
    o = 3 - disc
    imgs = {k: _open(Path(DEFAULT_CUE[(k, o)])) for k in ("us", "jp")}
    if verify_input:
        for k, img in imgs.items():
            log(f"hash disc {o} {k} input (subtitle data of both discs)")
            if sha1_file(img.path) != REDUMP_SHA1[(k, o)]:
                raise BuildError(f"{img.path}: not the Redump dump of disc {o} (use --no-verify-input to override)")
    us, base = _archive(imgs["us"])
    jp, _ = _archive(imgs["jp"])
    return o, us, _voice_archive(us, jp, base)


@dataclass
class BuildResult:
    bin_path: Path
    cue_path: Path
    manifest: dict


def verify_subtitle_slot(us_data: bytes, out_data: bytes) -> None:
    """The world-map module: the US module with only the vision-step call redirected, then the overlay."""
    from .subtitles import patch as sp
    u, a = slz.decompress(us_data), slz.decompress(out_data)
    h = sp.HOOK_SITE - sp.MODULE_BASE
    if len(u) != sp.MODULE_LEN or a[:h] != u[:h] or a[h + 4:sp.MODULE_LEN] != u[h + 4:]:
        raise BuildError(f"slot {sp.MODULE_SLOT}: module changed outside the hook site")
    if a[h:h + 4] != sp.jal(sp.HOOK).to_bytes(4, "little"):
        raise BuildError(f"slot {sp.MODULE_SLOT}: hook site not redirected")
    if not a[sp.MODULE_LEN:].startswith(sp.overlay_code()) or sp.OVERLAY_BASE + len(a) - sp.MODULE_LEN > sp.SAVE_BUF:
        raise BuildError(f"slot {sp.MODULE_SLOT}: overlay missing or too large")


def verify_fmv_slot(us_data: bytes, out_data: bytes) -> None:
    """Pack 4616: the US pack with only the FMV player's hook pair changed and the routine appended."""
    from .subtitles import fmvsub
    try:
        fmvsub.verify_slot(us_data, out_data)
    except fmvsub.FmvError as e:
        raise BuildError(str(e)) from e


def verify_output(out_img: DiscImage, us: Archive, jp: Archive, plan, new: dict[int, bytes],
                  log=print, subtitle_slots: dict | None = None, fit: frozenset = FIT_CLIPS,
                  code_patches: tuple = SLOT_PATCHES, extra_checks: dict | None = None) -> dict:
    """Independent checks on the written image. Raises BuildError on failure."""
    from .disc.__main__ import verify_image

    log("verify: EDC/ECC and headers of every sector")
    bad = verify_image(out_img)
    if bad:
        raise BuildError(f"{len(bad)} sectors with bad EDC/ECC, first {bad[:5]}")
    log("verify: archive TOC and contents")
    arc, _ = _archive(out_img)
    if arc.order != us.order:
        raise BuildError("slot order changed")
    for slot in us.order:
        expect = new.get(slot, us[slot])
        if arc[slot].rstrip(b"\0") != expect.rstrip(b"\0"):
            raise BuildError(f"slot {slot}: content mismatch")
    log("verify: replacements and invariants")
    # each battle subtitle check verifies its own change (records; a pack copy's trimmed clip) and returns the
    # slot without it, which the checks below then see
    view = {slot: check(arc[slot]) for slot, check in (extra_checks or {}).items()}
    for r in plan.replacements:
        data = view.get(r.slot, arc[r.slot])
        refs = [x for x in find_sounds(r.slot, data) if x.item == r.item]
        if len(refs) != 1 or sound_bytes(data, refs[0]) != jp_whole_clip(jp, r, fit)[0]:
            raise BuildError(f"slot {r.slot} item {r.item}: replacement not applied")
    seq = {sp.slot for sp in plan.sequence_packs}
    code = slot_patches(code_patches)
    for slot in new:
        u, a = us[slot], arc[slot]
        a = view.get(slot, a)
        if slot in (subtitle_slots or {}):
            subtitle_slots[slot](u, a)
            continue
        if slot in code:
            if slz.decompress(a) != patched_slot_data(u, code[slot]):
                raise BuildError(f"slot {slot}: code patch mismatch")
            continue
        if slz.is_slz(u) or u[:4] == b"\x60\x01\x01\x80":
            raise BuildError(f"slot {slot}: code/video entry modified")
        if (parse_sound(u) is None) != (parse_sound(a) is None) or \
           (parse_pack(u) is None) != (parse_pack(a) is None):
            raise BuildError(f"slot {slot}: entry kind changed")
        if parse_pack(u) and slot not in seq:
            if [i.tag for i in parse_pack(u)] != [i.tag for i in parse_pack(a)]:
                raise BuildError(f"slot {slot}: pack layout changed")
            voice = {x.item for x in find_sounds(slot, u)}
            scene = by_slot().get(slot, {})
            for i, (x, y) in enumerate(zip(parse_pack(u), parse_pack(a))):
                if i in scene:
                    if slz.decompress(a[y.offset:y.offset + y.size]) != patched_item(u, i, scene[i]):
                        raise BuildError(f"slot {slot} item {i}: scene timing patch mismatch")
                    continue
                if i not in voice and u[x.offset:x.offset + x.size] != a[y.offset:y.offset + y.size]:
                    raise BuildError(f"slot {slot} item {i}: non-voice item modified")
    return {"sectors_checked": len(out_img), "slots_checked": len(us.order)}


def make_patch(sources: list[Path], dst: Path, patch: Path, log=print) -> str | None:
    """xdelta3 patch from the files in `sources`, joined in that order (US then JP disc image),
    to `dst`. The JP voice data the undub copies is then a copy from the source, not data in
    the patch; what the patch still holds is listed in TECHNICAL.md ("Patch"). To apply:
    join the same images in the same order and run `xdelta3 -d -s <joined> <patch> <out>`.
    The patch is decoded once here and checked against `dst`."""
    exe = shutil.which("xdelta3")
    if exe is None:
        log("xdelta3 not found: skipping patch")
        return None
    joined, check = patch.with_suffix(".source.tmp"), patch.with_suffix(".check.tmp")
    try:
        with open(joined, "wb") as out:
            for src in sources:
                with open(src, "rb") as f:
                    shutil.copyfileobj(f, out, 1 << 24)
        patch.unlink(missing_ok=True)
        # -B: source window over the whole joined source (default 64 MiB would miss the JP part);
        # -A: no application header (it holds the file names, which would make the patch depend on them)
        window = str(max(1 << 26, joined.stat().st_size))
        subprocess.run([exe, "-e", "-9", "-f", "-A", "-B", window, "-s", str(joined), str(dst), str(patch)], check=True)
        subprocess.run([exe, "-d", "-f", "-s", str(joined), str(patch), str(check)], check=True)
        if sha1_file(check) != sha1_file(dst):
            raise BuildError(f"{patch}: decoding the patch does not give {dst}")
    finally:
        joined.unlink(missing_ok=True)
        check.unlink(missing_ok=True)
    return sha1_file(patch)


def _text_check(slot: int, before: bytes, want: bytes):
    """verify_output check of a text-fixed slot: the output is exactly the fix of the slot's earlier state, no
    old spelling is left; returns the earlier state for the checks that follow."""
    from . import textfix as TF

    def check(a: bytes) -> bytes:
        if a.rstrip(b"\0") != want.rstrip(b"\0") or TF.fixed(slot, before) != want:
            raise BuildError(f"slot {slot}: text fix mismatch")
        for f in TF.FIXES:
            if f.slot == slot and TF.text_blocks(a, f).count(f.word):
                raise BuildError(f"slot {slot}: old spelling left")
        return before
    return check


def _check_code_sectors(us: Archive, new: dict, slots) -> None:
    """Patched code slots must keep their sector count: the game reads a code slot into a buffer
    sized for the original file (a battle engine one sector longer broke battles in the play tests:
    no PWS prompt). The title overlay (slot 1, options menu) is exempt: it grows by one sector in
    vpsub's tested build too, and the RAM after its buffer is unused (TECHNICAL "In-game Subtitles option")."""
    for slot in sorted(slots):
        if slot in new and -(-len(new[slot]) // 2048) > -(-len(us[slot]) // 2048):
            raise BuildError(f"slot {slot}: patched code {len(new[slot])} B needs more sectors than the "
                             f"original {len(us[slot])} B")


def _battle(us: Archive, base: int, blob: bytes, new: dict, plan, sub_slots: dict, slot_code, log,
            box_filter: bool = True, quips: bool = True, voice_collection: bool = True):
    """Battle subtitles on the finished archive ``blob``: (new, blob, sub_slots, extra checks, runtime region
    images, info). Every changed slot gets a check of the change on top of the slot's earlier state.
    voice_collection: the same lines in the title menu's Voice Collection (slot 1, which must hold the Subtitles
    option: ``subtitles.vcsub``)."""
    from .subtitles import battle as bt
    from .subtitles import options as O
    from .subtitles import vcsub
    log("battle subtitles")
    cur = Archive.from_bytes(blob, base_lba=base)
    try:
        bnew, blobs, info = bt.battle_slots(cur, plan.to_json(), box_filter=box_filter, quips=quips)
    except bt.BattleError as e:
        raise BuildError(str(e)) from e
    per, font, vinfo = info["vc_per"], info["font"], None   # battle entries + the Voice Collection only lines
    if voice_collection:
        try:
            bnew[O.OVL_SLOT], vinfo = vcsub.vc_slot(cur[O.OVL_SLOT], per, font)
        except (vcsub.VcError, O.OptionError, ValueError) as e:
            raise BuildError(str(e)) from e
    code = slot_patches(slot_code)
    sub_slots, extra = dict(sub_slots), {}
    for slot, data in bnew.items():
        before = cur[slot]
        prev = sub_slots.get(slot)
        if slot == O.OVL_SLOT:
            def check_vc(u, a, before=before, prev=prev):
                if prev:
                    prev(u, before)
                try:
                    vcsub.verify_slot(before, a, per, font)
                except ValueError as e:
                    raise BuildError(str(e)) from e
            sub_slots[slot] = check_vc
            continue

        def earlier(u, slot=slot, before=before, prev=prev):
            if prev:
                prev(u, before)
            elif slot in code and slz.decompress(before) != patched_slot_data(u, code[slot]):
                raise BuildError(f"slot {slot}: code patch mismatch")
        if slot == bt.ENGINE_SLOT:
            def check(u, a, before=before, earlier=earlier, syms=info["syms"]):
                earlier(u)
                try:
                    bt.verify_engine(before, a, blobs, syms)
                except bt.BattleError as e:
                    raise BuildError(str(e)) from e
            sub_slots[slot] = check
        else:
            rec = bt.verify_record_slot(info, slot)

            def check_rec(a, rec=rec, before=before):
                try:
                    out = rec(b"", a, before)
                except bt.BattleError as e:
                    raise BuildError(str(e)) from e
                if len(out) > len(before) and not any(out[len(before):]):
                    out = out[:len(before)]         # a grown slot: the added sectors held only the record
                return out
            extra[slot] = check_rec
            if prev:
                sub_slots[slot] = lambda u, a, earlier=earlier: earlier(u)
    new = {**new, **bnew}
    _check_code_sectors(us, new, set(code) | {bt.ENGINE_SLOT})
    blob = us.build(new, keep_size=True)
    rb = info["region_bytes"]
    log(f"battle subtitles: {info['lines']} lines, records in {info['slots']} slots ({len(info['grown'])} grown: "
        f"{info['grown']}), {info['glyphs']} glyphs, runtime {rb['exe']} B in EXE + {rb['engine']} B in engine "
        f"regions, engine stream {info['engine_stream']} of {info['engine_slot']} B, vsync_hook "
        f"{info['vsync_hook']:#x}, state {info['state']:#x}, box filter {'on' if info['box_filter'] else 'off'}, quips {'on' if info['quips'] else 'off'}, "
        f"{len(bnew)} slots changed")
    for line in info["report"]:
        log(f"  {line}")
    if vinfo:
        log(f"Voice Collection subtitles: {vinfo['note']}; slot {O.OVL_SLOT} {len(cur[O.OVL_SLOT])} -> "
            f"{len(bnew[O.OVL_SLOT])} B" + (f"; {vinfo['slots_without_text']} of its slots without a line"
                                            if vinfo["slots_without_text"] else ""))
        info["voice_collection"] = {k: v for k, v in vinfo.items() if k != "note"}
    syms = info["syms"]
    info = {k: v for k, v in info.items() if k not in ("records", "syms", "report", "per", "vc_per", "font", "trims")}
    info["copies"] = {str(s): [f"{x:04x}" for x in v] for s, v in info["copies"].items()}
    return new, blob, sub_slots, extra, (blobs, syms), info


def _verify_exe(out: bytes, us_exe: bytes, driver: str, code_patches: bool, battle, options: bool = False) -> None:
    from .subtitles import battle as bt
    from .subtitles import options as O
    want = patch_exe(us_exe, DRIVERS[driver]) if code_patches else us_exe
    want = O.bake_exe(want) if options else want
    try:
        bt.verify_exe(out, want, *battle)
    except bt.BattleError as e:
        raise BuildError(str(e)) from e


def build_disc(disc: int, us_path: Path | None = None, jp_path: Path | None = None,
               out_dir: Path = Path("build/out"), verify_input: bool = True,
               patch: bool = True, log=print, code_patches: bool = True,
               subtitles: bool = True, driver: str = "wait", fit_clips: bool = True,
               whole_sectors: int = 15, jp_restore=True, battle_subtitles: bool = True,
               camp_option: bool = True, box_filter: bool = True, turbo: bool = False,
               battle_quips: bool = True, voice_collection: bool = True, jp_credits: bool = True,
               text_fixes: bool = True) -> BuildResult:
    """Build one undubbed disc. code_patches=False leaves the boot exe
    and the engine slots 1490/2292 as US (experiment builds only; the release build always applies them).
    subtitles=False leaves out the Spiritual Concentration subtitles (world-map module as US).
    driver: the boot-exe sound driver patch, "wait" (release) or "overlap" (codepatch.DRIVER_OVERLAP,
    trial); fit_clips=False keeps every JP clip as is (no FIT_CLIPS resampling, e.g. slot 1630).
    whole_sectors > 15 (trial): battle voice clips of up to that many sectors are uploaded whole
    instead of streamed (codepatch.whole_limit_patches).
    jp_restore: the JP restorations (restore.RESTORATIONS): True = all (release default), False = none,
    or a collection of names. battle_subtitles=False leaves out the battle subtitles (subtitles.battle).
    turbo=True adds the held-button turbo (vpundub.turbo: L2 + R2); off by default since 2026-12-01 (user).
    camp_option=False leaves the Subtitles row off the camp menu's Configure page (slot 2184 then stays as the
    undub's; on by default, as in vpsub c150b5d). box_filter=False drops the battle subtitles' message-window
    filter (bsub.c BOX_FILTER; needs LLVM, the committed runtime has the filter). battle_quips=False leaves the
    battle quips (slots 9-1020, subtitles.battle.QUIPS; on by default as in vpsub 4161fae) without subtitles. voice_collection=False leaves the
    title menu's Voice Collection without the battle lines (subtitles.vcsub; they need the battle subtitles and
    the Subtitles option). jp_credits=False keeps the US staff roll (disc 2 slot 4795); by default its cast
    lists the JP voice actors next to the EN ones and the JP voice recording crew is added (credits.layout).
    text_fixes=False keeps the US spelling "Nifleheim" (textfix.FIXES; on by default, user 2026-12-03)."""
    fit = FIT_CLIPS if fit_clips else frozenset()
    slot_code = SLOT_PATCHES + whole_limit_patches(whole_sectors)
    us_path = Path(us_path or DEFAULT_CUE[("us", disc)])
    jp_path = Path(jp_path or DEFAULT_CUE[("jp", disc)])
    us_img, jp_img = _open(us_path), _open(jp_path)
    inputs = {"us": {"path": str(us_img.path), "sha1": None}, "jp": {"path": str(jp_img.path), "sha1": None}}
    if verify_input:
        for key, img in (("us", us_img), ("jp", jp_img)):
            log(f"hash {key} input")
            h = sha1_file(img.path)
            inputs[key]["sha1"] = h
            if h != REDUMP_SHA1[(key, disc)]:
                raise BuildError(f"{img.path}: SHA-1 {h} is not the Redump dump "
                                 f"{REDUMP_SHA1[(key, disc)]} (use --no-verify-input to override)")

    log("read archives")
    us, base = _archive(us_img)
    jp, _ = _archive(jp_img)
    log("build voice plan")
    plan = build_plan(us, jp)
    new = apply_scene_waits(us, apply_plan(us, jp, plan, fit))
    credits_info, credits_check = None, {}
    if jp_credits and disc == 2:
        from .credits import layout as CL
        try:
            new[CL.SLOT], credits_info = CL.patch_pack(new.get(CL.SLOT, us[CL.SLOT]))
        except CL.CreditsError as e:
            raise BuildError(str(e)) from e
        log(f"ending credits with the JP cast: slot {CL.SLOT} {credits_info['bytes'][0]} -> "
            f"{credits_info['bytes'][1]} B, {credits_info['entries']} entries")
        voice_items = frozenset(r.item for r in plan.replacements if r.slot == CL.SLOT)

        def check_credits(u, a, voice_items=voice_items):
            try:
                CL.verify_slot(u, a, voice_items)
            except CL.CreditsError as e:
                raise BuildError(str(e)) from e
        credits_check = {CL.SLOT: check_credits}
    if code_patches:
        new = apply_slot_patches(lambda s: us[s], new, slot_code)
        _check_code_sectors(us, new, slot_patches(slot_code))
    else:
        log("code patches disabled (experiment build)")
    blob = us.build(new, keep_size=True)
    sub_info, sub_slots = None, dict(credits_check)
    if subtitles:
        from .subtitles import patch as sp
        log("Spiritual Concentration subtitles")
        try:
            others = [_other_disc(disc, verify_input, log)]
            comp, sub_info = sp.module_slot(disc, us, Archive.from_bytes(blob, base_lba=base), others)
        except sp.SubtitleError as e:
            raise BuildError(str(e)) from e
        from .subtitles import fmvsub
        log(f"subtitles: {sub_info['pages']} pages, overlay {sub_info['code_bytes']} B + data "
            f"{sub_info['data_bytes']} B, slot {sp.MODULE_SLOT} {sub_info['slot_bytes'][0]} -> "
            f"{sub_info['slot_bytes'][1]} B")
        log("ending FMV subtitles")
        try:
            fslot, sub_info["fmv"] = fmvsub.fmv_slot(us)
        except fmvsub.FmvError as e:
            raise BuildError(str(e)) from e
        log(f"FMV subtitles: {sub_info['fmv']['cues']} lines, {sub_info['fmv']['code_bytes']} B code + "
            f"{sub_info['fmv']['data_bytes']} B data in slot {fmvsub.SLOT} ({sub_info['fmv']['sectors'][0]} -> "
            f"{sub_info['fmv']['sectors'][1]} sectors), {sub_info['fmv']['ram_bytes_left']} B of RAM left")
        sub_slots = {**sub_slots, sp.MODULE_SLOT: verify_subtitle_slot, fmvsub.SLOT: verify_fmv_slot}
        new = {**new, sp.MODULE_SLOT: comp, fmvsub.SLOT: fslot}
        blob = us.build(new, keep_size=True)
    from . import restore
    try:
        names = sorted(restore.selection(None if jp_restore is True else jp_restore or ()))
    except restore.RestoreError as e:
        raise BuildError(str(e)) from e
    if names:
        before = new
        try:
            new = {**new, **restore.restored_slots(us, jp, new, names=names)}
        except restore.RestoreError as e:
            raise BuildError(str(e)) from e
        checks_r = restore.verifier(jp, current=before, names=names)
        log(f"JP restorations {', '.join(names)}: slots {sorted(set(new) - set(before) | set(checks_r))}")
        sub_slots = {**sub_slots, **checks_r}
        blob = us.build(new, keep_size=True)
    text_extra = {}
    if text_fixes:                      # "Nifleheim" -> "Niflheim" (textfix.FIXES)
        from . import textfix as TF
        before_t = {s: new.get(s, us[s]) for s in sorted(TF.slots())}
        try:
            fixed = TF.fixed_slots(lambda s: before_t[s])
        except TF.TextFixError as e:
            raise BuildError(str(e)) from e
        new = {**new, **fixed}
        text_extra = {s: _text_check(s, before_t[s], fixed[s]) for s in fixed}
        log(f"text fixes: {sum(f.count for f in TF.FIXES)} x Nifleheim -> Niflheim in slots {sorted(fixed)}")
        blob = us.build(new, keep_size=True)
    if subtitles:                       # in-game Subtitles option: title Configuration row + EXE options block
        from .subtitles import options as O
        before1 = new.get(O.OVL_SLOT, us[O.OVL_SLOT])
        try:
            new = {**new, O.OVL_SLOT: O.menu_slot(before1)}
        except O.OptionError as e:
            raise BuildError(str(e)) from e
        log(f"Subtitles option: slot {O.OVL_SLOT} {len(before1)} -> {len(new[O.OVL_SLOT])} B, "
            f"EXE flag at {O.SUBS_ADDR:#x} = 1")

        def check_opt(u, a, before=before1, prev=sub_slots.get(O.OVL_SLOT)):
            if prev:
                prev(u, before)
            try:
                O.verify_menu_slot(before, a)
            except O.OptionError as e:
                raise BuildError(str(e)) from e
        sub_slots = {**sub_slots, O.OVL_SLOT: check_opt}
        if camp_option:                 # camp Configure row (default; --no-camp-option leaves it out)
            before2 = new.get(O.CAMP_SLOT, us[O.CAMP_SLOT])
            try:
                new = {**new, O.CAMP_SLOT: O.camp_slot(before2, new.get(O.CAMP_ENGINE_SLOT, us[O.CAMP_ENGINE_SLOT]))}
            except O.OptionError as e:
                raise BuildError(str(e)) from e
            log(f"Subtitles option, camp Configure page: slot {O.CAMP_SLOT} {len(before2)} -> "
                f"{len(new[O.CAMP_SLOT])} B")

            def check_camp(u, a, before=before2, prev=sub_slots.get(O.CAMP_SLOT)):
                if prev:
                    prev(u, before)
                try:
                    O.verify_camp_slot(before, a)
                except O.OptionError as e:
                    raise BuildError(str(e)) from e
            sub_slots = {**sub_slots, O.CAMP_SLOT: check_camp}
        else:
            log("Subtitles option, camp Configure page: not added (--no-camp-option)")
        blob = us.build(new, keep_size=True)
    battle_rt, extra = None, {}
    if battle_subtitles:
        new, blob, sub_slots, extra, battle_rt, binfo = _battle(
            us, base, blob, new, plan, sub_slots, slot_code if code_patches else (), log, box_filter, battle_quips,
            voice_collection and subtitles)
        sub_info = {**(sub_info or {}), "battle": binfo}
    for slot, check in text_extra.items():  # a later step that changed a fixed slot must undo its change first
        if new[slot] != fixed[slot]:
            if slot not in extra:
                raise BuildError(f"slot {slot}: changed after the text fix without a check")
            extra[slot] = lambda a, first=extra[slot], then=check: then(first(a))
        else:
            extra[slot] = check
    if len(blob) != us.size_sectors * 2048:
        raise BuildError("archive grew beyond the original size (filler tail exhausted)")
    tail_left = len(Archive.from_bytes(blob, base_lba=base).tail) // 2048

    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"Valkyrie Profile (USA) (Disc {disc}) [Undub]"
    bin_path, cue_path = out_dir / f"{name}.bin", out_dir / f"{name}.cue"
    log(f"write {bin_path}")
    us_vol = parse(us_img)
    exe = us_vol.read(EXE_NAME[disc])
    exe = patch_exe(exe, DRIVERS[driver]) if code_patches else exe
    if subtitles:
        exe = O.bake_exe(exe)
    if battle_rt:
        from .subtitles import battle as bt
        try:
            exe = bt.install_exe(exe, *battle_rt)
        except bt.BattleError as e:
            raise BuildError(str(e)) from e
    exe_plain = exe
    if turbo:
        from . import turbo as T
        try:
            exe = T.install(exe, [(a, len(d)) for a, d in battle_rt[0]] if battle_rt else [])
        except T.TurboError as e:
            raise BuildError(str(e)) from e
        log(f"turbo: {len(T.stub())} B at {T.BASE:#x}, VSync wait path {T.HOOK:#x} hooked (hold L2 + R2)")
    rebuild(us_vol, str(bin_path), {"VALKYRIE.BIN": blob, EXE_NAME[disc]: exe})
    write_cue(bin_path, cue_path)

    out_img = DiscImage(bin_path)
    checks = verify_output(out_img, us, jp, plan, new, log, sub_slots, fit, slot_code, extra)
    out_exe = parse(out_img).read(EXE_NAME[disc])
    if turbo:
        try:
            out_exe = T.strip(out_exe, exe_plain)
        except T.TurboError as e:
            raise BuildError(str(e)) from e
    if battle_rt:
        _verify_exe(out_exe, us_vol.read(EXE_NAME[disc]), driver, code_patches, battle_rt, subtitles)
    elif subtitles:
        want = O.bake_exe(patch_exe(us_vol.read(EXE_NAME[disc]), DRIVERS[driver]) if code_patches
                          else us_vol.read(EXE_NAME[disc]))
        if out_exe != want:
            raise BuildError("EXE: options block missing or other bytes changed")
    if len(out_img) != len(us_img):
        raise BuildError("output image size differs from the US image")

    fitted, streamed = {}, []
    for r in plan.replacements:
        obj, k = jp_whole_clip(jp, r, fit)
        if k:
            fitted[r.slot] = k
        elif would_stream(r, obj):
            streamed.append(r.slot)
    log(f"clips resampled to stay whole: {fitted}; streamed where US is whole: {len(streamed)}")

    out_sha1 = sha1_file(bin_path)
    plan_json = plan.to_json()
    (out_dir / f"plan_disc{disc}.json").write_text(json.dumps(plan_json, indent=1))
    patch_sha1 = None
    patch_path = out_dir / f"vpundub_disc{disc}.xdelta"
    if patch:
        log("create xdelta3 patch (source: US image + JP image, joined)")
        patch_sha1 = make_patch([us_img.path, jp_img.path], bin_path, patch_path, log)
    manifest = {
        "tool": "vpundub", "version": VERSION, "disc": disc,
        "inputs": inputs,
        "output": {"bin": bin_path.name, "sha1": out_sha1, "sectors": len(out_img)},
        "patch": {"file": patch_path.name, "sha1": patch_sha1,
                  "source": [Path(us_img.path).name, Path(jp_img.path).name]} if patch_sha1 else None,
        "plan_summary": plan_json["summary"],
        "fitted_clips": fitted,
        "streamed_clips": streamed,
        "code_patches": code_patches,
        "driver": driver if code_patches else None,
        "whole_sectors": whole_sectors if code_patches else None,
        "subtitles": sub_info,
        "jp_restore": names,
        "battle_subtitles": battle_subtitles,
        "subtitle_option": subtitles,
        "camp_option": bool(subtitles and camp_option),
        "box_filter": bool(battle_subtitles and box_filter),
        "battle_quips": bool(battle_subtitles and battle_quips),
        "voice_collection": bool(battle_subtitles and subtitles and voice_collection),
        "turbo": turbo,
        "jp_credits": credits_info,
        "text_fixes": text_fixes,
        "filler_tail_sectors_left": tail_left,
        "checks": checks,
    }
    (out_dir / f"manifest_disc{disc}.json").write_text(json.dumps(manifest, indent=1))
    log(f"done: {bin_path.name} sha1 {out_sha1}")
    return BuildResult(bin_path, cue_path, manifest)
