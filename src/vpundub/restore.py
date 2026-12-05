"""Restorations of Japanese graphics and code the US release changed (on by default; `build --no-jp-restore`
turns all off, `--no-jp-restore NAME` / `--jp-restore NAMES` select them, names in RESTORATIONS).

Asset swaps only: a pack item of the US slot is replaced by the same item of the paired JP slot; every other
item, the item order and the tags stay as on the US disc. See TECHNICAL.md "JP restorations".

  slot 6     item 2      title screen logo, left part (8bpp 210x238 at VRAM (512,0)): the JP image carries the
                         ring text "Should Deny The Divine Destiny of The Destinies"
  slot 4723  items 0, 2  ending A/B closing scene: tile sheet and tile layout with the same ring text on the
                         final logo
  slots 4767-4793        the 27 full-screen character pictures behind the "Please insert DISC 2" screen
                         (16-bit 512x480 TIMs, SLZ): whole slots from JP 4884-4910. The JP pictures carry the
                         ring text on the logo; the English "Please insert DISC 2" text is drawn separately by
                         the US code and stays.

One code patch (title_katakana): the title screen module (slot 1, SLZ) gets back the sprite of the katakana
"ヴァルキリープロファイル" under the logo. The image is still in US slot 6 (item 8, 4bpp 184x18 at VRAM
(512,238), CLUT (80,504)); the US code only dropped the sprite. A 48-instruction routine appended to the
module adds it to the draw list between the logo sprites and the last texture-page primitive, as the JP
code does (JP module file offset 0x7E84..0x7F1C).

Lezard's teleport effect (teleport_code): the effect is a routine in the code item (tag 0x12) of the ten
scene packs it appears in; the US release rewrote it (US routine 0xA60 bytes, JP 0x824 + a 5-entry jump
table). The JP routine is relinked to the US engine (relink.py, TELEPORT_MAP) and written over the US
routine in place; the room left over is zero. Nothing else in the code item moves, and the item keeps its
size. The routine also starts the effect's sounds, so their timing comes back with it.

Badrach's Purify Weird Soul (badrach_pack): battle pack 1521 (JP 1644). The JP attack ends with animation
105 (he throws the cigarette away); the US code drops it and plays animations 110 and 111 on timers, and the
US animation table and sprite sheets lack the frames. The four code items (one per party position, same
load address in both builds) are the JP code relinked with BATTLE_MAP; the animation table (item 5) and the
sprite sheets (item 6) are the JP items. The slot grows from 36 to 40 sectors. The JP table's victory
animations (70, 71: he lights a cigarette) take sprites from the victory sheet the battle loads at the win
(US slot 2013, JP 2136, one slot of sprite sheets, 6144 bytes in both): with the US sheet his win pose is
scrambled pixels, so that slot is the JP one too (found with tests/play/badrach_victory.json).

Ending A text screen (ending_script): before the final logo the JP ending shows "Should Deny The Divine
Destiny / of / The Destinies" as a text block of the scene script (slot 4723 item 3; JP 4840). The US script
lacks the 7 script words, the string and the glyphs. They are put back: the words at the same place (calls
and jumps behind it moved on by 7), the string as a new last string, its 17 glyphs copied from the JP scene
font as new last glyphs.
"""
from __future__ import annotations

import hashlib
import struct

from . import relink
from .archive import slz
from .assets.voice import build_pack, parse_pack

# ---- title screen module (slot 1) ----
TITLE_SLOT = 1
TITLE_BASE = 0x8002F824          # load address of the module
TITLE_LEN = 274888               # US module, decompressed; the routine goes right behind it (free RAM)
TITLE_SITE = 0x7F80              # file offset of the two instructions replaced by `jal hook; nop`
TITLE_SITE_OLD = (0xA0AB000B, 0x8CA40008)     # sb t3,0xb(a1) ; lw a0,8(a1)
KANA_XY = (256, 152)             # screen position, as in the JP code
KANA_UV_CLUT = 0x7E05EE00        # u 0, v 238, CLUT (80,504)
KANA_WH = (184, 18)


