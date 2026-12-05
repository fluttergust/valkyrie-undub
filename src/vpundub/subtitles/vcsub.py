"""Voice Collection subtitles: the data and patches for ``vcsub.c`` (title overlay, slot 1).

Title menu > Sound Mode > Voice Collection plays single-clip archive slots (table of u16 slots in the title
overlay, ``TABLE``), the same clips as the battles. The clip being previewed gets its battle subtitle, at the
bottom of the 512x240 screen, in the battle subtitles' font (``STYLE``; the vision subtitles' full-size font is the
other style), outlined, each font px two screen px wide. The battle entry's pages and timing are kept; each page's
text is wrapped again for that width
(``MAX_W`` font px, up to ``MAX_LINES`` lines). No speaker name in front (user, 2026-11-29: the
menu shows whose voice it is).

``vcsub.c`` is linked right after the title overlay (after the Subtitles option code, if there) and holds its own
text table (by sample id) and glyphs: nothing is read from the clip slots' records. Three patches in the overlay's
clip player ``func_80045DCC`` (``patches``): its entry (every frame while the preview menu is up) -> ``vc_entry``
(draws), the play call -> ``vc_play``, the stop call -> ``vc_stop``.

Ported from vpsub (src/vpsub/vcsub.py, tools/mkbsub.py ``compile_vc``; 669735e). Here the build needs no compiler:
``vcsub_rt.json`` holds the code compiled per link address; the code sees only the tables' declarations
(``header``), their values are compiled apart (``data_source``), and the build fills the tables (text, glyphs: from
the disc) in (``runtime``); tools/subtitle_overlay.py rewrites it.
"""
from __future__ import annotations

import hashlib
import json
import struct
import subprocess
from pathlib import Path

from . import bsub as B
from . import cues
from . import options as O

TABLE = 0x80051184          # u16 archive slots in menu order, zero-ended (D_80051184)
NSLOTS = 1242
ENTRY = 0x80045DCC          # func_80045DCC: addiu sp,sp,-0x28 ; sw s0,0x20(sp)
ENTRY_WORDS = (0x27BDFFD8, 0xAFB00020)
PLAY_CALL = 0x80046024      # jal func_80035D5C (SE-volume wrapper of the driver's clip start)
PLAY_WORD = 0x0C00D757
STOP_CALL = 0x80045EA4      # jal func_8001A174 (stop the clip: Circle, or leaving the menu)
STOP_WORD = 0x0C00685D
MAX_W = 248                 # font px per line: 496 of the screen's 512 px
MAX_LINES = 4
NAMES = False               # speaker name in front of the text, as in battle (off: the menu names the speaker)
GAP = 0xFF                  # line byte: 1 px more before the next glyph (discfont TOUCH_GAP)
LAST_ROW = 220              # y of the last line's bottom ink row (the vision subtitles' place: 12 rows from 209)
LINE_PX = 256               # bitmap width per line in font px (one VRAM byte each: 2 screen px)
TEX_X, TEX_Y = 640, 144     # VRAM: lines' bitmaps at (640..767, 144 + (rows + 2) * line), free in the Voice Collection
CLUT_X, CLUT_Y = 640, 204
CLUT2_X, CLUT2_Y = 640, 190 # the shape's CLUT (subtracted first), in the band under the lines (4 * 10 rows used)
INK = 0x7BDE                # as the vision and battle subtitles
NAME = 0x5BFF
OUTLINE = 0x8000            # black, drawn (0x0000 would be transparent)


def table(module: bytes) -> list[int]:
    """The Voice Collection's archive slots, from the decompressed title overlay."""
    o, out = TABLE - O.OVL_BASE, []
    while (s := struct.unpack_from("<H", module, o + 2 * len(out))[0]) != 0:
        out.append(s)
    if len(out) != NSLOTS:
        raise ValueError(f"Voice Collection table: {len(out)} slots, expected {NSLOTS}")
    return out


def wrap_page(gl, name: str | None, lines: list[str], subs) -> list[str]:
    """A battle page's text wrapped at the drawn widths of ``gl``; ``name`` (None here: ``NAMES``) would go in
    front."""
    text = (B.name_prefix(name) if name else "") + " ".join(lines)
    out = subs.balance(subs.wrap(text, gl, MAX_W), gl, MAX_W)
    if len(out) > MAX_LINES or any(gl.width(ln) > MAX_W for ln in out):
        raise ValueError(f"Voice Collection: page does not fit: {text!r}")
    return out


