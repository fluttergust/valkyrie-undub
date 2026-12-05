"""English text fixes: "Nifleheim" -> "Niflheim" (user, 2026-12-03).

The US script spells the land of the dead "Nifleheim" in 20 places per disc (the game itself has "Niflheim"
twice: Gandar's scene, slot 4256, and the world description in slot 4807). Every fix keeps the string's
length, so nothing else moves in the decompressed data and every offset/pointer stays valid:

* scene scripts and the battle message table (strings looked up by offset): the word loses its second "e",
  the rest of the string moves one byte left and a second 0 follows the terminator (nothing visible changes);
* the world map / Valhalla module (slot 4807, last SLZ block; strings may be read one after another): the rest
  of the line moves one byte left and a space glyph goes at the end of the line (before the next control
  byte or terminator), so the line keeps its glyph count.

The changed blocks are re-encoded with `slz.patch_block` (original tokens kept; +1..15 bytes). Pack items after
a changed item move down a few bytes; every slot keeps its sector count (a slot an earlier build step
left without a zero tail may grow by those bytes inside its last sector). Each fix is applied exactly once and
checked: the old word must occur exactly `count` times beforehand, and the decompressed result must equal the
expected bytes. Slot and glyph data are the same on both discs.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

from .archive import slz
from .assets.voice import build_pack, parse_pack

DROP = 4                                    # index of the dropped letter in N-i-f-l-e-h-e-i-m


class TextFixError(RuntimeError):
    pass


@dataclass(frozen=True)
class TextFix:
    slot: int
    kind: str           # "script" (scene script item: script + font blocks), "table" (slot 1988 messages),
    #                     "module" (slot 4807: table of SLZ block offsets)
    where: int          # pack item ("script", "table") or block number ("module")
    word: bytes         # "Nifleheim" in that block's glyph numbering
    count: int          # occurrences in the block
    space: int = 0      # space glyph ("module" only)
    note: str = ""


SCENE_WORD = bytes.fromhex("573545483433343537")       # the scene font's glyph numbers (1-based)
FIXES: tuple[TextFix, ...] = (
    TextFix(1988, "table", 2, bytes.fromhex("3f0718030815080717"), 1, note="battle: 'Open the gates of ...!'"),
    TextFix(3634, "script", 3, SCENE_WORD, 1, note="opening narration 'The Icy Netherworld, ...'"),
    TextFix(3664, "script", 2, SCENE_WORD, 3, note="Badrach's judgement (3 lines)"),
    TextFix(3976, "script", 6, SCENE_WORD, 1, note="Arkdain: 'servant of Queen Hel of ..., eh.'"),
    TextFix(4597, "script", 5, SCENE_WORD, 1, note="'created by Queen Hel of ...!!'"),
    TextFix(4722, "script", 3, SCENE_WORD, 1, note="ending: 'But the Mistress of ..., Hel'"),
    TextFix(4807, "module", 5, bytes.fromhex("0e1c2a190f210f1c23"), 12, space=0x15,
            note="Valhalla / Freya: mission talk, Sacred Phase reports, objectives, Hel's entry"),
)


def slots() -> set[int]:
    return {f.slot for f in FIXES}


def _short(word: bytes) -> bytes:
    return word[:DROP] + word[DROP + 1:]


def _check_count(x: bytes, f: TextFix) -> None:
    n = x.count(f.word)
    if n != f.count:
        raise TextFixError(f"slot {f.slot} {f.kind} {f.where}: {n} occurrences of the word, expected {f.count}")


def fix_offset_strings(x: bytes, starts: list[int], f: TextFix) -> bytes:
    """Strings at sorted offsets `starts` (the last runs to the end of `x`): drop the letter, pad with a 0."""
    _check_count(x, f)
    ends = starts[1:] + [len(x)]
    out = bytearray(x)
    for s, e in zip(starts, ends):
        i = x.find(f.word, s, e)
        if i < 0:
            continue
        if x[e - 1] != 0 or x.find(f.word, i + 1, e) >= 0:
            raise TextFixError(f"slot {f.slot}: string at {s:#x} not 0-terminated or holds the word twice")
        out[s:e] = x[s:i] + _short(f.word) + x[i + len(f.word):e] + b"\0"
    return bytes(out)


def fix_lines(x: bytes, f: TextFix) -> bytes:
    """Drop the letter, move the rest of the line left, put a space before the line's end (a byte >= 0x80 or 0)."""
    _check_count(x, f)
    out = bytearray(x)
    i = x.find(f.word)
    while i >= 0:
        e = i + len(f.word)
        while out[e] and out[e] < 0x80:
            e += 1
        out[i:e] = _short(f.word) + bytes(out[i + len(f.word):e]) + bytes([f.space])
        i = x.find(f.word, i + 1)
    return bytes(out)


