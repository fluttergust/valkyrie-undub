"""Battle subtitles: build-time model of ``bsub.c`` (ported from vpsub, TECHNICAL "Battle subtitles").

Lines spoken in battle sequences (Purify Weird Soul, Great Magic, boss lines) come from sequence packs that the
engine (slot 1490) loads per attack. Each clip has a sample id (u16 at clip + 0x12; the clip pointer is the sound object) whose high byte is the
speaker. The text goes into the pack's own sector padding as one *record*, found at run time by scanning
forward from the clip being played for ``MAGIC``. ``bsub.c`` copies the clip's entry out (the pack is freed
when the attack ends) and draws it on every frame until its pages run out.

Record (little endian, 4-aligned, placed after the pack's last item)::

    u32 MAGIC0, u32 MAGIC1, u16 nentries, u16 record bytes
    entry: u16 sample id, u8 speaker (name index, 0xFF none), u8 npages, u16 entry bytes (header included)
           page: u16 start, u16 end (vsyncs from the play call), u8 n0, n0 glyphs, u8 n1, n1 glyphs

Glyphs are indices into the font subset stored with the code (``Subset``), ``GAP`` (0xFF) = 1 px more. The
speaker's name (``NAMES``, plus ": ") starts the first line of each page, in the name colour. Each line is
centred on its own; the first line's top ink row is ``TOP``. Text can be drawn smaller (``Subset`` scale),
anti-aliased with 2-bit coverage. Pages fade in and out like the vision text (``modulation``).
"""
from __future__ import annotations

import math
import re
import struct
from dataclasses import dataclass, field

MAGIC0, MAGIC1 = 0x42555356, 0x31545854          # "VSUB", "TXT1"
GAP = 0xFF
FONT_ROWS = 12             # the game font's cell height
SCALE = 0.8                # default text scale (bsub.c rows = ceil(12 * scale), pitch = rows + 1); user choice
SPACING = 0                # px added to each scaled glyph advance (0.8 with no extra spacing: user choice)
FONT = "snap8"             # glyph style (make_subset): "snap8" 8-row pixel-snapped (user choice 2026-11-22), "snap10", "box"
TOP = 10                   # top ink row of line 0 on the 320x224 battle screen (the HUD sits at the bottom)
SCREEN_W = 320
LINE_W = 288               # bitmap width per line in px (VRAM: 72 halfwords)
X0 = (SCREEN_W - LINE_W) // 2   # screen x of each line's bitmap (its sprites span the whole LINE_W)
ENTRY_MAX = 160            # bsub.c copies an entry into a voice buffer of this size (largest so far 137 B)
TAIL = 30                  # vsyncs a page stays after the voice ends
BAND_ROWS = 12             # VRAM band y 240..251: bitmap rows (nrows + 2 halo rows) must fit
OUTLINE = 7                # bitmap index of outline pixels (ink: 1..3 text, 4..6 name)
FADE_IN = 8                # modulation per vsync from a page's start (0 -> 0x80 in 16 vsyncs)
FADE_SWAP = 16             # per vsync before a page that another page follows (8 vsyncs)
FADE_OUT = 4               # per vsync before the entry's last page ends (32 vsyncs, within TAIL + 2)
FPS = 59.94

# speaker byte (sample id >> 8) -> name. 0x11 + character record (vptrans tools/emu/pwsgen.py, gmgen.py:
# party id = record + 1, roster order = record order without the party members).
NAMES = {
    0x11: "Lenneth", 0x12: "Freya", 0x13: "Arngrim", 0x14: "Jelanda", 0x15: "Lawfer", 0x16: "Belenus",
    0x17: "Llewelyn", 0x18: "Kashell", 0x19: "Janus", 0x1A: "Nanami", 0x1B: "Yumei", 0x1C: "Aelia",
    0x1D: "Jun", 0x1E: "Lyseria", 0x1F: "Badrach", 0x20: "Grey", 0x21: "Lorenta", 0x22: "Mystina",
    0x23: "Shiho", 0x24: "Jayle", 0x25: "Suo", 0x26: "Gandar", 0x27: "Lucian", 0x28: "Lezard",
    0x29: "Brahms",
}
# 0x2C-0x31 (bosses and enemy Great Magic casters): each speaker byte holds two voices, told apart by bit 7 of
# the sample id's low byte (e.g. 0x2C0B "You'll find me very different from Gabriel Celeste" vs 0x2C87/0x2C88
# Gabriel Celeste's lines). (speaker byte, half) -> name; only voices identified from their lines (HANDOFF lists
# the open ones).
BOSS_NAMES = {
    (0x2C, 0): "Iseria Queen", (0x2C, 1): "Gabriel Celeste",
    (0x2D, 0): "Akhetamen", (0x2D, 1): "Barbarossa",          # 2026-11-27: every named 0x2D voice fits the halves
    (0x2E, 0): "Genevieve", (0x2E, 1): "Bloodbane", (0x31, 0): "Hrist",
    (0x2F, 0): "Wraith", (0x2F, 1): "Surt",               # 2026-11-27: each half follows that boss's Voice Collection list
}


