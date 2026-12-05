"""Pixel-snapped battle-subtitle font: the game's 12-row font made smaller without filtering (user choice
2026-11-22, ``snap8``: 8 rows, picked from tools/fontcompare.py's sheet).

Every pixel is full ink or clear. Per glyph, rows are dropped band by band, the row whose loss costs least first
(blank rows, then rows whose ink the rows next to them also have): the ascender band (source rows 1..3, with row 0,
which only quote marks and brackets use, ORed into row 1), the x-height band (4..9) and the descender band (10..11).
``snap8`` keeps 2 + 5 + 1 rows (capitals 7 rows high, x-height 5), ``snap10`` 2 + 6 + 2. Then columns are dropped
down to ``round(width * SCALE)``, only where no ink is lost (each pixel of the column is also in a neighbour
column) and no two strokes would touch, never the spacing column. A 1 px gap goes between neighbours whose
snapped ink would touch (the game font's touch rule, on the new shapes). Glyphs where that loses the shape are drawn by
hand (``Snap.HAND``); tests/test_snapfont.py checks that no glyph falls into more pieces than the game's.
"""
from __future__ import annotations

from . import bsub

STYLES = {"snap8": (2, 5, 1), "snap10": (2, 6, 2)}


def bits(font, g: int) -> list[list[int]]:
    """Glyph ``g`` as 12 rows x width of 0/1."""
    w = font.widths[g]
    return [[r >> (15 - x) & 1 for x in range(w)] for r in font.rows(g)]