class Glyphs:
    """The vision subtitles' font: the game font at full size; the glyphs used, numbered in first-use order."""
    nrows = 12

    def __init__(self, font, texts=()):
        self.font, self.ids = font, {}

    def encode(self, line: str) -> bytes:
        out, pen = bytearray(), 0
        for i, x in self.font.layout(line):
            out += bytes([GAP]) * (x - pen)
            out.append(self.ids.setdefault(i, len(self.ids)))
            pen = x + self.font.widths[i]
        if len(self.ids) >= GAP or len(out) > 255:
            raise ValueError("Voice Collection: too many glyphs or a line too long")
        return bytes(out)

    def width(self, line: str) -> int:
        """Drawn width in font px (what ``subs.wrap`` asks a font for)."""
        return self.font.width(line)

    def widths(self) -> list[int]:
        return [self.font.widths[i] for i in sorted(self.ids, key=self.ids.get)]

    def rows(self) -> list[list[int]]:
        """Per glyph: ``nrows`` u16, column 0 in bit 15."""
        return [list(self.font.rows(i)) for i in sorted(self.ids, key=self.ids.get)]


class BattleGlyphs:
    """The battle subtitles' font (``bsub.make_subset``: 8 rows, pixel-snapped, narrowed) for the texts given."""

    def __init__(self, font, texts):
        self.font, self.sub = font, B.make_subset(font, list(texts))
        self.nrows = self.sub.nrows

    def encode(self, line: str) -> bytes:
        out = self.sub.encode(line)
        if len(out) > 255:
            raise ValueError("Voice Collection: a line too long")
        return out

    def width(self, line: str) -> int:
        return B.line_width(self.sub, self.sub.encode(line))

    def widths(self) -> list[int]:
        return list(self.sub.widths())

    def rows(self) -> list[list[int]]:
        return [[sum(1 << (15 - q) for q in range(16) if r >> (30 - 2 * q) & 3) for r in g] for g in self.sub.rows()]


STYLES = {"vision": Glyphs, "battle": BattleGlyphs}
STYLE = "battle"            # default (user, 2026-11-29, after comparing both in the menu)


def enc_width(gl, enc: bytes) -> int:
    w = gl.widths()
    return sum(1 if g == GAP else w[g] for g in enc)


def pack_entry(gl, entry: B.Entry, subs) -> bytes:
    """u8 pages, u8 name bytes on each page's first line; per page u16 start, u16 end, u8 lines, per line u8 n +
    n bytes (glyph ids, GAP)."""
    name = entry.speaker if NAMES else None
    pre = gl.encode(B.name_prefix(name)) if name else b""
    out = bytearray([len(entry.pages), len(pre)])
    for p in entry.pages:
        lines = wrap_page(gl, name, p.lines, subs)
        out += struct.pack("<HHB", p.start, p.end, len(lines))
        for k, ln in enumerate(lines):
            enc = gl.encode(ln)
            if k == 0 and enc[:len(pre)] != pre:
                # the name is followed by a space, so its glyphs never touch the text's: the prefix encodes alike
                raise ValueError(f"Voice Collection: name prefix of {ln!r} encodes differently")
            out += bytes([len(enc)]) + enc
    return bytes(out)


def pack(font, entries: dict[int, B.Entry], subs, style: str | None = None):
    """(glyphs, sample ids sorted, offset of each one's entry, entry data)."""
    texts = [ln for e in entries.values() for p in e.pages for ln in p.lines] + [": "] + B.all_names()
    gl, sids, offs, data = STYLES[style or STYLE](font, texts), [], [], bytearray()
    for sid in sorted(entries):
        sids.append(sid)
        offs.append(len(data))
        data += pack_entry(gl, entries[sid], subs)
    if len(data) > 0xFFFF:
        raise ValueError(f"Voice Collection: {len(data)} B of entries")
    return gl, sids, offs, bytes(data)


def clut() -> list[int]:
    """16 colours: 0 clear, 1 outline, 2 text, 3 name."""
    return [0, OUTLINE, INK | 0x8000, NAME | 0x8000] + [0] * 12        # bit 15: blended (added to the box)