# single voices identified by the user (review page notes, 2026-11-22) where the halves above do not separate
# them (0x30 was thought to hold Lezard as well; 0x300B, 2094, is Loki's: user 2026-12-01, vpsub 564bc47)
SID_NAMES = {
    0x2F89: "Surt", 0x2F8A: "Surt", 0x2F8B: "Surt", 0x2F8C: "Surt", 0x2FAF: "Surt", 0x2FB2: "Surt",
    0x2E06: "Genevieve", 0x2E42: "Genevieve", 0x2E45: "Genevieve",
    0x2D0E: "Akhetamen", 0x2D46: "Akhetamen", 0x2D49: "Akhetamen",
    0x2D8B: "Barbarossa", 0x2DA7: "Barbarossa", 0x2DA9: "Barbarossa",
    0x2F0B: "Wraith", 0x2F48: "Wraith", 0x2F4A: "Wraith",
    0x3004: "Loki", 0x3006: "Loki", 0x3007: "Loki", 0x300B: "Loki", 0x300C: "Loki", 0x3057: "Loki", 0x3059: "Loki",
    # battle quips (slots 9-1020), review notes 2026-11-27 (990-992: Surt, the user's correction; 0x2D80 Barbarossa)
    0x2D45: "Akhetamen", 0x2DA6: "Barbarossa", 0x2E41: "Genevieve", 0x2E01: "Genevieve", 0x2E02: "Genevieve",
    0x2E05: "Genevieve", 0x2F47: "Wraith", 0x2F00: "Wraith", 0x2F01: "Wraith", 0x2F02: "Wraith",
    0x2FAE: "Surt", 0x3056: "Loki", 0x3005: "Loki",
    0x2F83: "Surt", 0x2F84: "Surt", 0x2F85: "Surt", 0x2D80: "Barbarossa",
    # Loki's quips by his Voice Collection list order (single ids), user 2026-11-27
    **{sid: "Loki" for sid in (0x3000, 0x3001, 0x3002, 0x3003, 0x3008, 0x3009, 0x300A, 0x300F, 0x3010, 0x3013, 0x3017)},
}


def speaker(sid: int) -> str | None:
    """Name shown before a clip's text, from its sample id (None: no name)."""
    return SID_NAMES.get(sid) or BOSS_NAMES.get((sid >> 8, sid >> 7 & 1)) or NAMES.get(sid >> 8)


def all_names() -> list[str]:
    return list(dict.fromkeys([*NAMES.values(), *BOSS_NAMES.values(), *SID_NAMES.values()]))


@dataclass
class Page:
    start: int                 # vsyncs from the play call
    end: int
    lines: list[str]           # 1 or 2 lines, the first without the name


@dataclass
class Entry:
    sid: int
    speaker: str | None
    pages: list[Page] = field(default_factory=list)