def _title_hook() -> bytes:
    """MIPS I routine. In: a1 = last primitive written (the next free packet is a1+8), a2 = 0x00FFFFFF,
    t1 = 0xFF000000, t2 = ordering-table base, t3 = 1, s7 = fade level. Writes a SPRT (code 0x64) at a1+8,
    links it at the head of the current ordering-table entry, moves a1/t0/the packet pointer 0x14 on and
    runs the two replaced instructions."""
    at, v0, v1, a0, a1, a2, a3, t0, t1, t2, t3, s7, t8, ra = 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 23, 24, 31

    def i(op, rs, rt, imm):
        return op << 26 | rs << 21 | rt << 16 | imm & 0xFFFF

    def r(fn, rd, rs, rt, sh=0):
        return rs << 21 | rt << 16 | rd << 11 | sh << 6 | fn

    def lui(rt, v): return i(15, 0, rt, v)
    def ori(rt, rs, v): return i(13, rs, rt, v)
    def addiu(rt, rs, v): return i(9, rs, rt, v)
    def sw(rt, off, rs): return i(43, rs, rt, off)
    def lw(rt, off, rs): return i(35, rs, rt, off)
    def sll(rd, rt, sh): return r(0, rd, 0, rt, sh)
    def addu(rd, rs, rt): return r(0x21, rd, rs, rt)
    def subu(rd, rs, rt): return r(0x23, rd, rs, rt)
    def and_(rd, rs, rt): return r(0x24, rd, rs, rt)
    def or_(rd, rs, rt): return r(0x25, rd, rs, rt)

    def li(rt, v):
        return [lui(rt, v >> 16), ori(rt, rt, v & 0xFFFF)]

    x, y = KANA_XY
    w, h = KANA_WH
    code = [
        addiu(a3, a1, 8),                                   # a3 = the sprite packet
        lui(v0, 0x0400), sw(v0, 0, a3),                     # tag: 4 words
        sll(v1, s7, 8), or_(v1, v1, s7), sll(a0, s7, 16), or_(v1, v1, a0),
        lui(a0, 0x6400), or_(v1, v1, a0), sw(v1, 4, a3),    # SPRT, colour = fade level
        *li(v0, y << 16 | x), sw(v0, 8, a3),
        *li(v0, KANA_UV_CLUT), sw(v0, 0xC, a3),
        *li(v0, h << 16 | w), sw(v0, 0x10, a3),
        lui(v1, 0x8006), lw(v1, -0x1C30, v1), 0,            # ordering-table index (D_8005E3D0)
        sll(v0, v1, 2), addu(v0, v0, v1), sll(v0, v0, 2), subu(v0, v0, v1),
        sll(v0, v0, 2), addu(v0, v0, v1), sll(v0, v0, 2), addu(v0, v0, t2),   # entry = base + index * 0x134
        lw(v1, 0, v0), lw(a0, 0, a3), 0,
        and_(a0, a0, t1), and_(t8, v1, a2), or_(a0, a0, t8), sw(a0, 0, a3),   # sprite.next = entry head
        and_(v1, v1, t1), and_(t8, a3, a2), or_(v1, v1, t8), sw(v1, 0, v0),   # entry head = sprite
        addiu(a1, a1, 0x14), addiu(t0, a1, 8),
        lui(at, 0x8006), sw(t0, -0x1C24, at),               # packet pointer (D_8005E3DC)
        TITLE_SITE_OLD[0],                                  # sb t3,0xb(a1)
        r(8, 0, ra, 0),                                     # jr ra
        TITLE_SITE_OLD[1],                                  # lw a0,8(a1)
    ]
    return struct.pack(f"<{len(code)}I", *code)


def title_module(us_module: bytes) -> bytes:
    """The decompressed US title module with the katakana sprite routine appended and hooked."""
    if len(us_module) != TITLE_LEN or struct.unpack_from("<2I", us_module, TITLE_SITE) != TITLE_SITE_OLD:
        raise RestoreError("slot 1: not the US title module")
    hook = TITLE_BASE + TITLE_LEN
    jal = 3 << 26 | (hook >> 2) & 0x3FFFFFF
    out = bytearray(us_module + _title_hook())
    struct.pack_into("<2I", out, TITLE_SITE, jal, 0)
    return bytes(out)


def title_module_len() -> int:
    """Length of title_module's result (the menu code of subtitles/options.py goes behind it)."""
    return TITLE_LEN + len(_title_hook())


def title_slot(us_slot: bytes) -> bytes:
    if not slz.is_slz(us_slot):
        raise RestoreError("slot 1: not SLZ")
    return slz.compress(title_module(slz.decompress(us_slot)), 2)


def verify_title_slot(us_data: bytes, out_data: bytes) -> None:
    if not slz.is_slz(out_data) or slz.decompress(out_data) != title_module(slz.decompress(us_data)):
        raise RestoreError("slot 1: unexpected content")


