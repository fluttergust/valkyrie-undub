"""The staff roll's VRAM strip cache (overlay 4794 func_80031160), simulated frame by frame.

The overlay uploads each strip once into a ring of two 512-row columns (x 0x280 / 0x300; a strip
is moved to row 0x100 rather than cross it) and remembers its place in a 128-entry table keyed by
(strip, height key), without checking that the place still holds it. A strip that is drawn again
after the ring wrapped over it (e.g. one strip used by two entries far apart) shows other pixels.
`stale(pack)` lists every such draw; the build requires none.
"""
from __future__ import annotations

from collections import defaultdict

from . import script as S
def stale(pack: bytes):
    """-> ({(entry, key, strip): [frames drawn stale]}, frames)."""
    from . import layout as L
    tabs = L.strip_tables(pack)
    tab = lambda k: tabs[k if k in tabs else 0x10]
    size = lambda k, i: tab(k)[i].shape[::-1]
    _, ents = S.parse(L._script(pack))
    draws, tops, total = S.layout(ents, size)
    bottoms = tops[1:] + [total - 0xF0]
    by_entry = defaultdict(list)
    for d in draws:
        by_entry[d[0]].append(d)
    eids = [e for e, _ in ents]
    speed = (total << 8) // 18000
    cache = []                      # ring of 128 [(strip id, key, x, y, w, h, serial)]
    ci = 0
    owner = {}                      # (col, row) -> load serial
    col, row, serial = 0x280, 0, 0
    sh_fx = 0x1E000
    bad = defaultdict(list)         # (entry, key, idx) -> [frame]
    frame = 0
    while (sh_fx >> 8) + (total - 0xF0) > 0:
        sh = sh_fx >> 8
        for eid, top, bot in zip(eids, tops, bottoms):
            if not (bot + sh >= 0 and top + sh < 0x1E0):
                continue
            for _, x, y, k, i in by_entry[eid]:
                hit = next((c for c in cache if c[0] == i and c[1] == k), None)
                if hit is None:
                    w, h = size(k, i)
                    n = row + h
                    if n > 0x200:
                        row = 0; col += 0x80
                        if col >= 0x380:
                            col = 0x280
                    elif row < 0x100 <= n:
                        row = 0x100
                    serial += 1
                    for r in range(row, row + h):
                        owner[(col, r)] = serial
                    hit = (i, k, col, row, w, h, serial)
                    row += h
                    if len(cache) < 128:
                        cache.append(hit)
                    else:
                        cache[ci] = hit
                    ci = (ci + 1) % 128
                else:
                    _, _, c, r0, w, h, s = hit
                    if any(owner[(c, r)] != s for r in range(r0, r0 + h)) and 0 <= y + sh < 0x1E0:
                        bad[(eid, k, i)].append(frame)
        sh_fx -= speed
        frame += 1
    return bad, frame

