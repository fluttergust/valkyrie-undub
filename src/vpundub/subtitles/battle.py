"""Battle subtitles (ported from vpsub's tools/mkbsub.py; TECHNICAL "Battle subtitles", "Static layout").

English "Name: line" subtitles for voiced battle lines that have no text box: Purify Weird Soul and Great Magic
lines, boss lines and the results-screen lines. The steps, all checked, applied last to the finished archive:

1. text: per sequence pack (plan ``sequence_packs``) or standalone battle clip slot (``clip_slots``) and sample
   id, the line from ``data/battle.json`` (tools/import_bsub.py) wrapped into pages after the speaker's name, timed
   to the JP clip in the slot (its ADPCM length and pitch);
2. records: one per slot, written into the slot's sector padding after its last item / the clip; a slot without
   room for its record grows by whole sectors (the slots after it move; the archive keeps its size);
3. runtime: ``bsub.c`` built into code that never runs (``layout``: 14 dead functions of the EXE, 14 of the battle
   engine) with the font subset, the names and the map of subtitled sample ids. Nothing lies in the BIOS kernel
   area (the PSP's PS1 emulator uses it) and nothing is installed at boot; the runtime's variables live in unused
   stack room (``layout.STATE``). The compiled region images are committed (``bsub_rt.bin``, ``bsub_rt.json``)
   with the font tables (``gwidth``, ``grows<k>``) left zero; the build fills them from the disc's font, so it
   needs no compiler and the repository holds nothing from the game. ``tools/subtitle_overlay.py`` recompiles
   them (LLVM) when bsub.c, the text or the layout change; the build refuses stale images (``rt.json`` "header");
4. engine (slot 1490): the two clip-start calls and the actor clip table call redirected into the runtime, the
   engine regions written (each starting with its sentinel word), the stream re-encoded with ``slzopt`` (the
   slot keeps its sectors);
5. executable: the EXE regions written and VSync's head replaced by ``j vsync_hook`` (every frame flip of the game
   passes there; ``vsync_hook`` only calls ``frame()`` from the seven known flips and with every engine sentinel
   present). No overlay is patched.

Emulator tests that start from a savestate need no injection of their own: the harness pokes the EXE differences
and the guarded engine differences into the state (tools/emu/retime.py).
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
import subprocess
from pathlib import Path

from . import bsub as B
from . import layout, slzopt
from .cues import to_font
from .font import Font, find_font
from .patch import CFLAGS, SubtitleError, check_hazards, jal

HERE = Path(__file__).resolve().parent
TEXT = HERE / "data" / "battle.json"
RT_JSON = HERE / "bsub_rt.json"
RT_BIN = HERE / "bsub_rt.bin"

ENGINE_SLOT = 1490
ENGINE_BASE = layout.ENGINE_BASE
EXE_BASE = 0x80010000
PLAY = 0x8004C870
VSYNC = layout.VSYNC
PLAY_DRV = 0x8004C5E0       # driver start of one clip; called by PLAY and by the actor clip table (0x8004C720)
SITES = {0x80052CF4: ("play", PLAY), 0x800530A4: ("play", PLAY), 0x8004C838: ("play_actor", PLAY_DRV)}
# standalone battle clip slots (boss appears / is beaten, results screen), the same numbers on both discs
BANDS = ((1520, 1640), (1679, 1687), (2015, 2172))
# battle quips (vpsub 4161fae, on by default): party members' and enemies' short lines, one clip per slot, loaded
# per attack (spell names, taunts, boss call-outs); TECHNICAL "Battle quips"
QUIPS = (9, 1020)
BOX_FILTER = True           # bsub.c BOX_FILTER: no subtitle while the game's battle message window is up


class BattleError(SubtitleError):
    pass


# clip slot -> (slot holding a copy of it inside a pack item, offset of the copy): US slot 1021 is a one-item pack
# (tag 0x3e7) wrapping slot 2100's whole sector run (clip 0x111a), so 2100's record falls inside 1021's item
# and is copied there too (tests/test_twins.py; TECHNICAL "Twin battle packs").
WRAPPERS = {2100: (1021, 16)}


def in_bands(slot: int) -> bool:
    return any(lo <= slot <= hi for lo, hi in BANDS)


def clip_slots(plan: dict, quips: bool = False) -> list[tuple[int, int]]:
    """(slot, sample id) of every replaced single clip in the bands, or with ``quips`` in QUIPS (plan JSON)."""
    if quips:
        want = lambda r: QUIPS[0] <= r["slot"] <= QUIPS[1] and r.get("category", "voice") == "voice"
    else:
        want = lambda r: in_bands(r["slot"])
    return sorted((r["slot"], r["key"][0]) for r in plan["replacements"]
                  if r["item"] is None and r["kind"] == "clip" and want(r))


def load_texts(path: Path = TEXT) -> dict[tuple[int, int], str]:
    return {(int(k.split("/")[0]), int(k.split("/")[1], 16)): v
            for k, v in json.loads(path.read_text()).items() if not k.startswith("_")}


def load_vc_only(path: Path = TEXT) -> set[tuple[int, int]]:
    """(slot, sample id) of the lines shown only in the Voice Collection ("_vc_only", vpsub df48dcf: the normal
    magic spell names); battles show no subtitle for them."""
    return {(int(k.split("/")[0]), int(k.split("/")[1], 16))
            for k in json.loads(path.read_text()).get("_vc_only", [])}


# Measured play time / nominal ADPCM time of a clip: the game starts a sequence's next piece TAG vsyncs after
# 1.084 x the previous piece's nominal length (vpsub: 5 Great Magic segments, 8 piece pairs, pitches
# e87f/ee7f/f47f, residuals within 5 vsyncs; TECHNICAL "Battle subtitles").
PLAY_STRETCH = 1.084
CHAIN_TAG = 0x100          # pack item tags below this: "start TAG vsyncs after the previous piece ends"


def jp_lengths(slot: int, buf: bytes) -> dict[int, int]:
    """sample id -> clip play time in vsyncs (longest region)."""
    from ..assets.voice import find_sounds
    out = {}
    for ref in find_sounds(slot, buf):
        for sm in ref.obj.samples:
            for r in sm.regions:
                semis = (r.pitch >> 8) - 256 if r.pitch >> 8 >= 128 else r.pitch >> 8
                rate = 44100 * 2 ** (semis / 12)
                v = round(r.adpcm_length / 16 * 28 / rate * B.FPS * PLAY_STRETCH)
                out[sm.sample_id] = max(out.get(sm.sample_id, 0), v)
    return out


def chained_lengths(slot: int, buf: bytes, has_text) -> dict[int, int]:
    """jp_lengths, with a line that the Japanese voice splits into several pieces timed as a whole: in a sequence
    pack, the items after a sample with text whose tag is a delay (< CHAIN_TAG) and whose samples have no text of
    their own play on as part of it (US 1811 is one 6.2 s clip 142d; JP 1811 is 142d, 142e after 0x14 vsyncs,
    142f after 0x0a). ``has_text(sid)`` tells which samples have an entry. (vpsub 1f3faa3.)"""
    from ..assets.voice import find_sounds, parse_pack
    out = jp_lengths(slot, buf)
    items = parse_pack(buf)
    refs = [r for r in find_sounds(slot, buf) if r.item is not None]
    if not items or not refs:
        return out
    sids = {r.item: [sm.sample_id for sm in r.obj.samples] for r in refs}
    for i in sorted(sids):
        if len(sids[i]) != 1 or not has_text(sids[i][0]):
            continue
        total, j = out[sids[i][0]], i + 1
        while (j in sids and len(sids[j]) == 1 and items[j].tag < CHAIN_TAG
               and not has_text(sids[j][0])):
            total += items[j].tag + out[sids[j][0]]
            j += 1
        out[sids[i][0]] = total
    return out


def entries_for(font, slot: int, buf: bytes, texts: dict, report: list[str]) -> list[B.Entry]:
    out = []
    for sid, dur in sorted(chained_lengths(slot, buf, lambda x: (slot, x) in texts).items()):
        text = texts.get((slot, sid))
        if not text:
            continue
        text, bad = to_font(text, font)
        if bad:
            report.append(f"{slot}/{sid:04x}: no glyph for {''.join(sorted(bad))}, skipped")
            continue
        name = B.speaker(sid)
        out.append(B.Entry(sid, name, B.make_pages(font, name, text, dur)))
    return out




# --- runtime images -------------------------------------------------------------------------------------------

FONT_LINE = re.compile(r"static const u(8|16|32) (gwidth|grows\d+)\b")


def full_header(sub: B.Subset, scan: int, sidmap: bytes) -> str:
    """bsubdata.h: ``bsub.header``, the layout's defines and the sample-id map as two arrays (heads, then bits)."""
    nhead = 4 * (B.SID_HI[1] - B.SID_HI[0])
    return B.header(sub, scan) + layout.header() + "".join(
        f"static const u8 {name}[] = {{" + ",".join(map(str, part)) + "};\n"
        for name, part in (("sidhead", sidmap[:nhead]), ("sidbits", sidmap[nhead:])))