def clut2() -> list[int]:
    """The shape (outline and glyph) in white, blended: subtracted from the picture before the colour is added."""
    return [0, 0xFFFF, 0xFFFF, 0xFFFF] + [0] * 12


def values(gl, sids: list[int], offs: list[int], data: bytes) -> list[tuple[str, str, list[int]]]:
    """vcsub.c's tables in the order of vcdata.h: (C type, name, values)."""
    widths, rows = gl.widths(), gl.rows()
    c, c2 = clut(), clut2()                             # as words: read 32 bits at a time
    return [("u8", "gwidth", list(widths)), ("u16", "grows", [r for g in rows for r in g]),
            ("u16", "vc_sids", list(sids)), ("u16", "vc_offs", list(offs)), ("u8", "vc_data", list(data)),
            ("u32", "clut", [c[i] | c[i + 1] << 16 for i in range(0, 16, 2)]),
            ("u32", "clut2", [c2[i] | c2[i + 1] << 16 for i in range(0, 16, 2)])]


SIZE = {"u8": 1, "u16": 2, "u32": 4}
LAYOUT = ("vc_sids", "vc_data", "vc_offs", "gwidth", "grows", "clut", "clut2")     # order in the image (as vpsub's)


def table_bytes(gl, sids: list[int], offs: list[int], data: bytes) -> dict[str, bytes]:
    """The tables' bytes as vcsub.c holds them."""
    return {name: b"".join(v.to_bytes(SIZE[t], "little") for v in vals) for t, name, vals in values(gl, sids, offs, data)}


def header(gl, sids: list[int], offs: list[int], data: bytes) -> str:
    """vcdata.h for vcsub.c: the constants and the tables' declarations (type and length). The tables' values are
    not in it: they are defined in a file of their own (``data_source``), so the compiler cannot build anything
    it knows about them into the code (it did: from a table whose bytes were all non-zero it dropped the "entry
    without pages" test), and the code holds for any text of this shape."""
    out = "".join(f"#define {k} {v}\n" for k, v in (
        ("NG", len(gl.widths())), ("NENT", len(sids)), ("GAP", GAP), ("ROWS", gl.nrows), ("BOTTOM", LAST_ROW + 1 - gl.nrows),
        ("PITCH", gl.nrows + 1),
        ("LINE_PX", LINE_PX), ("MAX_LINES", MAX_LINES), ("TEX_X", TEX_X), ("TEX_Y", TEX_Y), ("CLUT_X", CLUT_X),
        ("CLUT_Y", CLUT_Y), ("CLUT2_X", CLUT2_X), ("CLUT2_Y", CLUT2_Y), ("FADE_IN", B.FADE_IN), ("FADE_SWAP", B.FADE_SWAP), ("FADE_OUT", B.FADE_OUT)))
    for ctype, name, vals in values(gl, sids, offs, data):
        out += f"extern const {ctype} {name}[{len(vals)}];\n"
    used = max(len(pg[2]) for o in offs for pg in parse_entry(data, o)[1])
    if TEX_Y + used * (gl.nrows + 2) > CLUT2_Y:
        raise ValueError("Voice Collection: the lines' bitmaps reach the second CLUT")
    return out


def data_source(gl, sids: list[int], offs: list[int], data: bytes, pattern: bool = False) -> str:
    """vcdata.c: the tables' definitions in ``LAYOUT`` order. pattern: a fixed pattern instead of the values (what
    the committed code is linked with: only the tables' places matter there)."""
    vals = {name: (ctype, v) for ctype, name, v in values(gl, sids, offs, data)}
    out = "typedef unsigned char u8;\ntypedef unsigned short u16;\ntypedef unsigned int u32;\n"
    for name in LAYOUT:
        ctype, v = vals[name]
        if pattern:
            v = [i % 251 + 1 for i in range(len(v))]
        out += f"const {ctype} {name}[{len(v)}] = {{" + ",".join(map(str, v)) + "};\n"
    return out


