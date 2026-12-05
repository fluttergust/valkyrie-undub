"""Glyph set cut from the US staff roll strips, to set new text in the game's credits font
(numpy port of tools/credits/glyphs.py and split.py; same output pixel for pixel).

Each US strip is split into connected components; i/j dots are merged into their letter,
and a strip is used only when the glyph count matches its transcription (text.S20/S24).
Spacing: the step between two glyph left edges is fitted as right[a] + left[b] (+ space)
by least squares over all used strips; across a space the nearest ink is set to the US
strips' measured gap (WORD_GAP).
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np

from .text import S20, S24


def _comps(im: np.ndarray, thr: int):
    """8-connected components of pixels > thr, found column by column (as the PIL tool)."""
    h, w = im.shape
    on = im > thr
    seen = np.zeros_like(on)
    out = []
    for x in range(w):
        for y in range(h):
            if on[y, x] and not seen[y, x]:
                st = [(x, y)]; seen[y, x] = True; c = []
                while st:
                    a, b = st.pop(); c.append((a, b))
                    for da in (-1, 0, 1):
                        for db in (-1, 0, 1):
                            na, nb = a + da, b + db
                            if 0 <= na < w and 0 <= nb < h and on[nb, na] and not seen[nb, na]:
                                seen[nb, na] = True; st.append((na, nb))
                out.append(c)
    return out


def _glyphs(im: np.ndarray, thr: int):
    """Components grouped into glyphs (dots joined to their stem), left to right."""
    h = im.shape[0]
    big, small = [], []
    for c in _comps(im, thr):
        ys = [p[1] for p in c]
        (small if len(c) < 14 and max(ys) < h * 0.45 else big).append(c)
    groups = [list(c) for c in big]
    for c in small:  # dot: join the glyph whose columns are nearest below it
        cx = sum(p[0] for p in c) / len(c)
        best = min(groups, key=lambda g: abs(sum(p[0] for p in g) / len(g) - cx + 2))
        best.extend(c)
    groups.sort(key=lambda g: (min(p[0] for p in g) + max(p[0] for p in g)) / 2)
    return groups


def library(strips: dict[int, list], height: int) -> dict:
    """strips: {strip height: [None, strip 1, strip 2, ...]} (US images)."""
    texts = S24 if height == 24 else S20
    samples = defaultdict(list)
    eqs = []  # (a, b, spaced, distance)
    used = 0
    for idx, text in enumerate(texts, 1):
        if not text or "・" in text:
            continue
        im = strips[height][idx]
        chars = text.replace(" ", "")
        for thr in (0, 17, 34, 51, 68, 85, 102, 119):
            gs = _glyphs(im, thr)
            if len(gs) == len(chars):
                break
        else:
            continue
        used += 1
        x0s = []
        for ch, g in zip(chars, gs):
            xs = [p[0] for p in g]; a, b = min(xs), max(xs) + 1
            o = np.zeros((im.shape[0], b - a), np.uint8)
            for x, y in g:
                o[y, x - a] = im[y, x]
            samples[ch].append(o); x0s.append(a)
        k = 0
        for j, ch in enumerate(text):
            if ch == " ":
                continue
            if k + 1 < len(chars):
                spaced = j + 1 < len(text) and text[j + 1] == " "
                eqs.append((chars[k], chars[k + 1], spaced, x0s[k + 1] - x0s[k]))
            k += 1
    keys = sorted(samples)
    col = {c: i for i, c in enumerate(keys)}; n = len(keys)
    A = np.zeros((len(eqs) + 1, 2 * n + 1)); y = np.zeros(len(eqs) + 1)
    for r, (a, b, sp, d) in enumerate(eqs):
        A[r, col[a]] = 1; A[r, n + col[b]] = 1; A[r, 2 * n] = sp; y[r] = d
    A[-1, n:2 * n] = 1  # pin the left terms to mean 0
    sol = np.linalg.lstsq(A, y, rcond=None)[0]
    right = {c: sol[col[c]] for c in keys}; left = {c: sol[n + col[c]] for c in keys}
    pick = {}
    for c, ims in samples.items():  # the median-width sample
        ims = sorted(ims, key=lambda i: i.shape[1])
        pick[c] = ims[len(ims) // 2]
    if "W" not in pick and "V" in pick:  # no W in the US roll at this size: two Vs
        v = pick["V"]; vw = v.shape[1]; step = int(vw * 0.55)
        w = np.zeros((v.shape[0], vw + step), np.uint8)
        w[:, :vw] = v
        w[:, step:step + vw] = np.maximum(w[:, step:step + vw], v)
        pick["W"] = w; right["W"] = right["V"] + step; left["W"] = 2.0
    return {"glyph": pick, "right": right, "left": left, "space": sol[2 * n], "used": used}


WORD_GAP = {24: 9, 20: 8}  # min ink gap across a space, measured on the US strips


def _word_step(a: np.ndarray, b: np.ndarray, gap: int, default: float, near: int = 6) -> float:
    """Left-edge step from glyph a to glyph b so the nearest ink across a space, row by row
    (rows within `near` count too: italic capitals lean), is `gap` px."""
    pa, pb = a > 0, b > 0
    h = min(pa.shape[0], pb.shape[0])
    pa = np.array([pa[max(0, y - near):y + near + 1].any(0) for y in range(h)])
    best = None
    for y in range(h):
        ra, rb = np.flatnonzero(pa[y]), np.flatnonzero(pb[y])
        if ra.size and rb.size:
            need = ra[-1] + 1 + gap - rb[0]
            best = need if best is None else max(best, need)
    return default if best is None else float(best)


def missing(lib: dict, text: str) -> set[str]:
    return {c for c in text if c != " " and c not in lib["glyph"]}


def render_text(lib: dict, text: str, height: int) -> np.ndarray:
    """text set in the glyph set `lib` (built for `height`), margins like the US strips
    (~1 px left, ~4 px right), even width."""
    if missing(lib, text):
        raise KeyError(f"no glyph for {sorted(missing(lib, text))} at {height} px: {text!r}")
    g, R, L = lib["glyph"], lib["right"], lib["left"]
    chars = [c for c in text if c != " "]
    xs, x, k = [], 0.0, 0
    for j, ch in enumerate(text):
        if ch == " ":
            continue
        xs.append(x)
        if k + 1 < len(chars):
            d = R[ch] + L[chars[k + 1]]
            wd = g[ch].shape[1]
            d = min(max(d, wd - min(4, wd // 4)), wd)  # italic letters overlap a little, never more
            if text[j + 1] == " ":
                d = _word_step(g[ch], g[chars[k + 1]], WORD_GAP[height], wd + lib["space"])
            x += d
        k += 1
    xs = [int(round(v)) for v in xs]
    off = 1 - min(xs)
    w = max(xi + off + g[c].shape[1] for xi, c in zip(xs, chars)) + 4
    out = np.zeros((height, w + (w & 1)), np.uint8)
    for xi, c in zip(xs, chars):  # max-blend so italic overlaps keep both glyphs
        gl = g[c]; x0 = xi + off
        out[:, x0:x0 + gl.shape[1]] = np.maximum(out[:, x0:x0 + gl.shape[1]], gl)
    return out


# Cutting the grouped US cast role strips ("Valkyrie/Lorenta") into single names: the slashes
# are straight italic lines ~15 rows tall, start columns in text.CUTS.
SLANT = 13 * 12 / 14  # x shift over the 12 rows below the slash top


def _lx(x: float, y: int, top: int) -> float:
    return x + SLANT * (top + 13 - y) / 12


def cut_names(im: np.ndarray, cuts, band: float = 2.5) -> list[np.ndarray]:
    h, w = im.shape
    side = lambda x, y, c: x - _lx(c[0], y, c[1])
    parts, bounds = [], [None] + list(cuts) + [None]
    for j in range(len(bounds) - 1):
        o = np.zeros_like(im)
        for y in range(h):
            for x in range(w):
                if (bounds[j] is None or side(x, y, bounds[j]) > band) and \
                   (bounds[j + 1] is None or side(x, y, bounds[j + 1]) < -band):
                    o[y, x] = im[y, x]
        cols = np.flatnonzero(o.any(0))
        parts.append(o[:, cols[0]:cols[-1] + 1])
    return parts