def split_header(hdr: str, pattern: bool = False) -> tuple[str, str]:
    """``full_header`` -> (bsubdata.h for bsub.c, bsubdata.c). The font tables (from the disc) are only declared
    in the header and defined in the second file, compiled apart: the compiler cannot build anything it knows
    about their values into the code (it does when it sees them, e.g. "no byte is zero"), so the code holds for
    any font of this shape. pattern: the second file holds a fixed pattern instead of the values (the committed
    images: the build fills the tables in)."""
    k = iter(range(1, 1 << 20))

    def mask(m):
        return re.sub(r"0x[0-9a-f]+|\d+", lambda _: str(next(k) % 251 + 1), m.group(0))
    code, data = [], ["typedef unsigned char u8;", "typedef unsigned short u16;", "typedef unsigned int u32;"]
    for line in hdr.split("\n"):
        if FONT_LINE.match(line):
            head, body = line.split("=", 1)
            code.append(head.replace("static const", "extern const", 1).rstrip() + ";")
            data.append(head.replace("static const", "const", 1) + "=" + (re.sub(r"\{[^{}]*\}", mask, body) if pattern
                                                                         else body))
        else:
            code.append(line)
            if re.match(r"#define \w+ ", line):             # (NGLYPH, ROWS: the tables' dimensions)
                data.append(line)
    return "\n".join(code), "\n".join(data) + "\n"