def parse_entry(data: bytes, off: int) -> tuple[int, list[tuple[int, int, list[bytes]]]]:
    """(name bytes, [(start, end, [line bytes])]) of the entry at ``off`` (the model of vcsub.c's reader)."""
    n, pre = data[off], data[off + 1]
    off += 2
    pages = []
    for _ in range(n):
        s, e, nl = struct.unpack_from("<HHB", data, off)
        off += 5
        lines = []
        for _ in range(nl):
            lines.append(data[off + 1:off + 1 + data[off]])
            off += 1 + data[off]
        pages.append((s, e, lines))
    return pre, pages


def render(gl, enc: bytes, pre: int) -> list[list[int]]:
    """A line's bitmap as vcsub.c rasterises it: nrows + 2 rows of LINE_PX CLUT indices, the line centred."""
    widths, rows = gl.widths(), gl.rows()
    img = [[0] * LINE_PX for _ in range(gl.nrows + 2)]
    x = (LINE_PX - enc_width(gl, enc)) // 2
    for k, g in enumerate(enc):
        if g == GAP:
            x += 1
            continue
        for j, r in enumerate(rows[g]):
            for q in range(16):
                if r >> (15 - q) & 1:
                    img[1 + j][1 + x + q] = 3 if k < pre else 2
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        if img[1 + j + dy][1 + x + q + dx] == 0:
                            img[1 + j + dy][1 + x + q + dx] = 1
        x += widths[g]
    return img


def jal(target: int) -> int:
    return 0x0C000000 | (target >> 2) & 0x03FFFFFF


def patches(syms: dict[str, int]) -> list[tuple[int, int, int]]:
    """(address, expected word, new word) in the title overlay."""
    return [(ENTRY, ENTRY_WORDS[0], 0x08000000 | (syms["vc_entry"] >> 2) & 0x03FFFFFF),
            (ENTRY + 4, ENTRY_WORDS[1], 0),
            (PLAY_CALL, PLAY_WORD, jal(syms["vc_play"])),
            (STOP_CALL, STOP_WORD, jal(syms["vc_stop"]))]


def patch_module(module: bytes, image: bytes, syms: dict[str, int], bss_end: int) -> bytes:
    """Decompressed title overlay -> the same with the patches and ``image`` (linked at menu_base) appended."""
    base = O.menu_base(module)
    if syms["vc_entry"] != base or bss_end > O.OVL_LIMIT:
        raise ValueError(f"vcsub not linked at {base:#x}, or its end {bss_end:#x} is past {O.OVL_LIMIT:#x}")
    out = bytearray(module.ljust(base - O.OVL_BASE, b"\0"))
    for addr, old, new in patches(syms):
        o = addr - O.OVL_BASE
        if struct.unpack_from("<I", out, o)[0] != old:
            raise ValueError(f"title overlay {addr:#x}: not {old:#010x} (already patched?)")
        struct.pack_into("<I", out, o, new)
    return bytes(out) + image


# --- the build's side (vptrans): committed code, tables filled at build time -----------------------------------

HERE = Path(__file__).resolve().parent
RT_JSON = HERE / "vcsub_rt.json"
SYMS = ("vc_entry", "vc_play", "vc_stop", "code_end", "data_end", "bss_end")


class VcError(ValueError):
    pass


def entries(module: bytes, per: dict) -> tuple[dict[int, B.Entry], int]:
    """The battle entries (``battle.records``' "per") of the Voice Collection's slots by sample id, and how many
    of its slots have no record in this build."""
    vc, lost = {}, 0
    for s in table(module):
        for e in per.get(s, []):
            if e.sid in vc and vc[e.sid].pages != e.pages:
                raise VcError(f"Voice Collection: sample {e.sid:#x} has two texts (slot {s})")
            vc[e.sid] = e
        lost += s not in per
    return vc, lost


def source_hash(hdr: str) -> str:
    return hashlib.sha1((HERE / "vcsub.c").read_bytes() + hdr.encode()).hexdigest()