class Subset:
    """The glyphs the stored text uses (names included), in first-use order, at ``scale`` of the 12 px font.

    Glyphs are box-filtered to ``ceil(12 * scale)`` rows of 2-bit coverage levels (0 clear, 3 full ink; at scale 1
    every inked pixel is 3), so ``bsub.c`` draws them anti-aliased with three ink shades per colour."""

    def __init__(self, font, texts, scale: float = SCALE, spacing: int = SPACING):
        self.font, self.scale, self.spacing = font, scale, spacing          # spacing: px added to each advance
        self.nrows = math.ceil(FONT_ROWS * scale - 1e-6)      # 5/6 -> 10, not 11
        self.glyphs: list[int] = []
        for t in texts:
            for c in t:
                g = font.index(c)
                if g not in self.glyphs:
                    self.glyphs.append(g)
        if len(self.glyphs) >= GAP:
            raise ValueError("too many glyphs")
        self.local = {g: k for k, g in enumerate(self.glyphs)}

    def gw(self, g: int) -> int:
        """Scaled advance of font glyph ``g`` plus ``spacing``."""
        return max(1, round(self.font.widths[g] * self.scale)) + self.spacing

    def encode(self, text: str) -> bytes:
        """Local glyph indices with ``GAP`` (1 px each) where ``Font.layout`` puts the glyph further right
        (its touch gap), positions scaled from the full-size layout."""
        out, pen = bytearray(), 0
        for g, x in self.font.layout(text):
            out += bytes([GAP]) * max(0, round(x * self.scale) - pen) + bytes([self.local[g]])
            pen = max(pen, round(x * self.scale)) + self.gw(g)
        return bytes(out)

    def widths(self) -> bytes:
        return bytes(self.gw(g) for g in self.glyphs)

    def levels(self, g: int) -> list[list[int]]:
        """Coverage levels 0..3 of font glyph ``g``: nrows x gw(g)."""
        src = self.font.rows(g)
        k, w = 1 / self.scale, self.gw(g)
        out = []
        for j in range(self.nrows):
            row = []
            for i in range(w):
                cov = 0.0
                for y in range(int(j * k), min(FONT_ROWS, math.ceil((j + 1) * k))):
                    oy = min(y + 1, (j + 1) * k) - max(y, j * k)
                    for x in range(int(i * k), min(16, math.ceil((i + 1) * k))):
                        if src[y] >> (15 - x) & 1:
                            cov += oy * (min(x + 1, (i + 1) * k) - max(x, i * k))
                cov /= k * k
                row.append(min(3, int(math.sqrt(cov) * 3 + 0.5)))      # sqrt: keep 1 px strokes visible
            out.append(row)
        return out

    def rows(self) -> list[list[int]]:
        """Per glyph, per row: u32 of 2-bit levels, column 0 in bits 31..30."""
        return [[sum(v << (30 - 2 * q) for q, v in enumerate(r)) for r in self.levels(g)] for g in self.glyphs]


CRY = re.compile(r"^[aeiouyhgwr]+$", re.I)
INTERJECTIONS = {"ah", "oh", "uh", "ugh", "gah", "argh", "rawr", "ha", "hah", "huh", "agh", "ow"}


def is_cry(word: str) -> bool:
    w = word.replace("'", "").lower()
    return bool(CRY.match(w)) and (w in INTERJECTIONS or re.search(r"(.)\1", w) is not None)


def clean_text(text: str) -> str | None:
    """A transcription as shown: None for a wordless cry (every word an interjection or a held run of vowels/h/g/w/
    y/r: "AHHHHH!", "UGH!", "Oh gaaaa"; death and pain cries need no subtitle), else with letter runs over 4 cut to 4 (Whisper writes a
    held "Nooo" with up to 90 letters)."""
    words = re.findall(r"[A-Za-z']+", text)
    if not words or all(is_cry(w) for w in words):
        return None
    return re.sub(r"([A-Za-z])\1{4,}", r"\1\1\1\1", text)


def unify_texts(texts: dict, min_len: int = 40, ratio: float = 0.9) -> dict:
    """The same words spoken by several characters (Great Magic chants: one script, a clip per caster) get one
    text: transcriptions of at least ``min_len`` chars whose letters match by ``ratio`` (difflib) are grouped and
    all set to the group's most common variant (ties: the first in sorted order). Whisper's slips differ per voice
    ("canst"/"can", "Asta"/"Aster", "infernos and brace"), so the majority is usually right."""
    import difflib
    from collections import Counter
    norm = lambda t: re.sub(r"[^a-z ]", "", t.lower())
    groups: list[list] = []
    for k in sorted(texts, key=lambda k: (texts[k], k)):
        if len(texts[k]) < min_len:
            continue
        for g in groups:
            if difflib.SequenceMatcher(None, norm(texts[g[0]]), norm(texts[k])).ratio() > ratio:
                g.append(k)
                break
        else:
            groups.append([k])
    out = dict(texts)
    for g in groups:
        best = min(Counter(texts[k] for k in g).items(), key=lambda tn: (-tn[1], tn[0]))[0]
        for k in g:
            out[k] = best
    return out


def name_prefix(name: str | None) -> str:
    return f"{name}: " if name else ""


def line_width(sub: Subset, enc: bytes) -> int:
    w = sub.widths()
    return sum(1 if g == GAP else w[g] for g in enc)