def code_header(sub: B.Subset, scan: int, sidmap: bytes) -> str:
    """The header bsub.c is compiled with (``split_header``): what the committed images depend on."""
    return split_header(full_header(sub, scan, sidmap))[0]


def font_bytes(sub: B.Subset) -> dict[str, bytes]:
    """The font tables as bsub.c holds them: gwidth u8[NGLYPH]; grows u16 (GBITS 1) or u32 [NGLYPH][ROWS], all
    chunks (``bsub.GCHUNK`` glyphs each) back to back."""
    rows = sub.rows()
    one = all((r >> (2 * k) & 3) in (0, 3) for g in rows for r in g for k in range(16))
    if one:
        grows = b"".join(struct.pack("<H", sum(1 << k for k in range(16) if r >> (2 * k) & 3)) for g in rows for r in g)
    else:
        grows = b"".join(struct.pack("<I", r) for g in rows for r in g)
    return {"gwidth": sub.widths(), "grows": grows}


def _sym_sizes(elf: Path) -> dict[str, tuple[int, int]]:
    out = {}
    for line in subprocess.run(["llvm-nm", "-S", str(elf)], check=True, capture_output=True, text=True).stdout.split("\n"):
        f = line.split()
        if len(f) == 4:
            out[f[3]] = (int(f[0], 16), int(f[1], 16))
    return out


def compile_runtime(work: Path, header: str, defines=(), refresh: int = B.REFRESH, pattern: bool = False
                    ) -> tuple[list[tuple[int, bytes]], dict[str, int], dict[str, tuple[int, int]]]:
    """bsub.c built from ``header`` (a ``full_header``, split into bsubdata.h and the font tables' own file
    bsubdata.c: ``split_header``) into the dead code (``layout.compile``): [(address, bytes)] per region, symbols,
    {font table: (address, size)}. pattern: the font tables hold a fixed pattern. Load delays, R3000 instructions
    and $gp use checked (needs clang, ld.lld, llvm-objcopy, llvm-nm, llvm-size)."""
    import shutil
    for t in ("clang", "ld.lld", "llvm-objcopy", "llvm-nm", "llvm-size"):
        if shutil.which(t) is None:
            raise BattleError(f"{t} not found (needed to compile bsub.c)")
    work.mkdir(parents=True, exist_ok=True)
    code_hdr, data_src = split_header(header, pattern)
    (work / "bsubdata.h").write_text(code_hdr)
    (work / "bsubdata.c").write_text(data_src)
    try:
        blobs, syms, funcs = layout.compile(work, [*CFLAGS, f"-DREFRESH={refresh}", *(f"-D{d}" for d in defines)],
                                            HERE / "bsub.c", work / "bsubdata.c")
    except layout.LayoutError as e:
        raise BattleError(str(e)) from e
    for lo, n in funcs:
        a, img = next((a, b) for a, b in blobs if a <= lo < a + len(b))
        code = img[lo - a:lo - a + n]
        check_hazards(code, lo, lo + n)
        for i, w in layout.not_mips1(code):
            raise BattleError(f"bsub: {lo + i:#x} holds {w:#010x}: not an R3000 instruction")
        for i in range(0, n, 4):                       # no $gp-relative access (base 28)
            w = struct.unpack_from("<I", code, i)[0]
            if w >> 26 in (0x20, 0x21, 0x23, 0x24, 0x25, 0x28, 0x29, 0x2B, 0x09) and w >> 21 & 31 == 28:
                raise BattleError(f"bsub: $gp access at {lo + i:#x}")
    sizes = _sym_sizes(work / "bsub.elf")
    tables = {k: v for k, v in sizes.items() if re.fullmatch(r"gwidth|grows\d+", k)}
    return blobs, syms, tables


def _defines(box_filter: bool) -> list[str]:
    return ["BOX_FILTER"] if box_filter else []


def header_hash(header: str, defines=()) -> str:
    return hashlib.sha1((header + "\n" + " ".join(defines)).encode()).hexdigest()


def _table_order(tables: dict) -> list[str]:
    """gwidth, then grows0, grows1, ...: the order of font_bytes' bytes"""
    return ["gwidth"] + sorted((k for k in tables if k != "gwidth"), key=lambda k: int(k[5:]))