class Snap(bsub.Subset):
    """1-bit glyphs: see the module doc. ``bands``: rows kept of the ascender band (source rows 1..3, row 0 folded
    in), the x-height band (4..9) and the descender band (10..11); ``narrow``: columns dropped to round(width * SCALE)."""

    def __init__(self, font, texts, narrow: bool = False, bands: tuple[int, int, int] = (2, 6, 2)):
        super().__init__(font, texts, bsub.SCALE)
        self.nrows, self.narrow, self.bands = sum(bands), narrow, bands      # scale: the narrowing target only
        self.cache: dict[int, list[list[int]]] = {}

    @staticmethod
    def thin(rows: list[list[int]], keep: int, above: list[int] | None, below: list[int] | None) -> list[list[int]]:
        """``rows`` (one band) down to ``keep`` rows, dropping the row whose loss costs least each time: blank rows
        first, then rows whose ink the rows next to them also have; a drop that loses ink or lets two strokes
        touch costs its lost and touching pixels. ``above``/``below``: the neighbouring rows outside the band."""
        rows = [list(r) for r in rows]
        while len(rows) > keep:
            best = None
            for k, r in enumerate(rows):
                up = rows[k - 1] if k > 0 else above
                dn = rows[k + 1] if k + 1 < len(rows) else below
                up, dn = up or [0] * len(r), dn or [0] * len(r)
                lost = sum(v and not (a or b) for v, a, b in zip(r, up, dn))
                touch = sum(a and b and not v for v, a, b in zip(r, up, dn)) if any(r) else 0
                c = (0 if not any(r) else 1 + 3 * lost + 2 * touch, abs(2 * k - len(rows) + 1))
                if best is None or c < best[0]:
                    best = (c, k)
            rows.pop(best[1])
        return rows

    # hand-drawn glyphs where dropping rows loses the shape (8 rows: "e" became a theta, "s" a figure 8)
    HAND = {(2, 5, 1): {"e": ["", "", ".##..", "#..#.", "####.", "#....", ".###.", ""],
                        "s": ["", "", ".###.", "#....", ".##..", "...#.", "###..", ""],
                        "g": ["", "", ".###.", "#..#.", "#..#.", ".###.", "...#.", ".##.."],
                        "y": ["", "", "#...#.", "#...#.", ".#.#..", "..#...", ".#....", "#....."],
                        "k": ["#....", "#....", "#..#.", "#.#..", "##...", "#.#..", "#..#.", ""],
                        "K": [".#...#.", ".#..#..", ".#.#...", ".##....", ".#.#...", ".#..#..", ".#...#.", ""],
                        "<": ["...#.", "..#..", ".#...", "#....", ".#...", "..#..", "...#.", ""],
                        ">": ["#....", ".#...", "..#..", "...#.", "..#..", ".#...", "#....", ""],
                        "3": [".##..", "#..#.", "...#.", ".##..", "...#.", "#..#.", ".##..", ""],
                        "5": ["####.", "#....", "###..", "...#.", "...#.", "#..#.", ".##..", ""],
                        "6": [".##..", "#....", "#....", "###..", "#..#.", "#..#.", ".##..", ""],
                        "9": [".##..", "#..#.", "#..#.", ".###.", "...#.", "...#.", ".##..", ""],
                        "I": ["###", ".#.", ".#.", ".#.", ".#.", ".#.", "###", ""],
                        "S": [".###..", "#...#.", "#.....", ".###..", "....#.", "#...#.", ".###..", ""]}}

    def shape(self, g: int) -> list[list[int]]:
        if g in self.cache:
            return self.cache[g]
        hand = {self.font.index(c): rows for c, rows in self.HAND.get(self.bands, {}).items()}
        if g in hand:
            w = max(map(len, hand[g]))
            self.cache[g] = [[int(ch == "#") for ch in r.ljust(w, ".")] for r in hand[g]]
            return self.cache[g]
        m = bits(self.font, g)
        top = [a | b for a, b in zip(m[0], m[1])]
        na, nx, nd = self.bands
        asc = self.thin([top, m[2], m[3]], na, None, m[4])
        xh = self.thin(m[4:10], nx, asc[-1] if asc else None, m[10])
        rows = asc + xh + self.thin(m[10:12], nd, xh[-1], None)
        if self.narrow:
            want = max(1, round(len(rows[0]) * self.scale)) if any(map(any, rows)) else 3   # space: 3 px
            while len(rows[0]) > want:
                cols = list(zip(*rows))
                best = (None, None)
                last = len(cols) - 1 if not any(cols[-1]) else len(cols)      # keep the spacing column
                for c in range(last):
                    col, n = cols[c], len(cols[c])
                    left = cols[c - 1] if c > 0 else (0,) * n
                    right = cols[c + 1] if c + 1 < len(cols) else (0,) * n
                    lost = any(col[y] and not (left[y] or right[y]) for y in range(n))     # ink no neighbour has
                    merge = any(left[y] and right[y] and not col[y] for y in range(n))    # two strokes would touch
                    if lost or merge:
                        continue
                    k = (1 if not any(col) else 0, abs(2 * c - last + 1))                  # duplicates first, centre first
                    if best[1] is None or k < best[0]:
                        best = (k, c)
                if best[1] is None:                          # only blank or duplicated columns go
                    if not any(map(any, rows)):
                        rows = [r[:want] for r in rows]
                    break
                cols.pop(best[1])
                rows = [list(r) for r in zip(*cols)]
        self.cache[g] = rows
        return rows

    def gw(self, g: int) -> int:
        return len(self.shape(g)[0]) + self.spacing

    def mask(self, g: int) -> list[int]:
        """Rows of glyph ``g`` as ints, column 0 in bit 15 (discfont.Font.rows layout)."""
        return [sum(v << (15 - x) for x, v in enumerate(r)) for r in self.shape(g)]

    def touches(self, a: int, b: int) -> bool:
        """``b`` placed right after ``a`` would have ink on or next to ``a``'s ink in some row (as
        discfont.Font.touches, on the snapped shapes: narrowing changes which neighbours touch)."""
        w = len(self.shape(a)[0])
        return any((ra | ra >> 1) & (rb >> w) for ra, rb in zip(self.mask(a), self.mask(b)))

    def encode(self, text: str) -> bytes:
        """Local glyph indices, a ``GAP`` (1 px) between neighbours whose snapped ink would touch."""
        out, prev = bytearray(), None
        for c in text:
            g = self.font.index(c)
            if prev is not None and self.touches(prev, g):
                out.append(bsub.GAP)
            out.append(self.local[g])
            prev = g
        return bytes(out)

    def levels(self, g: int) -> list[list[int]]:
        return [[3 * v for v in r] for r in self.shape(g)]