def names_table(sub: Subset) -> tuple[list[str], bytes]:
    """(name list in index order, packed u8 len + glyphs per name)."""
    names = all_names()
    return names, b"".join(bytes([len(e)]) + e for e in (sub.encode(name_prefix(n)) for n in names))


def pack_entry(sub: Subset, names: list[str], e: Entry) -> bytes:
    body = bytearray()
    pre = sub.encode(name_prefix(e.speaker))
    for p in e.pages:
        if not 1 <= len(p.lines) <= 2 or p.end <= p.start:
            raise ValueError(f"{e.sid:#x}: bad page {p}")
        body += struct.pack("<HH", p.start, p.end)
        for k in range(2):
            enc = sub.encode(p.lines[k]) if k < len(p.lines) else b""
            if line_width(sub, (pre if k == 0 else b"") + enc) > LINE_W:
                raise ValueError(f"{e.sid:#x}: line too wide: {p.lines[k]!r}")
            body += bytes([len(enc)]) + enc
    spk = names.index(e.speaker) if e.speaker else 0xFF
    out = struct.pack("<HBBH", e.sid, spk, len(e.pages), 6 + len(body)) + body
    if len(out) > ENTRY_MAX:
        raise ValueError(f"{e.sid:#x}: entry {len(out)} B > {ENTRY_MAX}")
    return out


def pack_record(sub: Subset, names: list[str], entries: list[Entry]) -> bytes:
    body = b"".join(pack_entry(sub, names, e) for e in entries)
    rec = struct.pack("<IIHH", MAGIC0, MAGIC1, len(entries), 12 + len(body)) + body
    return rec + bytes(-len(rec) % 4)


def parse_record(rec: bytes) -> dict[int, bytes]:
    """sample id -> entry bytes (the runtime's lookup)."""
    m0, m1, n, size = struct.unpack_from("<IIHH", rec)
    if (m0, m1) != (MAGIC0, MAGIC1):
        raise ValueError("no record")
    out, o = {}, 12
    for _ in range(n):
        sid, _, _, ln = struct.unpack_from("<HBBH", rec, o)
        out.setdefault(sid, rec[o:o + ln])
        o += ln
    return out


def page_at(entry: bytes, t: int) -> tuple[int, bytes, bytes] | None:
    """(page index, line 0 glyphs, line 1 glyphs) showing at vsync ``t``, or None."""
    _, _, npages, _ = struct.unpack_from("<HBBH", entry)
    o = 6
    for k in range(npages):
        s, e = struct.unpack_from("<HH", entry, o)
        n0 = entry[o + 4]
        l0 = entry[o + 5:o + 5 + n0]
        n1 = entry[o + 5 + n0]
        l1 = entry[o + 6 + n0:o + 6 + n0 + n1]
        if s <= t < e:
            return k, l0, l1
        o += 6 + n0 + n1
    return None


def entry_end(entry: bytes) -> int:
    _, _, npages, _ = struct.unpack_from("<HBBH", entry)
    o, end = 6, 0
    for _ in range(npages):
        s, e = struct.unpack_from("<HH", entry, o)
        end = max(end, e)
        o += 6 + entry[o + 4] + entry[o + 5 + entry[o + 4]]
    return end


def modulation(start: int, end: int, t: int, last: bool) -> int:
    """Fade level 0..0x80 of a page [start, end) at vsync t (bsub.c frame())."""
    return min(0x80, (t - start) * FADE_IN, (end - t) * (FADE_OUT if last else FADE_SWAP))


def render(sub: Subset, name_glyphs: bytes, l0: bytes, l1: bytes) -> list[list[int]]:
    """The 4bpp bitmap ``bsub.c`` uploads: nrows + 2 rows (a halo row above and below) of 2 * LINE_W px
    (line 0 left, line 1 right); 1..3 = text ink levels, 4..6 = name ink levels, OUTLINE = clear pixels next
    to a level 2..3 pixel (left, right, above, below). Same algorithm as bsub.c (place + put + mark)."""
    w, rows = sub.widths(), sub.rows()
    img = [[0] * (2 * LINE_W) for _ in range(sub.nrows + 2)]
    strong = []
    lines = [[(name_glyphs, 4), (l0, 1)], [(l1, 1)]]
    for k, parts in enumerate(lines):
        total = sum(line_width(sub, g) for g, _ in parts)
        x = k * LINE_W + (LINE_W - total) // 2
        for glyphs, base in parts:
            for g in glyphs:
                if g == GAP:
                    x += 1
                    continue
                for j in range(sub.nrows):
                    for q in range(w[g]):
                        v = rows[g][j] >> (30 - 2 * q) & 3
                        if v:
                            img[j + 1][x + q] = base + v - 1
                        if v >= 2:
                            strong.append((x + q, j + 1))
                x += w[g]
    for x, y in strong:
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            if 0 <= x + dx < 2 * LINE_W and not img[y + dy][x + dx]:
                img[y + dy][x + dx] = OUTLINE
    return img