def write_committed(sub: B.Subset, scan: int, sidmap: bytes, work: Path) -> dict:
    """Compile the runtime (box filter on; the font tables a pattern, in their own file) and store it (font tables
    zero) next to this module: bsub_rt.bin = the region images back to back, bsub_rt.json = where they go and
    what they hold."""
    hdr, defs = code_header(sub, scan, sidmap), _defines(BOX_FILTER)
    blobs, syms, tables = compile_runtime(work, full_header(sub, scan, sidmap), defs, pattern=True)
    imgs = [bytearray(b) for _, b in blobs]
    for t in tables.values():
        at, n = t
        i = next((i for i, (a, b) in enumerate(blobs) if a <= at and at + n <= a + len(b)), None)
        if i is None:
            raise BattleError(f"font table at {at:#x} outside the region images")
        imgs[i][at - blobs[i][0]:at - blobs[i][0] + n] = bytes(n)
    RT_BIN.write_bytes(b"".join(imgs))
    keep = ("play", "play_actor", "frame", "vsync_hook")
    meta = {"header": header_hash(hdr, defs), "defines": defs,
            "regions": [[a, len(b)] for a, b in blobs],
            "tables": [[k, *tables[k]] for k in _table_order(tables)],
            "syms": {k: syms[k] for k in keep}}
    RT_JSON.write_text(json.dumps(meta, indent=1) + "\n")
    return meta


def fill_tables(blobs: list[tuple[int, bytes]], tables: list, sub: B.Subset) -> list[tuple[int, bytes]]:
    """``blobs`` with the font tables [(name, address, size)] (zero) filled from ``sub``"""
    fb = font_bytes(sub)
    grows = fb["grows"]
    if sum(n for k, _, n in tables if k != "gwidth") != len(grows) or \
            next(n for k, _, n in tables if k == "gwidth") != len(fb["gwidth"]):
        raise BattleError("font tables: sizes do not match the glyph subset")
    imgs = [bytearray(b) for _, b in blobs]
    o = 0
    for k, at, n in tables:
        part = fb["gwidth"] if k == "gwidth" else grows[o:o + n]
        if k != "gwidth":
            o += n
        i = next(i for i, (a, b) in enumerate(blobs) if a <= at and at + n <= a + len(b))
        x = at - blobs[i][0]
        if any(imgs[i][x:x + n]):
            raise BattleError(f"{k}: not zero in the committed image")
        imgs[i][x:x + n] = part
    return [(a, bytes(b)) for (a, _), b in zip(blobs, imgs)]


def runtime(sub: B.Subset, scan: int, sidmap: bytes) -> tuple[list[tuple[int, bytes]], dict[str, int]]:
    """The committed region images with the font tables filled in from ``sub``; refuses images compiled from
    another header (text, layout or bsub.py changed: rerun tools/subtitle_overlay.py)."""
    meta = json.loads(RT_JSON.read_text())
    if header_hash(code_header(sub, scan, sidmap), meta["defines"]) != meta["header"]:
        raise BattleError("battle subtitle runtime out of date (text, glyph subset or layout changed): "
                          "run tools/subtitle_overlay.py (needs LLVM)")
    data, blobs, o = RT_BIN.read_bytes(), [], 0
    for a, n in meta["regions"]:
        blobs.append((a, data[o:o + n]))
        o += n
    if o != len(data):
        raise BattleError("bsub_rt.bin does not match bsub_rt.json")
    return fill_tables(blobs, meta["tables"], sub), meta["syms"]


def put_regions(image: bytes, base: int, blobs: list[tuple[int, bytes]], regs: list[tuple[int, int]], sha1: str,
                what: str) -> bytes:
    """image (loaded at base) with the blobs that lie in regs written; the regions must hold what the layout was
    made for (their digest)"""
    if layout.digest(image, base, regs) != sha1:
        raise BattleError(f"{what}: the dead-code regions do not hold the expected code")
    out = bytearray(image)
    for a, b in blobs:
        if any(lo <= a and a + len(b) <= lo + n for lo, n in regs):
            out[a - base:a - base + len(b)] = b
    return bytes(out)


def in_regions(blobs, regs) -> list[tuple[int, bytes]]:
    return [(a, b) for a, b in blobs if any(lo <= a and a + len(b) <= lo + n for lo, n in regs)]


# --- engine and executable ------------------------------------------------------------------------------------

def patch_engine(engine: bytes, syms: dict[str, int]) -> bytes:
    """the engine with its play calls redirected"""
    eng = bytearray(engine)
    for site, (fn, orig) in SITES.items():
        o = site - ENGINE_BASE
        if struct.unpack_from("<I", eng, o)[0] != jal(orig):
            raise BattleError(f"engine: {site:#x} does not hold jal {orig:#x}")
        struct.pack_into("<I", eng, o, jal(syms[fn]))
    return bytes(eng)


