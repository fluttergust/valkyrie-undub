"""Ending credits with the JP voice cast (layout D, chosen 2026-12-01): disc 2 slot 4795.

The US roll stays as it is except:
  * the cast block (entries 0x65..0x6F, one line per actor: "Valkyrie/Lorenta  Megan
    Hollingshead") becomes one line per character: character | EN actor | JP actor
    (romanized), the EN actor on the first line of its group, EN and JP names both 22 px
    high, the three columns centred as a block; 8 px between groups;
  * the JP-only voice recording crew ("Japanese Voice Recording": sound director, recording
    mixer, assistants, sound production manager) is added after the iMagic localization block,
    laid out like the US staff entries.
New text is set in the roll's own font (glyphs cut from the US strips, glyphs.py); the
character names are cut out of the US role strips. The 22 px names sit in the 24 px table
(tag 0x15, height key 0x18) with a 22 px header height: bottom-aligned with the 20 px
character names on a 28 px line, as in the chosen sample.

Strip tables: the cast strips the US roll no longer uses (20 px 2..12, 24 px 2..12) are
replaced in place, the rest appended after the last strip of the table; no strip is shared
between two uses (VRAM cache, vram.py), and the finished roll must have no stale draw.
"""
from __future__ import annotations

import struct

from ..archive import slz
from ..assets.voice import parse_pack
from . import script as S
from .glyphs import cut_names, library, render_text
from .image import decode, encode, hcat, to_height
from .vram import stale
from .text import CUTS, GROUPS, JP_ACTOR, VOICE_CREW, VOICE_HEADING

SLOT = 4795                     # disc 2: ending staff roll pack (overlay 4794)
TAG = {0x10: 0x13, 0x14: 0x14, 0x18: 0x15}     # height key -> pack tag
CAST_FIRST, CAST_LAST, IMAGIC_END = 0x65, 0x6F, 0xAE
W = 640
NAME_H = 22                     # EN and JP actor names
GAP_EN, GAP_JP = 16, 20         # character|EN (the staff role|name gap, 304|320), EN|JP
GROUP_GAP = 4                   # empty line after a cast group: key 4 -> 8 px
ROLE_X, NAME_X = 304, 320       # US staff columns
COMPANY_YOFF = -6               # as the US "(INATEC)" line (entry 0x7B)
COMPANY_END = 0x12              # empty line after a company line: 22 px, so the block gap looks
                                # like the US 28 px one (the company sits 6 px up)
MAX_STRIPS = 255                # the overlay's tables hold 256 pointers, index 0 unused
MAX_SECTORS = 264               # heap budget checked in the emulator (TECHNICAL: ending credits)


class CreditsError(Exception):
    pass


def strip_tables(pack: bytes) -> dict[int, list]:
    """{height key: [None, strip 1, ...]} as images."""
    out = {k: [None] for k in TAG}
    rev = {t: k for k, t in TAG.items()}
    for it in parse_pack(pack):
        if it.tag in rev:
            out[rev[it.tag]].append(decode(pack[it.offset:it.offset + it.size]))
    return out


def _script(pack: bytes) -> bytes:
    it = [i for i in parse_pack(pack) if i.tag == 4]
    if len(it) != 1:
        raise CreditsError("slot 4795: expected one script item")
    return slz.decompress(pack[it[0].offset:it[0].offset + it[0].size])


class _Table:
    """A strip table being rebuilt: replaced and appended strips. Every use gets its own strip:
    the overlay's VRAM cache draws a strip reused far down the roll from a place the ring has
    overwritten since (Jayle and the Iseria Queen, both Urara Takano, showed "Lokia Takano")."""

    def __init__(self, strips: list):
        self.strips = list(strips)          # [None, img, ...]
        self.pads = ["right"] * len(strips)
        self.changed: set[int] = set()
        self.free: list[int] = []

    def add(self, im, pad: str = "right") -> int:
        if self.free:
            i = self.free.pop(0)
            self.strips[i], self.pads[i] = im, pad
        else:
            i = len(self.strips)
            self.strips.append(im); self.pads.append(pad)
        if i > MAX_STRIPS:
            raise CreditsError(f"strip table full ({i} > {MAX_STRIPS})")
        self.changed.add(i)
        return i

    def item(self, i: int) -> bytes:
        return encode(self.strips[i], self.pads[i])


