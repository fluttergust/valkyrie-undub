"""Staff roll script (pack item tag 4, SLZ): reader, writer and a layout simulator.

Format: u32 header size H, then (u32 id, u32 code offset) pairs up to H, then byte code.
The overlay (slot 4794, ../vpdecomp src/ovl/ovl4794) lays out every entry in header order
(func_80032EE4) and finds an entry by binary search on the id (func_80031378), so ids must
be unique and ascending; nothing else refers to them.

Byte code (func_800307C8 draws, func_80030F44 measures a line, func_80031068 a run):
  0x00          end of the entry (the last line's height is added)
  0x01..0x7F    strip index; with bit 7 a two-byte code c = (b0 & 0x7F) | b1 << 7 (strip 0x80..)
  0x4000        line break
  0x4005 n      line break plus (n - 1) * 20 px
  0x4002 k      height key k: the strip table (0x14 -> tag 0x14, 0x18 -> tag 0x15, else tag 0x13)
                and the strips' vertical centring; global (D_800373EA), carried into the next line
                and entry (the draw loop resets it to 0x10 once per frame)
  0x4006 x16    left-align the following strips at x
  0x4007 x16    right-align the run up to the next 0x4006/0x4007 at x
  0x4008 y16    y offset (signed) for the rest of the line; F44/F31068 do not skip its argument,
                so only arguments whose bytes both have bit 7 set (e.g. -6 = fa ff) are safe
  0x4004 n      skipped
A line is as high as the largest key on it (and the key carried in) + 4; a strip is drawn at
y = line top + (line height - current key) / 2 + y offset, at its own header width/height;
a line without an alignment code is centred. Total roll height = 0xF0 + sum of entries;
scroll speed = (total << 8) / 18000 per frame (the roll always takes 18000 frames).
"""
from __future__ import annotations

import struct

END, BREAK, GAP, KEY, SKIP, LEFT, RIGHT, YOFF = 0, 0x4000, 0x4005, 0x4002, 0x4004, 0x4006, 0x4007, 0x4008


def parse(d: bytes) -> tuple[bytes, list[tuple[int, bytes]]]:
    """-> (code before the first entry, [(id, entry bytes)])."""
    n = struct.unpack_from("<I", d)[0]
    ents = [struct.unpack_from("<II", d, 4 + 8 * k) for k in range((n - 4) // 8)]
    offs = [o for _, o in ents] + [len(d) - n]
    return d[n:n + offs[0]], [(eid, d[n + offs[j]:n + offs[j + 1]]) for j, (eid, _) in enumerate(ents)]


def assemble(lead: bytes, entries: list[tuple[int, bytes]]) -> bytes:
    ids = [e for e, _ in entries]
    if ids != sorted(set(ids)):
        raise ValueError("entry ids must be unique and ascending")
    hdr, code = bytearray(struct.pack("<I", 4 + 8 * len(entries))), bytearray(lead)
    for eid, b in entries:
        hdr += struct.pack("<II", eid, len(code))
        code += b
    return bytes(hdr + code)


def op(c: int, *args: int) -> bytes:
    """A control code with its arguments (KEY/GAP/SKIP: one byte; LEFT/RIGHT/YOFF: s16)."""
    b = bytes([0x80 | (c & 0x7F), c >> 7])
    for a in args:
        b += bytes([a]) if c in (KEY, GAP, SKIP) else struct.pack("<h", a)
    if c == YOFF and not all(x & 0x80 for x in b[2:]):
        raise ValueError(f"y offset {args} is misread by the line measure (both bytes need bit 7)")
    return b


def strip(i: int) -> bytes:
    if not 1 <= i < 0x4000:
        raise ValueError(i)
    return bytes([i]) if i < 0x80 else bytes([0x80 | (i & 0x7F), i >> 7])


def _code(b: bytes, p: int) -> tuple[int, int]:
    c = b[p]; p += 1
    if c & 0x80:
        c = (c & 0x7F) | (b[p] << 7); p += 1
    return c, p


def _measure(b: bytes, p: int, key: int, size) -> tuple[int, int]:
    """func_80030F44: (line height, centred x) of the line at p."""
    mx = cur = key; w = 0
    while b[p] != 0:
        c, p = _code(b, p)
        if c >= 0x4000:
            if c in (BREAK, GAP):
                break
            if c == KEY:
                cur = b[p]; p += 1; mx = max(mx, cur)
            elif c == SKIP:
                p += 1
            elif c in (LEFT, RIGHT):
                p += 2
            continue
        w += size(cur, c)[0]
    return mx + 4, ((0x280 - w) & 0xFFFFFFFF) >> 1 & 0xFFFF


def _run(b: bytes, p: int, key: int, size) -> int:
    """func_80031068: width of the strips up to the next alignment code or line end."""
    s = 0; k = key
    while b[p] != 0:
        c, p = _code(b, p)
        if c >= 0x4000:
            if c in (BREAK, GAP, LEFT, RIGHT):
                break
            if c == KEY:
                k = b[p]; p += 1
            elif c == SKIP:
                p += 1
            continue
        s += size(k, c)[0]
    return s


def layout(entries: list[tuple[int, bytes]], size, key: int = 0x10):
    """Simulate func_80032EE4 + func_800307C8.

    size(key, index) -> (w, h) of a strip. Returns (draws, entry tops, total height) with
    draws = [(entry id, x, y, key, strip index)] (y from the top of the first entry)."""
    draws, tops, acc = [], [], 0
    for eid, b in entries:
        tops.append(acc)
        fp, p, spkey, yoff = acc, 0, 0x10, 0
        s5, s7 = _measure(b, 0, key, size)
        while True:
            if b[p] == 0:
                fp += s5
                break
            c, p = _code(b, p)
            if c >= 0x4000:
                if c == BREAK:
                    fp += s5; s5, s7 = _measure(b, p, key, size); yoff = 0
                elif c == GAP:
                    n = b[p]; p += 1
                    fp += s5 + (n - 1) * 20; s5, s7 = _measure(b, p, key, size)
                elif c == KEY:
                    spkey = key = b[p]; p += 1
                elif c == LEFT:
                    s7 = struct.unpack_from("<H", b, p)[0]; p += 2
                elif c == YOFF:
                    yoff = struct.unpack_from("<h", b, p)[0]; p += 2
                elif c == RIGHT:
                    x = struct.unpack_from("<H", b, p)[0]; p += 2
                    s7 = x - _run(b, p, key, size)
                elif c == SKIP:
                    p += 1
                continue
            w, _ = size(key, c)
            draws.append((eid, s7, fp + (s5 - spkey) // 2 + yoff, key, c))
            s7 += w
        acc = fp
    return draws, tops, 0xF0 + acc