def engine_slot(slot_data: bytes, blobs, syms) -> tuple[bytes, int]:
    """(new engine slot, bytes of SLZ stream used): regions written, play calls redirected, re-encoded with slzopt
    (``slz.patch_block``'s stream would not fit) and padded to the original size (the game reads the slot into a
    buffer of that size)."""
    from ..archive import slz
    if slz.header(slot_data)[0] != 1:
        raise BattleError("engine slot: not an SLZ type 1 block")
    eng = put_regions(slz.decompress(slot_data), ENGINE_BASE, blobs, layout.ENGINE, layout.ENGINE_SHA1, "engine")
    eng = patch_engine(eng, syms)
    comp = slzopt.compress(eng)
    if slz.decompress(comp) != eng:
        raise BattleError("SLZ round trip failed")
    if len(comp) > len(slot_data):
        raise BattleError(f"engine slot {len(comp)} B > {len(slot_data)} B")
    return comp + bytes(len(slot_data) - len(comp)), len(comp)


def install_exe(exe: bytes, blobs: list[tuple[int, bytes]], syms: dict[str, int]) -> bytes:
    """the boot executable with the EXE regions written and VSync's head turned into ``j vsync_hook; nop``"""
    if struct.unpack_from("<I", exe, 0x18)[0] != EXE_BASE:
        raise BattleError("EXE: unexpected load address")
    body = put_regions(exe[0x800:], EXE_BASE, blobs, layout.EXE, layout.EXE_SHA1, "EXE")
    o = VSYNC - EXE_BASE
    if struct.unpack_from("<II", body, o) != layout.VSYNC_HEAD:
        raise BattleError("EXE: VSync head not as expected")
    return exe[:0x800] + body[:o] + layout.vsync_patch(syms["vsync_hook"]) + body[o + 8:]


# --- the build step -------------------------------------------------------------------------------------------


# --- pack copies (vpsub f607660, 2bff4b3; TECHNICAL "Battle lines played from pack copies") ------------------------
# A battle pack keeps its own copies of some lines (Bloodbane's fire breath plays 'Burn to ashes!' 0x2E82 from boss
# pack 1116, not from slot 963 where its record is): such a copy gets a record of its own, timed by its own clip.

ITEM_HEAD = 16              # a pack item's header; its sound object follows (the play hook's clip address)
TRIM_MAX = 4                # most ADPCM blocks (28 samples, ~1.8 ms at 15592 Hz each) trim_clip may drop


def pack_copies(arch, plan: dict, per: dict, texts: dict, report: list[str]) -> dict[int, list[int]]:
    """Slots outside ``per`` holding a copy of a clip that has an entry in a slot of ``per``, as {slot: [sample
    ids]}; the copies' text is added to ``texts`` under the copy's slot (in place). Candidates: the plan's slots."""
    from ..assets.voice import find_sounds
    src: dict[int, tuple[int, str]] = {}
    for s, es in sorted(per.items()):
        for e in es:
            src.setdefault(e.sid, (s, texts[(s, e.sid)]))
    wrapped = {w for w, _ in WRAPPERS.values()}
    out = {}
    for s in sorted({r["slot"] for r in plan["replacements"]} - set(per) - wrapped):
        sids = sorted({sm.sample_id for r in find_sounds(s, arch[s]) for sm in r.obj.samples} & set(src))
        for sid in sids:
            texts[(s, sid)] = src[sid][1]
        if sids:
            out[s] = sids
            report.append(f"{s}: copies of " + ", ".join(f"{sid:04x} (text of {src[sid][0]})" for sid in sids))
    return out


def adpcm_start(body: bytes, size: int) -> int:
    """Start of the ADPCM data: the 16-byte phase near the tail where every block header is valid (shift <= 12,
    filter <= 4, flags <= 7); the same as tools/voicewav.py."""
    def score(o: int) -> float:
        hdr = body[o:len(body) - 15:16]
        flg = body[o + 1:len(body) - 14:16]
        ok = sum((h & 15) <= 12 and (h >> 4) <= 4 and f <= 7 for h, f in zip(hdr, flg))
        return ok / max(1, len(hdr))
    guess = len(body) - size
    return max(range(max(0, guess - 16), guess + 16), key=lambda o: (score(o), -abs(o - guess)))


def trim_clip(body: bytes, obj, n: int) -> bytes:
    """The sound object ``body`` (one clip, one region) without its last ``n`` audio blocks: the blocks just before
    the silent end block (flag bit 0, all-zero data) are dropped, the size field and the region's end lowered by
    16*n, the tail zero-filled so the length is unchanged. Only the fading tail goes (vpsub 2bff4b3: 1105/2d8a and
    1351/1e11, about -50 dB); raises ValueError when the clip does not end that way."""
    if len(obj.samples) != 1 or len(obj.samples[0].regions) != 1:
        raise ValueError("not a single-region clip")
    st = adpcm_start(body, obj.adpcm_size)
    blocks = range(st, len(body) - 15, 16)
    end = next((b for b in blocks if body[b + 1] & 1), None)
    if end is None or any(body[end + 2:end + 16]) or any(body[end + 16:]):
        raise ValueError("no silent end block")
    cut = end - 16 * n
    if cut < st or any(body[b + 1] for b in range(cut, end, 16)):
        raise ValueError("flagged blocks in the tail")
    out = bytearray(body[:cut] + body[end:])
    H, tab = obj.script_end, obj.script_end + 4
    struct.pack_into("<I", out, H, obj.size - 16 * n)
    reg = tab + 8 + 8                                      # table header, sample header, the region
    a0, a1 = struct.unpack_from("<II", out, reg + 4)
    if a1 - a0 != obj.samples[0].regions[0].adpcm_length:
        raise ValueError("region not where expected")
    struct.pack_into("<I", out, reg + 8, a1 - 16 * n)
    return bytes(out) + bytes(16 * n)