def build_roll(pack: bytes):
    """-> (new script bytes, {height key: _Table}, info) for layout D from the US pack."""
    tabs = strip_tables(pack)
    lib20, lib24 = library(tabs, 20), library(tabs, 24)
    lead, ents = S.parse(_script(pack))
    ids = [e for e, _ in ents]
    for need in range(CAST_FIRST, CAST_LAST + 1):
        if need not in ids:
            raise CreditsError(f"slot 4795: no script entry {need:#x}")
    t20, t24 = _Table(tabs[0x14]), _Table(tabs[0x18])
    t20.free = list(range(2, 13)); t24.free = list(range(2, 13))   # the US cast strips

    # cast: character | EN actor | JP actor
    groups = []
    for idx, names in GROUPS:
        chars = cut_names(tabs[0x14][idx], CUTS[idx])
        jp = [to_height(render_text(lib24, JP_ACTOR[c], 24), NAME_H) for c in names]
        groups.append((list(zip(chars, jp)), to_height(tabs[0x18][idx], NAME_H)))
    wc = max(c.shape[1] for rows, _ in groups for c, _ in rows)
    we = max(e.shape[1] for _, e in groups)
    wj = max(j.shape[1] for rows, _ in groups for _, j in rows)
    x0 = (W - (wc + GAP_EN + we + GAP_JP + wj)) // 2
    xr, xe, xj = x0 + wc, x0 + wc + GAP_EN, x0 + wc + GAP_EN + we + GAP_JP
    cast = []
    for g, (rows, en) in enumerate(groups):
        lines = []
        for k, (c, j) in enumerate(rows):
            ln = S.op(S.KEY, 0x14) + S.op(S.RIGHT, xr) + S.strip(t20.add(c, "left"))
            ln += S.op(S.LEFT, xe) + S.op(S.KEY, 0x18)
            if k == 0:
                ln += S.strip(t24.add(en))
            ln += S.op(S.LEFT, xj) + S.strip(t24.add(j))
            lines.append(ln)
        b = S.op(S.BREAK).join(lines)
        if g + 1 < len(groups):     # 8 px empty line; the last group keeps key 0x18 for 0x70's gap
            b += S.op(S.KEY, GROUP_GAP) + S.op(S.BREAK)
        cast.append(b + b"\0")

    # JP voice recording crew after the iMagic block
    crew = [S.op(S.GAP, 10) + b"\0",
            S.op(S.KEY, 0x18) + S.strip(t24.add(render_text(lib24, VOICE_HEADING, 24))) + S.op(S.GAP, 2) + b"\0"]
    for role, names, comp, *_ in VOICE_CREW:
        for k, n in enumerate(names):
            b = b""
            if k == 0:
                b += S.op(S.KEY, 0x14) + S.op(S.RIGHT, ROLE_X) + S.strip(t20.add(render_text(lib20, role, 20)))
            b += S.op(S.LEFT, NAME_X) + S.op(S.KEY, 0x18) + S.strip(t24.add(render_text(lib24, n, 24)))
            if k + 1 == len(names) and not comp:
                b += S.op(S.BREAK)
            crew.append(b + b"\0")
        if comp:
            crew.append(S.op(S.KEY, 0x14) + S.op(S.LEFT, NAME_X) + S.op(S.YOFF, COMPANY_YOFF)
                        + S.strip(t20.add(render_text(lib20, comp, 20))) + S.op(S.KEY, COMPANY_END) + S.op(S.BREAK) + b"\0")

    body = []
    for eid, b in ents:
        if CAST_FIRST <= eid <= CAST_LAST:
            if eid == CAST_FIRST:
                body += cast
            continue
        body.append(b)
        if eid == IMAGIC_END:
            body += crew
    if t20.free or t24.free:
        raise CreditsError("unused cast strip slots left")
    new = S.assemble(lead, [(ids[0] + k, b) for k, b in enumerate(body)])
    info = {"entries": len(body), "strips20": len(t20.strips) - 1, "strips24": len(t24.strips) - 1,
            "columns": (xr, xe, xj)}
    return new, {0x14: t20, 0x18: t24}, info