def compile(work: Path, hdr: str, data_src: str, base: int
            ) -> tuple[bytes, dict[str, int], dict[str, tuple[int, int]]]:
    """vcsub.c with ``hdr`` as vcdata.h and the tables of ``data_src`` (vcdata.c, compiled apart) linked at
    ``base``: (image up to the end of .data, symbols, {table: (address, size)}). As vpsub's mkbsub.compile_vc but
    for the tables' own file (needs clang, ld.lld, llvm-objcopy, llvm-nm)."""
    from . import layout
    from .patch import CFLAGS, check_hazards
    work.mkdir(parents=True, exist_ok=True)
    (work / "vcdata.h").write_text(hdr)
    (work / "vcsub.ld").write_text(
        f"ENTRY(vc_entry) SECTIONS {{ .text {base:#x} : SUBALIGN(4) {{ *(.text.entry) *(.text*) code_end = .; "
        "*(.rodata*) } . = ALIGN(0x1000); .data : { *vcsub.o(.data*) data_end = .; } .bss : { *vcsub.o(.bss*) "
        "*vcsub.o(COMMON) bss_end = .; } /DISCARD/ : { *(.reginfo) *(.MIPS.abiflags) *(.pdr) *(.comment) "
        "*vcdata.o(.text* .data* .bss*) } }\n")      # (vcdata.o: only its .rodata; its empty sections are 16-aligned)
    obj, dobj, elf, binf = work / "vcsub.o", work / "vcdata.o", work / "vcsub.elf", work / "vcsub.bin"
    (work / "vcdata.c").write_text(data_src)
    subprocess.run(["clang", *CFLAGS, "-I", str(work), "-c", str(HERE / "vcsub.c"), "-o", str(obj)], check=True)
    subprocess.run(["clang", *CFLAGS, "-c", str(work / "vcdata.c"), "-o", str(dobj)], check=True)
    subprocess.run(["ld.lld", "-T", str(work / "vcsub.ld"), str(obj), str(dobj), "-o", str(elf)], check=True)
    subprocess.run(["llvm-objcopy", "-O", "binary", "--only-section=.text", "--only-section=.data", str(elf),
                    str(binf)], check=True)
    syms, sizes = {}, {}
    for line in subprocess.run(["llvm-nm", "-S", str(elf)], check=True, capture_output=True, text=True).stdout.split("\n"):
        f = line.split()
        if len(f) >= 3:
            syms[f[-1]] = int(f[0], 16)
        if len(f) == 4:
            sizes[f[3]] = (int(f[0], 16), int(f[1], 16))
    img = binf.read_bytes()
    if len(img) != syms["data_end"] - base:
        raise VcError(f"vcsub: image {len(img)} B, expected {syms['data_end'] - base}")
    code = img[:syms["code_end"] - base]
    check_hazards(code, base, syms["code_end"])
    for i, w in layout.not_mips1(code):
        raise VcError(f"vcsub: {base + i:#x} holds {w:#010x}: not an R3000 instruction")
    for i in range(0, len(code), 4):                   # no $gp-relative access (base 28)
        w = struct.unpack_from("<I", code, i)[0]
        if w >> 26 in (0x20, 0x21, 0x23, 0x24, 0x25, 0x28, 0x29, 0x2B, 0x09) and w >> 21 & 31 == 28:
            raise VcError(f"vcsub: $gp access at {base + i:#x}")
    return img, syms, {k: sizes[k] for k in LAYOUT if k in sizes}



def bases() -> list[int]:
    """The link addresses: after the Subtitles option code of each title module (``options.bases``)."""
    return sorted({b + len(O.committed(b)[0]) + 3 & ~3 for b in O.bases()})


def compile_committed(work: Path, hdr: str, data_src: str, base: int) -> dict:
    """One link address's entry of vcsub_rt.json: the code, the symbols, where the tables lie. Everything after
    the code is tables or zero (checked), so only the code is stored."""
    img, syms, tabs = compile(work, hdr, data_src, base)
    if set(tabs) != set(LAYOUT):
        raise VcError(f"vcsub: tables {sorted(tabs)}")
    rest = bytearray(img)
    for at, n in tabs.values():
        if at < syms["code_end"] or at + n > syms["data_end"]:
            raise VcError(f"vcsub: table at {at:#x} outside the image's data")
        rest[at - base:at - base + n] = bytes(n)
    if any(rest[syms["code_end"] - base:]):
        raise VcError("vcsub: data other than the tables after the code")
    return {"code": img[:syms["code_end"] - base].hex(), "syms": {k: syms[k] for k in SYMS},
            "tables": [[k, *tabs[k]] for k in LAYOUT]}