def item_records(buf: bytes, refs, entries: list, sub, names
                 ) -> tuple[bytes, int, list[str], list[tuple[int, int]], list[tuple]]:
    """Each entry's record inside its own pack item, in the zero bytes after the sound object: the game copies a
    battle pack's voice items one by one into heap blocks of the item's size and reuses the pack's buffer, so a
    record at the pack's end is gone when the clip plays (pack 1116: item 7 alone at 0x801B4E84). A record that
    does not fit trims the clip's fading tail by up to TRIM_MAX blocks. Returns (slot bytes, largest
    clip-to-record distance, report lines, records [(offset, length)], trims [(clip offset, length, blocks,
    sound object)]); an entry whose item has no room is left out (reported)."""
    from ..assets.voice import parse_pack
    items, out, far, msgs, placed, trims = parse_pack(buf), bytearray(buf), 0, [], [], []
    by_sid = {sm.sample_id: r for r in refs for sm in r.obj.samples}
    for e in entries:
        r = by_sid[e.sid]
        it = items[r.item]
        start = it.offset + ITEM_HEAD + r.obj.offset          # the clip address in RAM
        at = -(-(start + r.obj.length) // 4) * 4
        room = it.offset + it.size - at
        record = B.pack_record(sub, names, [e])
        if r.compressed and r.slz_type != 0:
            msgs.append(f"copy {e.sid:04x} (item {r.item}): SLZ type {r.slz_type}, skipped")
            continue
        if len(record) > room and (n := -(-(len(record) - room) // 16)) <= TRIM_MAX:
            try:
                out[start:start + r.obj.length] = trim_clip(bytes(out[start:start + r.obj.length]), r.obj, n)
                at -= 16 * n
                room += 16 * n
                trims.append((start, r.obj.length, n, r.obj))
                msgs.append(f"copy {e.sid:04x} (item {r.item}): clip trimmed by {n} ADPCM blocks ({28 * n} samples)")
            except ValueError as err:
                msgs.append(f"copy {e.sid:04x} (item {r.item}): cannot trim ({err})")
        if len(record) > room or any(out[at:at + len(record)]):
            msgs.append(f"copy {e.sid:04x} (item {r.item}): record {len(record)} B > {room} B spare: skipped")
            continue
        out[at:at + len(record)] = record
        placed.append((at, len(record)))
        far = max(far, at - start)
        msgs.append(f"copy {e.sid:04x} (item {r.item}): record {len(record)} B of {room} B spare")
    return bytes(out), far, msgs, placed, trims


def battle_header(arch, plan: dict, texts: dict | None = None, quips: bool = True
                  ) -> tuple[str, B.Subset, int, bytes]:
    """(code header, glyph subset, scan, sid map) of ``arch``: what the committed runtime is compiled from."""
    st = records(arch, plan, texts, quips)
    return code_header(st["sub"], st["scan"], st["sidmap"]), st["sub"], st["scan"], st["sidmap"]


def records(arch, plan: dict, texts: dict | None = None, quips: bool = True, copies: bool = True,
            vc_only: set | None = None) -> dict:
    """Text, glyph subset and records of ``arch`` (the finished archive); slots without room grow by sectors.
    quips=False leaves out the battle quips (QUIPS); copies=False the records of pack copies (pack_copies).
    ``placed``: {slot: [(offset, length), ...]}; ``trims``: {slot: [(clip offset, length, blocks, object)]}.
    ``vc_only`` (default: battle.json's "_vc_only" when ``texts`` is None, else none): lines left out of the battle
    entries; ``vc_per`` = ``per`` plus their entries (made from the full text, as vpsub's mkbsub does), the
    Voice Collection's input."""
    from ..assets.voice import find_sounds, parse_pack
    if vc_only is None:
        vc_only = load_vc_only() if texts is None else set()
    full = dict(load_texts() if texts is None else texts)
    texts = {k: v for k, v in full.items() if k not in vc_only}
    font = Font(find_font(arch))
    report: list[str] = []
    slots = [s["slot"] for s in plan["sequence_packs"]] + [s for s, _ in clip_slots(plan)]
    if quips:
        slots += [s for s, _ in clip_slots(plan, quips=True)]
    per = {s: entries_for(font, s, arch[s], texts, report) for s in slots}
    vc_per = dict(per)
    for s in sorted({s for s, _ in vc_only if s in per}):
        vc_per[s] = per[s] + [e for e in entries_for(font, s, arch[s], full, []) if (s, e.sid) in vc_only]
    cps: dict[int, list[B.Entry]] = {}                      # pack copies: a record in each item (item_records)
    if copies:
        for s in pack_copies(arch, plan, per, texts, report):
            cps[s] = entries_for(font, s, arch[s], texts, report)
    names_text = [B.name_prefix(n) for n in B.all_names()]
    names_text += [ln for es in [*per.values(), *cps.values()] for e in es for p in e.pages for ln in p.lines]
    sub = B.make_subset(font, names_text)
    names = B.names_table(sub)[0]
    new, scan, placed, grown, trims = {}, 0, {}, [], {}
    for s, es in per.items():
        if not es:
            continue
        buf = arch[s]
        refs = find_sounds(s, buf)
        if len(refs) == 1 and refs[0].item is None:          # a standalone clip slot: record after the clip
            end = refs[0].obj.offset + refs[0].obj.length
        else:
            end = max(i.offset + i.size for i in parse_pack(buf))
        at = end + (-end % 4)
        record = B.pack_record(sub, names, es)
        if at + len(record) > len(buf):
            n = -(-(at + len(record)) // 2048) * 2048       # whole sectors; the slots after it move on the disc
            report.append(f"{s}: record {len(record)} B > padding {len(buf) - at} B: slot grown "
                          f"{len(buf) // 2048} -> {n // 2048} sectors")
            buf += bytes(n - len(buf))
            grown.append(s)
        new[s] = buf[:at] + record + buf[at + len(record):]
        placed[s] = [(at, len(record))]
        if s in WRAPPERS:                                   # the same clip wrapped in another slot: same record
            w, off = WRAPPERS[s]
            wb = arch[w]
            if len(wb) < off + at + len(record):             # (a grown slot: its wrapper grows with it)
                wb += bytes(-(-(off + at + len(record)) // 2048) * 2048 - len(wb))
                grown.append(w)
            if wb[off:off + at + len(record)] != buf[:at] + bytes(len(record)):
                raise BattleError(f"slot {w} no longer wraps slot {s}")
            new[w] = wb[:off + at] + record + wb[off + at + len(record):]
            placed[w] = [(off + at, len(record))]
        first = min(r.obj.offset for r in refs)
        scan = max(scan, at - first)
    for s, es in cps.items():
        if not es:
            continue
        refs = find_sounds(s, arch[s])
        if len(refs) == 1 and refs[0].item is None:          # a party sound bank (622-870): after the bank
            buf, at = arch[s], -(-(refs[0].obj.offset + refs[0].obj.length) // 4) * 4
            record = B.pack_record(sub, names, es)
            if at + len(record) > len(buf):
                report.append(f"{s}: copies, record {len(record)} B > padding {len(buf) - at} B: skipped")
                continue
            new[s] = buf[:at] + record + buf[at + len(record):]
            placed[s] = [(at, len(record))]
            scan = max(scan, at - refs[0].obj.offset)
            report.append(f"{s}: copies, {len(es)} entries, record {len(record)} B of {len(buf) - at} B padding")
            continue
        out, n, msgs, recs, tr = item_records(arch[s], refs, es, sub, names)
        report += [f"{s}: {m}" for m in msgs]
        if recs:
            new[s], placed[s], scan = out, recs, max(scan, n)
            if tr:
                trims[s] = tr
    if not new:
        raise BattleError("no battle subtitle records")
    sidmap = B.sid_map({e.sid for es in per.values() for e in es})
    scan = scan + 0x100 & ~0xFF
    return dict(per=per, vc_per=vc_per, font=font, sub=sub, new=new, scan=scan, sidmap=sidmap, placed=placed, grown=sorted(grown),
                report=report, copies=cps, trims=trims)


def battle_slots(arch, plan: dict, texts: dict | None = None, compiled: bool = False,
                 box_filter: bool = BOX_FILTER, quips: bool = True
                 ) -> tuple[dict[int, bytes], list[tuple[int, bytes]], dict]:
    """The slots battle subtitles change in ``arch`` (the finished archive), the runtime's region images
    [(RAM address, bytes)] and an info dict (symbols in "syms"). compiled=True compiles bsub.c from the full
    header instead of using the committed images (tests); so does box_filter=False (the committed images have the
    message-window filter)."""
    import tempfile
    st = records(arch, plan, texts, quips)
    per, sub, new, scan, sidmap, placed, report = (st[k] for k in (
        "per", "sub", "new", "scan", "sidmap", "placed", "report"))
    if compiled or box_filter != BOX_FILTER:
        with tempfile.TemporaryDirectory() as td:
            blobs, syms, _ = compile_runtime(Path(td), full_header(sub, scan, sidmap), _defines(box_filter))
    else:
        blobs, syms = runtime(sub, scan, sidmap)
    new[ENGINE_SLOT], used = engine_slot(arch[ENGINE_SLOT], blobs, syms)
    fill = {k: sum(len(b) for _, b in in_regions(blobs, regs)) for k, regs in (("exe", layout.EXE),
                                                                              ("engine", layout.ENGINE))}
    info = {"lines": sum(len(es) for es in per.values()), "slots": len(placed), "grown": st["grown"],
            "copies": {s: [e.sid for e in es] for s, es in st["copies"].items()}, "trims": st["trims"],
            "glyphs": len(sub.glyphs), "scan": scan, "box_filter": box_filter, "quips": quips, "region_bytes": fill,
            "engine_stream": used, "engine_slot": len(arch[ENGINE_SLOT]), "sidmap": len(sidmap),
            "vsync_hook": syms["vsync_hook"], "state": layout.STATE, "records": placed, "per": per, "vc_per": st["vc_per"],
            "vc_only": sum(len(es) for es in st["vc_per"].values()) - sum(len(es) for es in per.values()),
            "font": st["font"],
            "syms": {k: syms[k] for k in ("play", "play_actor", "frame", "vsync_hook")}, "report": report}
    return new, blobs, info


# --- output checks (build.verify_output) ----------------------------------------------------------------------

def verify_record_slot(info: dict, slot: int):
    """Check for a slot that got records: valid records, the bytes outside them unchanged (a grown slot: zeros)
    except a trimmed clip (pack copies), which must be exactly trim_clip of the clip before. The check returns
    ``out_data`` with the records zeroed and trimmed clips put back."""
    recs, trims = info["records"][slot], info.get("trims", {}).get(slot, [])

    def check(us_data: bytes, out_data: bytes, cur: bytes) -> bytes:
        cur = cur + bytes(max(0, len(out_data) - len(cur)))
        back = bytearray(out_data)
        for at, n in recs:
            B.parse_record(out_data[at:at + n])
            back[at:at + n] = bytes(n)
        for start, length, n, obj in trims:
            if trim_clip(cur[start:start + length], obj, n) != bytes(back[start:start + length]):
                raise BattleError(f"slot {slot}: trimmed clip at {start:#x} not as expected")
            back[start:start + length] = cur[start:start + length]
        if bytes(back) != cur[:len(out_data)]:
            raise BattleError(f"slot {slot}: bytes outside the subtitle records changed")
        return bytes(back)
    return check


def verify_engine(cur: bytes, out_data: bytes, blobs, syms: dict) -> None:
    """slot 1490: same size, the decompressed engine = the one before with exactly the engine regions (each
    starting with its sentinel) and the three play calls changed"""
    from ..archive import slz
    if len(out_data) != len(cur):
        raise BattleError(f"slot {ENGINE_SLOT}: size changed")
    a, b = slz.decompress(cur), slz.decompress(out_data)
    want = bytearray(a)
    for x, d in in_regions(blobs, layout.ENGINE):
        want[x - ENGINE_BASE:x - ENGINE_BASE + len(d)] = d
    for site, (fn, _) in SITES.items():
        struct.pack_into("<I", want, site - ENGINE_BASE, jal(syms[fn]))
    if bytes(want) != b:
        raise BattleError(f"slot {ENGINE_SLOT}: battle subtitle changes not exact")
    for i, (x, _) in enumerate(layout.ENGINE):
        if struct.unpack_from("<I", b, x - ENGINE_BASE)[0] != layout.SENT_MAGIC + i:
            raise BattleError(f"slot {ENGINE_SLOT}: no sentinel at {x:#x}")
    if any(lo <= s < lo + n for s in SITES for lo, n in layout.ENGINE):
        raise BattleError("a play site lies in a dead-code region")


def verify_exe(out: bytes, base_exe: bytes, blobs, syms: dict) -> None:
    """``out`` = ``base_exe`` with only the EXE regions (holding exactly their images) and VSync's head changed"""
    if len(out) != len(base_exe) or out[:0x800] != base_exe[:0x800]:
        raise BattleError("executable: size or header changed")
    o = 0x800 + VSYNC - EXE_BASE
    if out[o:o + 8] != layout.vsync_patch(syms["vsync_hook"]):
        raise BattleError("executable: VSync hook missing")
    allowed = [(o, o + 8)] + [(0x800 + a - EXE_BASE, 0x800 + a - EXE_BASE + n) for a, n in layout.EXE]
    for i in range(len(out)):
        if out[i] != base_exe[i] and not any(lo <= i < hi for lo, hi in allowed):
            raise BattleError(f"executable: byte {i:#x} changed outside the dead-code regions")
    for a, d in in_regions(blobs, layout.EXE):
        x = 0x800 + a - EXE_BASE
        if out[x:x + len(d)] != d:
            raise BattleError(f"executable: region {a:#x} does not hold the runtime")