# ---- Lezard's teleport effect (scene packs, code item tag 0x12) ----
TELEPORT_SLOTS = (3692, 3694, 3696, 3897, 3898, 3900, 3915, 3918, 3921, 4727)     # JP slot = US slot + 117
SCENE_CODE_TAG = 0x12
SCENE_BASE_US = 0x800899B0       # load address of a scene pack's code item
SCENE_BASE_JP = 0x80089558
TELE_LEN = 0x824                 # JP routine, up to and including `jr ra; nop`
TELE_TABLE = 5                   # entries of its jump table (`switch` over the five rings)
TELE_TABLE_REF = 0xC8            # offset in the routine of `lui s4, hi; addiu s4, s4, lo` (table address)
TELE_SHA1 = "3b53b14aba0fdde90ab4e55f364f243b1f9a67a9"      # sha1(relink.skeleton(JP routine)), see _tele_find
TELE_US_LEN = 0xA60              # US routine
# JP -> US addresses of everything the JP routine uses outside itself. Each pair is confirmed by scene code
# that is the same in both builds (tests/test_restore.py learns the table again from the discs).
TELEPORT_MAP = {
    0x8001A174: 0x8001A174,      # stop sound (handle)
    0x80039AC4: 0x80039AE8,
    0x80059084: 0x80059180,      # start sound (id, x, y, volume)
    0x800592F0: 0x800593EC,      # move sound (handle, x, y, volume)
    0x80078F10: 0x80079324,      # cos
    0x80078FA4: 0x800793B8,      # sin
    0x8007E2E0: 0x8007E728,      # ordering tables
    0x8007E2E8: 0x8007E730,
    0x8007EC98: 0x8007F0E0,      # primitive packet pointer
    0x8007ED68: 0x8007F1B0,
    0x8007F8FC: 0x8007FD40,      # frame counter
    0x8007F92F: 0x8007FD73,      # draw buffer index
    0x8007F958: 0x8007FD9C,
}

JR_RA = 0x03E00008


def _code_item(data: bytes, slot: int):
    pack = parse_pack(data)
    if pack is None:
        raise RestoreError(f"slot {slot}: not a pack")
    found = [(n, it) for n, it in enumerate(pack) if it.tag == SCENE_CODE_TAG]
    if len(found) != 1:
        raise RestoreError(f"slot {slot}: {len(found)} code items")
    n, it = found[0]
    return n, data[it.offset:it.offset + it.size]


def _tele_find(jp_code: bytes) -> int:
    """Offset of the JP teleport routine in a JP code item (matched by its address-free skeleton)."""
    w = relink.words(jp_code)
    for i, x in enumerate(w):
        o = i * 4
        if x == 0x27BDFFC8 and o + TELE_LEN <= len(jp_code) and \
                hashlib.sha1(relink.skeleton(jp_code[o:o + TELE_LEN])).hexdigest() == TELE_SHA1:
            return o
    raise RestoreError("JP teleport routine not found")


