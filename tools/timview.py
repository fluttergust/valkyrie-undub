#!/usr/bin/env python3
"""Dump the TIM images of archive slots as PNG (US and JP side by side), to find graphics that differ.

    PYTHONPATH=src python3 tools/timview.py --disc 1 --us 6 --jp 6 --out build/gfx/title
    PYTHONPATH=src python3 tools/timview.py --disc 1 --us 7 --jp 7 --all --out build/gfx/title

A slot is a TIM, an SLZ-compressed TIM, or a pack whose items are either of those. Without --all only the
images that differ between the two versions are written. Every CLUT row of an image is drawn (stacked), since
the row the game uses is chosen by the code. Read only; writes PNG files under --out.
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from vpundub.archive import slz  # noqa: E402
from vpundub.assets.voice import parse_pack  # noqa: E402
from vpundub.build import DEFAULT_CUE, _archive, _open  # noqa: E402


class Tim:
    """A parsed PSX TIM: bpp, CLUT rows (n x colours, 15-bit), pixel array (h x w of indices or 15-bit)."""

    def __init__(self, data: bytes):
        magic, flags = struct.unpack_from("<II", data, 0)
        if magic != 0x10 or flags & ~0xB:
            raise ValueError("not a TIM")
        self.bpp = (4, 8, 16, 24)[flags & 3]
        pos = 8
        self.clut = None
        self.clut_xy = None
        if flags & 8:
            size, x, y, w, h = struct.unpack_from("<IHHHH", data, pos)
            if size != 12 + 2 * w * h or not w or not h:
                raise ValueError("bad CLUT block")
            self.clut = np.frombuffer(data, "<u2", w * h, pos + 12).reshape(h, w)
            self.clut_xy = (x, y)
            pos += size
        size, x, y, w, h = struct.unpack_from("<IHHHH", data, pos)
        size = 12 + 2 * w * h           # some of the game's TIMs carry a wrong block length; w and h are right
        if not w or not h or pos + size > len(data):
            raise ValueError("bad image block")
        self.xy = (x, y)
        raw = np.frombuffer(data, np.uint8, 2 * w * h, pos + 12).reshape(h, 2 * w)
        if self.bpp == 4:
            self.pix = np.stack([raw & 15, raw >> 4], 2).reshape(h, 4 * w)
        elif self.bpp == 8:
            self.pix = raw
        elif self.bpp == 16:
            self.pix = raw.view("<u2")
        else:
            raise ValueError("24-bit TIM")
        self.size = pos + size

    def rgb(self, row: int = 0) -> np.ndarray:
        """h x w x 3 uint8 with CLUT row `row` (ignored for 16-bit)."""
        c = self.pix if self.clut is None else self.clut[row][np.minimum(self.pix, self.clut.shape[1] - 1)]
        if self.clut is None and self.bpp != 16:
            return np.repeat((self.pix * (255 // (2 ** self.bpp - 1)))[..., None], 3, 2).astype(np.uint8)
        c = c.astype(np.uint32)
        return np.stack([(c >> s & 31) * 255 // 31 for s in (0, 5, 10)], 2).astype(np.uint8)

    def sheet(self, rows: int = 4) -> np.ndarray:
        """The first `rows` CLUT rows that differ from each other, stacked."""
        if self.clut is None:
            return self.rgb()
        seen, out = [], []
        for r in range(self.clut.shape[0]):
            key = self.clut[r].tobytes()
            if key not in seen and len(out) < rows:
                seen.append(key)
                out.append(self.rgb(r))
        return np.concatenate(out, 0)


def write_png(path: Path, rgb: np.ndarray) -> None:
    h, w, _ = rgb.shape
    raw = b"".join(b"\0" + rgb[y].tobytes() for y in range(h))

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def unwrap(data: bytes) -> bytes:
    return slz.decompress(data) if slz.is_slz(data) else data


def images(data: bytes):
    """[(label, raw item bytes, Tim | None)] of a slot: itself, or its pack items."""
    try:
        return [("", data, Tim(unwrap(data)))]
    except Exception:
        pass
    out = []
    for n, it in enumerate(parse_pack(data) or []):
        raw = data[it.offset:it.offset + it.size]
        try:
            tim = Tim(unwrap(raw))
        except Exception:
            tim = None
        out.append((f"_{n:03d}_t{it.tag:x}", raw, tim))
    return out


def side_by_side(a: np.ndarray, b: np.ndarray, scale: int) -> np.ndarray:
    h = max(a.shape[0], b.shape[0])
    pad = [np.pad(x, ((0, h - x.shape[0]), (0, 0), (0, 0)), constant_values=40) for x in (a, b)]
    gap = np.full((h, 8, 3), (255, 0, 255), np.uint8)
    img = np.concatenate([pad[0], gap, pad[1]], 1)
    return np.repeat(np.repeat(img, scale, 0), scale, 1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--disc", type=int, default=1)
    ap.add_argument("--us", type=int, required=True, help="US slot")
    ap.add_argument("--jp", type=int, required=True, help="JP slot")
    ap.add_argument("--all", action="store_true", help="also write the images that are the same")
    ap.add_argument("--scale", type=int, default=1)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    us = images(_archive(_open(ROOT / DEFAULT_CUE[("us", args.disc)]))[0][args.us])
    jp = images(_archive(_open(ROOT / DEFAULT_CUE[("jp", args.disc)]))[0][args.jp])
    args.out.mkdir(parents=True, exist_ok=True)
    if len(us) != len(jp):
        print(f"item counts differ: US {len(us)}, JP {len(jp)}")
    for (label, ru, tu), (_, rj, tj) in zip(us, jp):
        same = ru == rj
        if tu is None or tj is None:
            if not same:
                print(f"{label or 'slot'}: differs, not a TIM (US {len(ru)} B, JP {len(rj)} B)")
            continue
        if same and not args.all:
            continue
        name = args.out / f"d{args.disc}_us{args.us}_jp{args.jp}{label}.png"
        write_png(name, side_by_side(tu.sheet(), tj.sheet(), args.scale))
        print(f"{name.relative_to(ROOT) if name.is_absolute() else name}: {'same' if same else 'DIFFERS'} "
              f"US {tu.bpp}bpp {tu.pix.shape[1]}x{tu.pix.shape[0]} at {tu.xy}, "
              f"JP {tj.bpp}bpp {tj.pix.shape[1]}x{tj.pix.shape[0]} at {tj.xy}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