def _pad4(b: bytes) -> bytes:
    return b + b"\0" * (-len(b) % 4)


def patch_pack(pack: bytes) -> tuple[bytes, dict]:
    """Slot 4795 (any build of it: the voice item may already be the JP clip) -> layout D.

    Existing items keep their place (the build checks the voice clip by item index); changed
    strips and the script are replaced in place, new strips go after the last item (the
    overlay fills each strip table in pack order, whatever lies between)."""
    items = parse_pack(pack)
    if items is None:
        raise CreditsError("slot 4795 is not a pack")
    new_script, tabs, info = build_roll(pack)
    n, unk = struct.unpack_from("<II", pack)
    rev = {TAG[k]: k for k in tabs}
    out_items: list[tuple[int, bytes]] = []
    count = {t: 0 for t in rev}
    for it in items:
        data = pack[it.offset:it.offset + it.size]
        if it.tag == 4:
            data = _pad4(slz.compress(new_script))
        elif it.tag in rev:
            count[it.tag] += 1
            t = tabs[rev[it.tag]]
            if count[it.tag] in t.changed:
                data = t.item(count[it.tag])
        out_items.append((it.tag, data))
    for tag, k in rev.items():
        out_items += [(tag, tabs[k].item(i)) for i in range(count[tag] + 1, len(tabs[k].strips))]
    if unk != 8 + 8 * n:
        raise CreditsError(f"slot 4795: header word 1 is {unk:#x}, not the data offset {8 + 8 * n:#x}")
    # word 1 = offset of the item data (func_80030250 reads the items from there)
    hdr = bytearray(struct.pack("<II", len(out_items), 8 + 8 * len(out_items)))
    for tag, data in out_items:
        hdr += struct.pack("<II", tag, len(data))
    out = bytes(hdr) + b"".join(d for _, d in out_items)
    if -(-len(out) // 2048) > MAX_SECTORS:
        raise CreditsError(f"slot 4795: {len(out)} B needs more than {MAX_SECTORS} sectors")
    bad, _ = stale(out)
    if bad:
        raise CreditsError(f"slot 4795: strips drawn from overwritten VRAM: {sorted(bad)}")
    info = {**info, "items": (n, len(out_items)), "bytes": (len(pack), len(out)),
            "script": len(new_script)}
    return out, info


def verify_slot(us_pack: bytes, out_pack: bytes, voice_items) -> None:
    """Independent check of the written slot: out_pack must be layout D made from the US pack
    with only the voice items (indices `voice_items`) taken from out_pack."""
    u, a = parse_pack(us_pack), parse_pack(out_pack)
    if a is None or [i.tag for i in a[:len(u)]] != [i.tag for i in u]:
        raise CreditsError("slot 4795: pack layout changed")
    payload = [out_pack[y.offset:y.offset + y.size] if j in voice_items else us_pack[x.offset:x.offset + x.size]
               for j, (x, y) in enumerate(zip(u, a))]
    hdr = bytearray(us_pack[:8])
    for x, d in zip(u, payload):
        hdr += struct.pack("<II", x.tag, len(d))
    if patch_pack(bytes(hdr) + b"".join(payload))[0].rstrip(b"\0") != out_pack.rstrip(b"\0"):
        raise CreditsError("slot 4795: staff roll does not match layout D")
