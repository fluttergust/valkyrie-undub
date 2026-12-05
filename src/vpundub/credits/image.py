"""Staff roll strip images as numpy arrays (numpy only, like the rest of the build).

A strip in the pack is `<u16 w><u16 h>` followed by w*h/2 bytes of 4bpp pixels, low nibble
first; w is a multiple of 4 (the overlay uploads it with LoadImage at w/4 halfwords).
Here a strip is a (h, w) uint8 array of grey levels 0..255 in steps of 17 (nibble * 17),
the same values the PIL tools in tools/credits use.
"""
from __future__ import annotations

import math
import struct

import numpy as np


def decode(d: bytes) -> np.ndarray:
    w, h = struct.unpack_from("<HH", d)
    px = np.frombuffer(d, np.uint8, w * h // 2, 4)
    out = np.empty(w * h, np.uint8)
    out[0::2] = px & 15
    out[1::2] = px >> 4
    return out.reshape(h, w) * 17


def encode(im: np.ndarray, pad: str = "right") -> bytes:
    """Strip bytes; the width is padded to a multiple of 4 with blank columns on `pad`'s side."""
    h, w = im.shape
    extra = -w % 4
    if extra:
        z = np.zeros((h, extra), np.uint8)
        im = np.hstack([z, im] if pad == "left" else [im, z])
        w += extra
    n = (im // 17).astype(np.uint8).reshape(-1)
    return struct.pack("<HH", w, h) + (n[0::2] | (n[1::2] << 4)).tobytes()


def hcat(ims: list[np.ndarray]) -> np.ndarray:
    """Side by side, bottom-aligned (tools/credits/samples.hcat)."""
    if len(ims) == 1:
        return ims[0]
    h = max(i.shape[0] for i in ims)
    out = np.zeros((h, sum(i.shape[1] for i in ims)), np.uint8)
    x = 0
    for i in ims:
        out[h - i.shape[0]:, x:x + i.shape[1]] = i
        x += i.shape[1]
    return out


# Lanczos resampling as Pillow 13 does it for 8-bit images (Resample.c: precompute_coeffs,
# normalize_coeffs_8bpp, horizontal pass then vertical pass, 22-bit fixed point), so the strips
# match the PIL-made samples the user chose.
_PREC = 22


def _sinc(x: float) -> float:
    if x == 0.0:
        return 1.0
    x *= math.pi
    return math.sin(x) / x


def _lanczos(x: float) -> float:
    return _sinc(x) * _sinc(x / 3) if -3.0 <= x < 3.0 else 0.0


def _coeffs(in_size: int, out_size: int) -> list[tuple[int, np.ndarray]]:
    scale = in_size / out_size
    fs = max(scale, 1.0)
    support = 3.0 * fs
    ss = 1.0 / fs
    res = []
    for xx in range(out_size):
        center = (xx + 0.5) * scale
        xmin = max(int(center - support + 0.5), 0)
        xmax = min(int(center + support + 0.5), in_size) - xmin
        k = [_lanczos((x + xmin - center + 0.5) * ss) for x in range(xmax)]
        ww = sum(k)
        if ww != 0.0:
            k = [v / ww for v in k]
        res.append((xmin, np.array([int(v * (1 << _PREC) + (0.5 if v >= 0 else -0.5)) for v in k], np.int64)))
    return res


def _pass(a: np.ndarray, coeffs) -> np.ndarray:
    out = np.empty((a.shape[0], len(coeffs)), np.uint8)
    a = a.astype(np.int64)
    for j, (xmin, k) in enumerate(coeffs):
        s = (1 << (_PREC - 1)) + a[:, xmin:xmin + len(k)] @ k
        out[:, j] = np.clip(s >> _PREC, 0, 255)
    return out


def resize(im: np.ndarray, w: int, h: int) -> np.ndarray:
    ih, iw = im.shape
    if iw != w:
        im = _pass(im, _coeffs(iw, w))
    if ih != h:
        im = _pass(im.T, _coeffs(ih, h)).T
    return np.ascontiguousarray(im)


def to_height(im: np.ndarray, h: int) -> np.ndarray:
    """Scale to h px high, back to 16 grey levels (tools/credits/samples.to_height)."""
    w = round(im.shape[1] * h / im.shape[0])
    return resize(im, w, h) // 17 * 17