def _standalone(data: bytes, off: int) -> tuple[bytes, int]:
    """(the SLZ block at `off` with its `next` field cleared, its `next` field)."""
    nxt = slz.header(data, off)[3]
    end = off + slz.HEADER + slz.decompress_block(data, off)[1]
    blk = bytearray(data[off:end])
    struct.pack_into("<I", blk, 12, 0)
    return bytes(blk), nxt


def _script_starts(x: bytes) -> list[int]:
    size, _, _, count, text = struct.unpack_from("<5I", x, 0)
    at = 28 + size
    if at + 2 * count + text != len(x):
        raise TextFixError("scene script: unexpected layout")
    base = at + 2 * count
    return [base + o for o in struct.unpack_from(f"<{count}H", x, at)]


def _table_starts(x: bytes) -> list[int]:
    base = struct.unpack_from("<I", x, 0)[0]
    if base < 4 or (base - 4) % 8 or base > len(x):
        raise TextFixError("message table: unexpected header")
    offs = [struct.unpack_from("<I", x, 8 + 8 * k)[0] for k in range((base - 4) // 8)]
    starts = sorted({base + o for o in offs})
    if starts[-1] >= len(x):
        raise TextFixError("message table: offset past the end")
    return starts


def new_data(f: TextFix, x: bytes) -> bytes:
    """The fixed decompressed block."""
    if f.kind == "script":
        y = fix_offset_strings(x, _script_starts(x), f)
    elif f.kind == "table":
        y = fix_offset_strings(x, _table_starts(x), f)
    else:
        y = fix_lines(x, f)
    if len(y) != len(x) or y.count(f.word) or y.count(_short(f.word)) < f.count:
        raise TextFixError(f"slot {f.slot}: fix not applied as expected")
    return y


def _fix_item(item: bytes, f: TextFix) -> bytes:
    """A pack item whose first SLZ block holds the text (the rest of a chain is copied)."""
    blk, nxt = _standalone(item, 0)
    new = bytearray(slz.patch_block(blk, new_data(f, slz.decompress(blk))))
    new += bytes(-len(new) % 4)             # pack items stay 4-byte aligned (an odd item hung battles, slot 1988)
    if nxt:
        struct.pack_into("<I", new, 12, len(new))
        out = bytes(new) + item[nxt:]
    else:
        out = bytes(new) if len(new) >= len(item) else bytes(new) + bytes(len(item) - len(new))
    if len(out) % 4:
        raise TextFixError(f"slot {f.slot} item {f.where}: {len(out)} B is not a multiple of 4")
    return out


def _module_offsets(data: bytes) -> list[int]:
    n = struct.unpack_from("<I", data, 0)[0]
    offs = [w & 0xFFFFFF for w in struct.unpack_from(f"<{n}I", data, 4)]   # top byte: a flag, kept
    if not 0 < n < 64 or any(data[o:o + 3] != b"SLZ" for o in offs):
        raise TextFixError("module: unexpected block table")
    return offs


def fix_slot(data: bytes, f: TextFix) -> bytes:
    """`data` (the slot as the build has it) with fix `f`; the slot keeps its byte length (zero tail used)."""
    if f.kind == "module":
        offs = _module_offsets(data)
        if f.where != len(offs) - 1:
            raise TextFixError("module: only the last block can grow")
        o = offs[f.where]
        blk, _ = _standalone(data, o)
        new = slz.patch_block(blk, new_data(f, slz.decompress(blk)))
        out = data[:o] + new
        if any(data[o + len(blk):]) or len(out) > len(data):
            raise TextFixError(f"slot {f.slot}: no room after the last block")
        return out + bytes(len(data) - len(out))
    pack = parse_pack(data)
    if pack is None:
        raise TextFixError(f"slot {f.slot}: not a pack")
    items = [data[i.offset:i.offset + i.size] for i in pack]
    items[f.where] = _fix_item(items[f.where], f)
    out = build_pack(data, items)
    end = max(i.offset + i.size for i in pack)
    if any(data[end:]) or -(-len(out) // 2048) > -(-len(data) // 2048):
        raise TextFixError(f"slot {f.slot}: pack needs more sectors ({len(out)} B, was {len(data)} B)")
    return out + bytes(max(0, len(data) - len(out)))


def fixed(slot: int, data: bytes) -> bytes:
    """`data` with every fix of `slot`."""
    for f in FIXES:
        if f.slot == slot:
            data = fix_slot(data, f)
    return data


def fixed_slots(cur) -> dict[int, bytes]:
    """{slot: fixed data} for every fixed slot; `cur(slot)` gives the slot as the build has it so far."""
    return {s: fixed(s, cur(s)) for s in sorted(slots())}


def text_blocks(data: bytes, f: TextFix) -> bytes:
    """The decompressed text block of fix `f` in slot `data` (tests, verification)."""
    if f.kind == "module":
        return slz.decompress_block(data, _module_offsets(data)[f.where])[0]
    pack = parse_pack(data)
    it = pack[f.where]
    return slz.decompress(data[it.offset:it.offset + it.size], 0)