def write_committed(work: Path, hdr: str, data_src: str) -> dict:
    """``hdr``: the header (the same on both discs); ``data_src``: tables of its shape (``data_source`` with
    pattern=True: nothing of them is stored)."""
    meta = {"header": source_hash(hdr),
            "images": {f"{b:#x}": compile_committed(work / f"{b:x}", hdr, data_src, b) for b in bases()}}
    RT_JSON.write_text(json.dumps(meta, indent=1) + "\n")
    return meta


def fill(entry: dict, base: int, tables: dict[str, bytes]) -> bytes:
    """The image (linked at ``base``, up to the end of .data) of a vcsub_rt.json entry with ``tables`` in place."""
    code, syms = bytes.fromhex(entry["code"]), entry["syms"]
    if len(code) != syms["code_end"] - base:
        raise VcError("vcsub_rt.json: code length")
    img = bytearray(code.ljust(syms["data_end"] - base, b"\0"))
    for k, at, n in entry["tables"]:
        if len(tables[k]) != n:
            raise VcError(f"Voice Collection: table {k} is {len(tables[k])} B, the committed code expects {n}")
        img[at - base:at - base + n] = tables[k]
    return bytes(img)


def runtime(font, vc: dict[int, B.Entry], base: int, style: str | None = None, compiled: bool = False
            ) -> tuple[bytes, dict[str, int], str]:
    """(image linked at ``base``, symbols, note) for the entries ``vc``: the committed code with the tables filled
    in; refuses code compiled from another header (text, glyphs or vcsub.c changed: rerun
    tools/subtitle_overlay.py). compiled=True compiles vcsub.c from the full header instead (tests; needs LLVM)."""
    import tempfile
    gl, sids, offs, data = pack(font, vc, cues, style)
    if compiled:
        with tempfile.TemporaryDirectory() as td:
            img, syms, _ = compile(Path(td), header(gl, sids, offs, data), data_source(gl, sids, offs, data), base)
    else:
        meta = json.loads(RT_JSON.read_text())
        entry = meta["images"].get(f"{base:#x}")
        if meta["header"] != source_hash(header(gl, sids, offs, data)) or entry is None:
            raise VcError("Voice Collection runtime out of date (text, glyphs, vcsub.c or the title module changed): "
                          "run tools/subtitle_overlay.py (needs LLVM)")
        img, syms = fill(entry, base, table_bytes(gl, sids, offs, data)), entry["syms"]
    note = (f"{len(sids)} lines, {len(gl.widths())} glyphs, {len(data)} B of text; code "
            f"{syms['code_end'] - base} B, image {len(img)} B at {base:#x}, end {syms['bss_end']:#x}")
    return img, syms, note


def vc_module(module: bytes, per: dict, font, style: str | None = None, compiled: bool = False
              ) -> tuple[bytes, dict]:
    """Decompressed title overlay (with the Subtitles option) -> with the Voice Collection subtitles, and an info
    dict."""
    vc, lost = entries(module, per)
    base = O.menu_base(module)
    img, syms, note = runtime(font, vc, base, style, compiled)
    try:
        out = patch_module(module, img, syms, syms["bss_end"])
    except ValueError as e:
        raise VcError(str(e)) from e
    return out, {"lines": len(vc), "base": base, "image": len(img), "end": syms["bss_end"], "slots_without_text": lost,
                 "note": note}


def vc_slot(slot: bytes, per: dict, font, style: str | None = None, compiled: bool = False) -> tuple[bytes, dict]:
    """Slot 1 (one SLZ type 2 block, with the Subtitles option) with the Voice Collection subtitles."""
    from ..archive import slz
    if slz.blocks(slot) != [0] or slz.header(slot)[0] != 2:
        raise VcError(f"slot {O.OVL_SLOT}: expected one SLZ type 2 block")
    new, info = vc_module(slz.decompress(slot), per, font, style, compiled)
    comp = slz.compress(new, 2)
    if slz.decompress(comp) != new:
        raise VcError(f"slot {O.OVL_SLOT}: SLZ round trip failed")
    return comp, info


def verify_slot(before: bytes, out_data: bytes, per: dict, font, style: str | None = None) -> None:
    """``out_data`` is ``before`` (slot 1 as the earlier build steps left it) with the Voice Collection subtitles."""
    from ..archive import slz
    if slz.decompress(out_data) != vc_module(slz.decompress(before), per, font, style)[0]:
        raise VcError(f"slot {O.OVL_SLOT}: unexpected content")