# which sample ids have a subtitle (sid_map), so play() skips the record scan for every other clip (hit cries
# etc.); at most this many bytes
SIDMAP_MAX = 0x200
REFRESH = 8                # frames between bitmap row refreshes (bsub.c voice(); mkbsub --refresh)
SID_HI = (0x10, 0x32)      # speaker bytes covered (high byte of the sample id)
INK_COLOUR = 0x7BDE        # text (light grey), as the vision subtitles
NAME_COLOUR = 0x5BFF       # speaker name (light yellow; 15-bit BGR)


def mix(colour: int, k: int) -> int:
    """15-bit BGR ``colour`` at k/3 over black, opaque (STP set so black stays visible)."""
    return 0x8000 | sum(((colour >> sh & 31) * k // 3) << sh for sh in (0, 5, 10))


def cluts() -> list[int]:
    """Mask CLUT (row 0, drawn B-F): every used index white (with STP, so it blends), as the vision text;
    colour CLUT (row 1, drawn B+F): 1..3 text levels, 4..6 name levels, OUTLINE black (adds nothing).
    At full strength this gives the opaque look: the glyph and its outline on black."""
    mask = [0] + [0xFFFF] * OUTLINE + [0] * (15 - OUTLINE)
    ink = [0] + [mix(INK_COLOUR, k) for k in (1, 2, 3)] + [mix(NAME_COLOUR, k) for k in (1, 2, 3)] + [0x8000]
    return mask + ink + [0] * (16 - len(ink))


def sid_map(sids) -> bytes:
    """Bitmap of the sample ids that have an entry: per speaker byte b in SID_HI a 4-byte head (u16 offset of its
    bits from the map start, u8 byte count, pad), then the bits of low bytes 0..8*count-1 (bit lo & 7 of byte lo >> 3)."""
    lo_hi, n = SID_HI, SID_HI[1] - SID_HI[0]
    per: dict[int, list[int]] = {}
    for sid in sids:
        if not lo_hi[0] <= sid >> 8 < lo_hi[1]:
            raise ValueError(f"{sid:#06x}: speaker byte outside SID_HI {lo_hi[0]:#x}..{lo_hi[1] - 1:#x}")
        per.setdefault(sid >> 8, []).append(sid & 255)
    head, bits = b"", b""
    for b in range(*lo_hi):
        lows = per.get(b, [])
        cnt = max(lows) // 8 + 1 if lows else 0
        bm = bytearray(cnt)
        for lo in lows:
            bm[lo >> 3] |= 1 << (lo & 7)
        head += struct.pack("<HBB", 4 * n + len(bits), cnt, 0)
        bits += bm
    out = head + bits
    out += bytes(-len(out) % 4)
    if len(out) > SIDMAP_MAX:
        raise ValueError(f"sid map {len(out)} B > {SIDMAP_MAX} B")
    return out


def has_sid(m: bytes, sid: int) -> bool:
    """sid_map lookup, as bsub.c known()."""
    b = (sid >> 8) - SID_HI[0]
    if not 0 <= b < SID_HI[1] - SID_HI[0]:
        return False
    off, cnt = struct.unpack_from("<HB", m, 4 * b)
    lo = sid & 255
    return lo >> 3 < cnt and bool(m[off + (lo >> 3)] >> (lo & 7) & 1)


GCHUNK = 4                 # glyphs per table chunk in the static layout


def glyph_rows(sub: Subset) -> list[str]:
    """``grows`` for bsubdata.h: 2-bit levels per column in a u32 (column 0 in bits 31..30), or, when every level is
    0 or 3 (the 1-bit snapped fonts), one bit per column in a u16 (column 0 in bit 15; ``GBITS 1``, half the data
    area; bsub.c ``grow()`` spreads it back). The table comes in chunks of GCHUNK glyphs behind a pointer table:
    small pieces for the many small regions of dead code (layout.py)."""
    rows = sub.rows()
    one = all((r >> (2 * k) & 3) in (0, 3) for g in rows for r in g for k in range(16))

    def pack(r):
        return sum(1 << k for k in range(16) if r >> (2 * k) & 3) if one else r
    typ = "u16" if one else "u32"
    gs = ["{" + ",".join(f"{pack(r):#x}" for r in g) + "}" for g in rows]
    chunks = [gs[i:i + GCHUNK] for i in range(0, len(gs), GCHUNK)]
    return [f"#define GBITS {1 if one else 2}",
            *(f"static const {typ} grows{k}[{len(c)}][ROWS] = {{" + ",".join(c) + "};" for k, c in enumerate(chunks)),
            f"static const {typ} (*const growtab[])[ROWS] = {{" + ",".join(f"grows{k}" for k in range(len(chunks)))
            + "};", f"#define GROWS(g) growtab[(g) / {GCHUNK}][(g) % {GCHUNK}]"]


def header(sub: Subset, scan: int = 0x30000) -> str:
    """``bsubdata.h`` for bsub.c: layout constants, CLUTs, the font subset and the names table."""
    names, blob = names_table(sub)
    if sub.nrows + 2 > BAND_ROWS:
        raise ValueError(f"{sub.nrows} glyph rows + 2 halo rows > the {BAND_ROWS}-row VRAM band")
    out = [f"/* generated by vpsub.bsub.header() */",
           *(f"#define {k} {v}" for k, v in dict(
               MAGIC0=f"{MAGIC0:#x}u", MAGIC1=f"{MAGIC1:#x}u", GAP=GAP, ROWS=sub.nrows, PITCH=sub.nrows + 1, TOP=TOP, X0=X0,
               LINE_W=LINE_W, ENTRY_MAX=ENTRY_MAX, SCAN_BYTES=f"{scan:#x}u",
               INK_COLOUR=f"{INK_COLOUR:#x}", NAME_COLOUR=f"{NAME_COLOUR:#x}", NGLYPH=len(sub.glyphs),
               OUTLINE=OUTLINE, FADE_IN=FADE_IN, FADE_SWAP=FADE_SWAP, FADE_OUT=FADE_OUT,
               SID_HI0=f"{SID_HI[0]:#x}u", SID_NHI=SID_HI[1] - SID_HI[0],
               NNAMES=len(names)).items()),
           "static const u8 gwidth[NGLYPH] = {" + ",".join(map(str, sub.widths())) + "};",
           *glyph_rows(sub),
           "static const u8 names[] = {" + ",".join(map(str, blob)) + "};",
           "static const u16 clut[32] __attribute__((aligned(4))) = {" + ",".join(f"{c:#x}" for c in cluts()) + "};",
           ""]
    return "\n".join(out)


def make_subset(font, texts, scale: float = SCALE, spacing: int = SPACING, style: str = FONT) -> Subset:
    """The glyph subset in ``style``: "box" (``Subset``, box filtered at ``scale``) or a ``snapfont.STYLES`` name
    (pixel-snapped, narrowed to ``scale``)."""
    if style == "box":
        return Subset(font, texts, scale, spacing)
    from . import snapfont
    sub = snapfont.Snap(font, texts, True, snapfont.STYLES[style])
    sub.scale, sub.spacing = scale, spacing
    return sub


def make_pages(font, name: str | None, text: str, dur: int, scale: float = SCALE,
               spacing: int = SPACING, style: str = FONT) -> list[Page]:
    """Wrap ``text`` (already in the font's charset) into pages of 2 lines after the name prefix; the pages
    share [0, dur] by text length and the last one stays TAIL vsyncs longer. The wrap width (full-size px)
    starts at LINE_W / scale and shrinks until every line fits LINE_W at the drawn (scaled) widths."""
    from . import cues as subs
    pre = font.width(name_prefix(name)) if name else 0
    sub = make_subset(font, [name_prefix(name), text], scale, spacing, style)
    epre = sub.encode(name_prefix(name))

    def fits(pp):
        return all(line_width(sub, (epre if k == 0 else b"") + sub.encode(ln)) <= LINE_W
                   for p in pp for k, ln in enumerate(p))
    w = int(LINE_W / scale) - pre
    while not fits(pp := subs.pages(text, font, w)) and w > 64:
        w -= 4
    times = subs.split_times(0, dur, [len(" ".join(p)) for p in pp], [])
    out = [Page(round(s), round(e), p) for (s, e), p in zip(times, pp)]
    out[-1].end += TAIL
    return out