def teleport_code(us_code: bytes, jp_code: bytes) -> bytes:
    """The US code item with the JP teleport routine in place of the US one (same length)."""
    t0 = _tele_find(jp_code)
    uw = relink.words(us_code)
    # the routine starts at the same offset in both builds: each registers a pointer to it
    if uw[t0 // 4] >> 16 != 0x27BD or \
            not any(r[-1] == SCENE_BASE_US + t0 for r in relink.refs(us_code[:t0])) or \
            not any(r[-1] == SCENE_BASE_JP + t0 for r in relink.refs(jp_code[:t0])):
        raise RestoreError("US teleport routine not found at the JP routine's offset")
    try:
        end = next(i for i in range(t0 // 4, len(uw)) if uw[i] == JR_RA) * 4 + 8
    except StopIteration:
        raise RestoreError("end of the US teleport routine not found") from None
    if end - t0 != TELE_US_LEN:
        raise RestoreError(f"US teleport routine is {end - t0:#x} bytes, expected {TELE_US_LEN:#x}")
    fn = bytearray(jp_code[t0:t0 + TELE_LEN])
    hi, lo = struct.unpack_from("<2I", fn, TELE_TABLE_REF)
    if hi >> 16 != 0x3C14 or lo >> 16 != 0x2694:
        raise RestoreError("jump table reference not found in the JP routine")
    table = ((hi & 0xFFFF) << 16) + ((lo & 0xFFFF ^ 0x8000) - 0x8000) - SCENE_BASE_JP
    entries = jp_code[table:table + 4 * TELE_TABLE]
    lo_j, hi_j = SCENE_BASE_JP + t0, SCENE_BASE_JP + t0 + TELE_LEN
    if len(entries) != 4 * TELE_TABLE or not all(lo_j <= e < hi_j for e in struct.unpack(f"<{TELE_TABLE}I", entries)):
        raise RestoreError("JP jump table does not point into the routine")
    # the table goes right behind the routine
    struct.pack_into("<2I", fn, TELE_TABLE_REF, 0x3C140000 | (hi_j + 0x8000) >> 16, 0x26940000 | hi_j & 0xFFFF)
    try:
        block = relink.relink(bytes(fn) + entries, SCENE_BASE_JP + t0, SCENE_BASE_US + t0, TELEPORT_MAP)
    except relink.RelinkError as e:
        raise RestoreError(f"teleport routine: {e}") from e
    return us_code[:t0] + block + bytes(end - t0 - len(block)) + us_code[end:]


def teleport_pack(base: bytes, us_data: bytes, jp_data: bytes, slot: int = -1) -> bytes:
    """`base` (the US pack, possibly with voice items already replaced) with the code item rebuilt from
    the original US and JP code items."""
    n, us_code = _code_item(us_data, slot)
    _, jp_code = _code_item(jp_data, slot)
    items = _items(base, slot)
    if items[n] != us_code:
        raise RestoreError(f"slot {slot}: code item already changed by an earlier build step")
    items[n] = teleport_code(us_code, jp_code)
    return build_pack(base, items)


# ---- Badrach's battle pack (Purify Weird Soul ending with the cigarette) ----
BADRACH_SLOT = 1521
BADRACH_JP_SLOT = 1644               # battle character packs: JP slot = US slot + 123
BATTLE_CODE_TAG = 0x101400           # items 0x101400..3: the same code linked for the four party positions
BATTLE_BASE = 0x800AA800             # load address of position 0, the same in both builds
BATTLE_STEP = 0x4800                 # room per position
BADRACH_DATA_ITEMS = (5, 6)          # animation table (tag 0x400), sprite sheets (tag 0x100500)
BADRACH_VICTORY_SLOT = 2013          # sprite sheets loaded at the win (animations 70, 71), same on both discs
BADRACH_VICTORY_JP_SLOT = 2136
# JP -> US addresses of the battle engine used by Badrach's JP code (learnt from the character packs,
# tests/test_restore.py test_badrach_address_map)
BATTLE_MAP = {
    0x800103D4: 0x800103D4, 0x800104D4: 0x800104D4, 0x80013104: 0x80013104, 0x8001336C: 0x8001336C,
    0x80031194: 0x800311B0, 0x800313C8: 0x800313E4, 0x80035600: 0x80035690, 0x80035EA8: 0x80035F48,
    0x80037124: 0x80037208, 0x80037454: 0x80037538, 0x8003A17C: 0x8003A270, 0x8003DA88: 0x8003DB64,
    0x8003DEBC: 0x8003DF98, 0x80041564: 0x80041660, 0x800460B8: 0x800461E8, 0x80047C10: 0x80047D44,
    0x80047F54: 0x80048088, 0x8004C518: 0x8004C64C, 0x8004D470: 0x8004D5BC, 0x8004EEF8: 0x8004F0C0,
    0x80053470: 0x80053708, 0x8005A114: 0x8005A3AC, 0x8005B760: 0x8005B9E0, 0x8005FD18: 0x80060044,
    0x8006112C: 0x80061458, 0x80061684: 0x800619B0, 0x80067CB8: 0x80068008, 0x80067D48: 0x80068098,
    0x8006C880: 0x8006CBE0, 0x800758C4: 0x80075828, 0x80075944: 0x800758A8, 0x8007826C: 0x800781E0,
    0x8007834C: 0x800782C0, 0x8007C1DC: 0x8007C3F0, 0x8007C1E6: 0x8007C3FA, 0x8007C1E8: 0x8007C3FC,
    0x8007C1EA: 0x8007C3FE, 0x8007C1EC: 0x8007C400, 0x8007C1F0: 0x8007C404, 0x8007C1F2: 0x8007C406,
    0x8007C1F4: 0x8007C408, 0x8007C1F8: 0x8007C40C, 0x8007E5B8: 0x8007E7E0, 0x8007EDB8: 0x8007EFE0,
}


def battle_code(jp_item: bytes, position: int) -> bytes:
    """A JP battle code item (SLZ) relinked for the US engine, compressed again."""
    if not slz.is_slz(jp_item):
        raise RestoreError("battle code item is not SLZ")
    code = slz.decompress(jp_item)
    if len(code) > BATTLE_STEP:
        raise RestoreError("battle code does not fit its position")
    base = BATTLE_BASE + position * BATTLE_STEP
    try:
        out = slz.compress(relink.relink(code, base, base, BATTLE_MAP), 1)
    except relink.RelinkError as e:
        raise RestoreError(f"battle code: {e}") from e
    # pack items start on 4-byte boundaries (the loader reads the SLZ header as words: an item at an odd
    # address is an address error and the game hangs at the battle intro)
    return out + bytes(-len(out) % 4)


def badrach_pack(base: bytes, us_data: bytes, jp_data: bytes) -> bytes:
    """`base` (the US pack as the build has it) with the JP code (relinked), animation table and sprites."""
    slot = BADRACH_SLOT
    us_items, jp_items, items = _items(us_data, slot), _items(jp_data, slot), _items(base, slot)
    tags = [it.tag for it in parse_pack(us_data)]
    if tags != [it.tag for it in parse_pack(jp_data)] or len(items) != len(tags):
        raise RestoreError(f"slot {slot}: US and JP packs are not laid out alike")
    for n, tag in enumerate(tags):
        code = tag & ~3 == BATTLE_CODE_TAG
        if not code and n not in BADRACH_DATA_ITEMS:
            if us_items[n] != jp_items[n]:
                raise RestoreError(f"slot {slot} item {n}: differs between the builds, not handled")
            continue
        if items[n] != us_items[n]:
            raise RestoreError(f"slot {slot} item {n}: already changed by an earlier build step")
        items[n] = battle_code(jp_items[n], tag & 3) if code else jp_items[n]
    return build_pack(base, items)


# ---- ending A: the text screen "Should Deny The Divine Destiny / of / The Destinies" ----
ENDING_SLOT = 4723
ENDING_JP_SLOT = 4840
ENDING_SCRIPT_ITEM = 3               # two SLZ blocks: the scene script (code + strings), the scene's font
SCRIPT_HEADER = 28                   # 7 words: code bytes, 0, entry, strings, string bytes, 2 unknown
OP_PUSH, OP_CALL, OP_JUMP, OP_JUMP_IF = 0x12, 0x14, 0x15, 0x16
ENDING_TEXT_FN = 0x3F5               # script routine that shows one text block (same index in both builds)
ENDING_JP_AT = 0xB0E                 # JP code index of the 7 words that show the screen
ENDING_US_AT = 0xB18                 # where they go in the US code
ENDING_JP_STRING = 0x1A
ENDING_BEFORE, ENDING_AFTER = 0xBE003C03, 0xBE000000      # the words around the place, in both builds
GLYPH_ROWS = 12                      # 16 x 12 pixels, 1 bit per pixel, 2 bytes per row


def _slz_chain(parts: list[bytes], typ: int) -> bytes:
    """SLZ blocks chained through their `next` fields (each block starts on a 4-byte boundary)."""
    out = bytearray()
    for n, part in enumerate(parts):
        blk = bytearray(slz.compress(part, typ))
        blk += bytes(-len(blk) % 4)
        struct.pack_into("<I", blk, 12, 0 if n == len(parts) - 1 else len(blk))
        out += blk
    return bytes(out)


class Script:
    """A scene script block: header, code words, string offsets + strings."""

    def __init__(self, data: bytes):
        self.head = list(struct.unpack_from("<7I", data, 0))
        size, _, _, count, text = self.head[:5]
        if size % 4 or SCRIPT_HEADER + size + 2 * count + text != len(data):
            raise RestoreError("scene script: unexpected layout")
        self.code = list(struct.unpack_from(f"<{size // 4}I", data, SCRIPT_HEADER))
        at = SCRIPT_HEADER + size
        offs = list(struct.unpack_from(f"<{count}H", data, at)) + [text]
        blob = data[at + 2 * count:]
        self.strings = [blob[offs[i]:offs[i + 1]] for i in range(count)]
        if b"".join(self.strings) != blob:
            raise RestoreError("scene script: strings are not stored in order")

    def insert(self, at: int, words: list[int]) -> None:
        """Put `words` in front of code word `at`; calls and jumps to later code follow."""
        n = len(words)
        for i, w in enumerate(self.code):
            if w >> 24 in (OP_CALL, OP_JUMP, OP_JUMP_IF) and w & 0xFFFFFF >= at:
                if w & 0xFFFFFF == at:
                    raise RestoreError("scene script: a jump lands on the insertion point")
                self.code[i] = w + n
        if self.head[2] >= at:
            self.head[2] += n
        self.code[at:at] = words

    def encode(self) -> bytes:
        self.head[0], self.head[3], self.head[4] = 4 * len(self.code), len(self.strings), sum(map(len, self.strings))
        offs, o = [], 0
        for st in self.strings:
            offs.append(o)
            o += len(st)
        if o > 0xFFFF:
            raise RestoreError("scene script: strings too long")
        return (struct.pack("<7I", *self.head) + struct.pack(f"<{len(self.code)}I", *self.code)
                + struct.pack(f"<{len(offs)}H", *offs) + b"".join(self.strings))


class Font:
    """A scene font block: u32 glyphs, u32 rows, a width per glyph, then 2 * rows bytes per glyph."""

    def __init__(self, data: bytes):
        n, rows = struct.unpack_from("<II", data, 0)
        if rows != GLYPH_ROWS or n % 4 or len(data) != 8 + n + 2 * rows * n:
            raise RestoreError("scene font: unexpected layout")
        self.widths = bytearray(data[8:8 + n])
        self.bitmaps = [data[8 + n + 24 * i:8 + n + 24 * (i + 1)] for i in range(n)]

    def encode(self) -> bytes:
        """The glyph count is kept a multiple of 4 (blank glyphs are added), as in every scene font on the
        discs: the bitmaps are read as halfwords, and with an odd count they sit at an odd address (the
        ending froze at the second picture)."""
        widths, bitmaps = bytearray(self.widths), list(self.bitmaps)
        while len(widths) % 4:
            widths.append(0)
            bitmaps.append(bytes(2 * GLYPH_ROWS))
        return struct.pack("<II", len(widths), GLYPH_ROWS) + bytes(widths) + b"".join(bitmaps)


def _string_tokens(text: bytes) -> list[tuple[str, object]]:
    """A script string as ("glyph", number from 1) and ("code", bytes) tokens; the 0 terminator is left out.
    Glyphs: one byte below 0x80, or two bytes (low 7 bits, then the rest). Codes: xx 80 (+1 byte for 83,
    +2 for 91)."""
    out, i = [], 0
    while i < len(text):
        b = text[i]
        if b == 0:
            if i != len(text) - 1:
                raise RestoreError("scene string: text after the terminator")
            break
        if b < 0x80:
            out.append(("glyph", b))
            i += 1
        elif i + 1 < len(text) and text[i + 1] == 0x80:
            n = {0x83: 3, 0x91: 4}.get(b, 2)
            out.append(("code", text[i:i + n]))
            i += n
        else:
            out.append(("glyph", b & 0x7F | text[i + 1] << 7))
            i += 2
    return out


def ending_script(us_item: bytes, jp_item: bytes) -> bytes:
    """The US ending script item with the JP-only text screen: the 7 script words that show it, its string
    (as a new last string) and the glyphs the string uses (copied from the JP font, as new last glyphs)."""
    if any(not slz.is_slz(x) or len(slz.blocks(x)) != 2 for x in (us_item, jp_item)):
        raise RestoreError("ending script: not two SLZ blocks")
    typ = slz.header(us_item)[0]
    us, jp = Script(slz.decompress(us_item, 0)), Script(slz.decompress(jp_item, 0))
    us_font, jp_font = Font(slz.decompress(us_item, 1)), Font(slz.decompress(jp_item, 1))
    words = jp.code[ENDING_JP_AT:ENDING_JP_AT + 7]
    if ([w >> 24 for w in words] != [OP_PUSH] * 6 + [OP_CALL] or words[4] & 0xFFFFFF != ENDING_JP_STRING
            or words[6] & 0xFFFFFF != ENDING_TEXT_FN):
        raise RestoreError("ending script: JP text screen not found")
    for sc, at in ((jp, ENDING_JP_AT), (us, ENDING_US_AT)):
        if sc.code[at - 1] != ENDING_BEFORE or sc.code[at + (7 if sc is jp else 0)] != ENDING_AFTER:
            raise RestoreError("ending script: unexpected code around the text screen")
    if sum(w == OP_CALL << 24 | ENDING_TEXT_FN for w in us.code) < 2:
        raise RestoreError("ending script: text routine not at the same place in the US script")
    glyphs: dict[int, int] = {}                 # JP glyph number -> new US glyph number
    text = bytearray()
    for kind, v in _string_tokens(jp.strings[ENDING_JP_STRING]):
        if kind == "code":
            text += v
            continue
        if v not in glyphs:
            us_font.widths.append(jp_font.widths[v - 1])
            us_font.bitmaps.append(jp_font.bitmaps[v - 1])
            glyphs[v] = len(us_font.widths)
        g = glyphs[v]
        text += bytes([g]) if g < 0x80 else bytes([0x80 | g & 0x7F, g >> 7])
    words[4] = OP_PUSH << 24 | len(us.strings)
    us.strings.append(bytes(text) + b"\0")
    us.insert(ENDING_US_AT, words)
    return _slz_chain([us.encode(), us_font.encode()], typ)


def ending_pack(base: bytes, us_data: bytes, jp_data: bytes) -> bytes:
    """`base` (slot 4723 with the item swaps done) with the script item rebuilt."""
    us_items, jp_items, items = (_items(d, ENDING_SLOT) for d in (us_data, jp_data, base))
    n = ENDING_SCRIPT_ITEM
    if items[n] != us_items[n]:
        raise RestoreError(f"slot {ENDING_SLOT}: script item already changed by an earlier build step")
    items[n] = ending_script(us_items[n], jp_items[n])
    return build_pack(base, items)


# US slot -> (JP slot, items); the slot numbers are the same on both discs
ITEM_SWAPS: dict[int, tuple[int, tuple[int, ...]]] = {
    6: (6, (2,)),
    4723: (4840, (0, 2)),
}


# US slot -> JP slot, whole slot replaced (same numbers on both discs)
SLOT_SWAPS: dict[int, int] = {s: s + 117 for s in range(4767, 4794)}


class RestoreError(RuntimeError):
    pass


def _items(data: bytes, slot: int) -> list[bytes]:
    pack = parse_pack(data)
    if pack is None:
        raise RestoreError(f"slot {slot}: not a pack")
    return [data[i.offset:i.offset + i.size] for i in pack]


def swap_items(us_data: bytes, jp_data: bytes, items: tuple[int, ...], slot: int = -1) -> bytes:
    """The US pack with `items` taken from the JP pack (same item count and tags required)."""
    u, j = _items(us_data, slot), _items(jp_data, slot)
    if [i.tag for i in parse_pack(us_data)] != [i.tag for i in parse_pack(jp_data)]:
        raise RestoreError(f"slot {slot}: US and JP pack layouts differ")
    for n in items:
        u[n] = j[n]
    return build_pack(us_data, u)


# The restorations by name (build --jp-restore NAMES / --no-jp-restore NAME); all are on by default.
RESTORATIONS: dict[str, str] = {
    "title-logo": "title screen logo with the ring text (slot 6 item 2)",
    "title-katakana": "katakana title under the logo (title module, slot 1)",
    "ending-logo": "ring text on the final logo of endings A and B (slot 4723 items 0, 2)",
    "ending-text": "ending A text screen before the final logo (slot 4723 script)",
    "disc-change": "the 27 character pictures behind the disc change screen (slots 4767-4793)",
    "teleport": "Lezard's teleport effect (ten scene packs)",
    "badrach": "Badrach's Purify Weird Soul ends with the cigarette (battle pack 1521)",
}


def selection(names=None) -> set[str]:
    """The set of restoration names (None: all); unknown names raise RestoreError."""
    sel = set(RESTORATIONS if names is None else names)
    bad = sel - set(RESTORATIONS)
    if bad:
        raise RestoreError(f"unknown restoration(s) {', '.join(sorted(bad))}; known: {', '.join(RESTORATIONS)}")
    return sel


def _tables(swaps, slot_swaps, names):
    """(item swaps, whole-slot swaps, code restorations) for the explicit tables or the named selection."""
    if swaps is not None or slot_swaps is not None:
        return swaps or {}, slot_swaps or {}, set()
    sel = selection(names)
    item = {s: ITEM_SWAPS[s] for s, n in ((6, "title-logo"), (ENDING_SLOT, "ending-logo")) if n in sel}
    return item, SLOT_SWAPS if "disc-change" in sel else {}, sel


def slot_set(names=None) -> set[int]:
    """The US slots the selected restorations (default all) change; no disc data needed (emulator tests use it
    to find the segments that load one, see tools/emu/retime.py --through-restored)."""
    swaps, slot_swaps, sel = _tables(None, None, names)
    out = set(swaps) | set(slot_swaps)
    out |= {TITLE_SLOT} if "title-katakana" in sel else set()
    out |= set(TELEPORT_SLOTS) if "teleport" in sel else set()
    out |= {ENDING_SLOT} if "ending-text" in sel else set()
    out |= {BADRACH_SLOT, BADRACH_VICTORY_SLOT} if "badrach" in sel else set()
    return out


def restored_slots(us, jp, current: dict[int, bytes] | None = None, swaps=None,
                   slot_swaps=None, names=None) -> dict[int, bytes]:
    """{slot: new data} for the selected restorations (names, default all; or the explicit swap tables);
    `current` holds slots already changed by earlier build steps."""
    cur = current or {}
    swaps, slot_swaps, sel = _tables(swaps, slot_swaps, names)
    out = {}
    for slot, jslot in slot_swaps.items():
        if slot in cur:
            raise RestoreError(f"slot {slot}: already changed by an earlier build step")
        if not jp[jslot]:
            raise RestoreError(f"slot {slot}: JP slot {jslot} is empty")
        out[slot] = bytes(jp[jslot])
    for slot, (jslot, items) in swaps.items():
        out[slot] = swap_items(cur.get(slot, us[slot]), jp[jslot], items, slot)
    if "title-katakana" in sel:
        if TITLE_SLOT in cur:
            raise RestoreError("slot 1: already changed by an earlier build step")
        out[TITLE_SLOT] = title_slot(us[TITLE_SLOT])
    if "teleport" in sel:
        for slot in TELEPORT_SLOTS:
            out[slot] = teleport_pack(cur.get(slot, us[slot]), us[slot], jp[slot + 117], slot)
    if "ending-text" in sel:
        base = out.get(ENDING_SLOT, cur.get(ENDING_SLOT, us[ENDING_SLOT]))
        out[ENDING_SLOT] = ending_pack(base, us[ENDING_SLOT], jp[ENDING_JP_SLOT])
    if "badrach" in sel:
        out[BADRACH_SLOT] = badrach_pack(cur.get(BADRACH_SLOT, us[BADRACH_SLOT]), us[BADRACH_SLOT],
                                         jp[BADRACH_JP_SLOT])
        if BADRACH_VICTORY_SLOT in cur:
            raise RestoreError(f"slot {BADRACH_VICTORY_SLOT}: already changed by an earlier build step")
        out[BADRACH_VICTORY_SLOT] = bytes(jp[BADRACH_VICTORY_JP_SLOT])
    return out


def verifier(jp, swaps=None, slot_swaps=None, current: dict[int, bytes] | None = None, names=None):
    """{slot: check(us_data, out_data)} for build.verify_output: swapped items are JP, the rest is US;
    whole-slot swaps equal the JP slot (sector padding aside). `current`: the slots as they were before
    the restorations (teleport packs: every item but the code item must still be that)."""
    swaps, slot_swaps, sel = _tables(swaps, slot_swaps, names)

    def tele(slot):
        def check(us_data: bytes, out_data: bytes) -> None:
            n, us_code = _code_item(us_data, slot)
            want = _items((current or {}).get(slot, us_data), slot)
            want[n] = teleport_code(us_code, _code_item(jp[slot + 117], slot)[1])
            if _items(out_data, slot) != want:
                raise RestoreError(f"slot {slot}: unexpected content")
        return check

    def badrach(us_data: bytes, out_data: bytes) -> None:
        want = badrach_pack((current or {}).get(BADRACH_SLOT, us_data), us_data, jp[BADRACH_JP_SLOT])
        if out_data[:len(want)] != want or any(out_data[len(want):]):
            raise RestoreError(f"slot {BADRACH_SLOT}: unexpected content")

    def whole(slot, jslot):
        def check(us_data: bytes, out_data: bytes) -> None:
            want = bytes(jp[jslot])
            if out_data[:len(want)] != want or any(out_data[len(want):]):
                raise RestoreError(f"slot {slot}: not JP slot {jslot}")
        return check

    def make(slot, jslot, items):
        def check(us_data: bytes, out_data: bytes) -> None:
            u, j, o = _items(us_data, slot), _items(jp[jslot], slot), _items(out_data, slot)
            if len(o) != len(u):
                raise RestoreError(f"slot {slot}: item count changed")
            if slot == ENDING_SLOT and "ending-text" in sel:
                u[ENDING_SCRIPT_ITEM] = ending_script(u[ENDING_SCRIPT_ITEM], j[ENDING_SCRIPT_ITEM])
            for n, (a, b, c) in enumerate(zip(u, j, o)):
                if c != (b if n in items else a):
                    raise RestoreError(f"slot {slot} item {n}: unexpected content")
        return check

    out = {s: whole(s, j) for s, j in slot_swaps.items()}
    out.update({s: make(s, j, i) for s, (j, i) in swaps.items()})
    if "ending-text" in sel and ENDING_SLOT not in out:
        out[ENDING_SLOT] = make(ENDING_SLOT, ENDING_JP_SLOT, ())
    if "title-katakana" in sel:
        out[TITLE_SLOT] = verify_title_slot
    if "teleport" in sel:
        out.update({s: tele(s) for s in TELEPORT_SLOTS})
    if "badrach" in sel:
        out[BADRACH_SLOT] = badrach
        out[BADRACH_VICTORY_SLOT] = whole(BADRACH_VICTORY_SLOT, BADRACH_VICTORY_JP_SLOT)
    return out
