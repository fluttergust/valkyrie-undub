#!/usr/bin/env python3
"""Draw a battle character's animations from its battle pack, US and JP side by side, to find sprite differences.

    PYTHONPATH=src python3 tools/battle_sprites.py --us 1521 --out build/badrach_gfx          # Badrach
    PYTHONPATH=src python3 tools/battle_sprites.py --us 1521 --anim 70,71,105,110,111 --out build/badrach_gfx

Battle character pack (found on Badrach's, US 1521 / JP 1644 = US + 123; TECHNICAL "Battle character sprites"):
  item tag 0x100110  TIM, 4bpp 256x256 with 16 CLUT rows: the main sprite page
  item tag 0x400     animation table: u32 (size - 2), u16 0, u16 count, then count x (u32 offset, u32 info:
                     id << 24 | ... | frame count); an animation is a run of frame records
  item tag 0x100500  extra sprite sheets (SLZ): u16 0, u16 count, count x u32 offset, then raw 4bpp sprites
Frame record: u8 length, u8 0, u8 parts, u8 duration (frames), 16 more header bytes, then the parts, then 6
bytes (hit box). Part: u16 flags, u16 clut (row << 8), u16 source, u16 size (h << 8 | w), then
  flags & 8:  four corners (x, y) (a quad, e.g. the shadow)   else  x, y, u16 size again
  flags & 0x2000: source = byte offset into an extra sheet, the sprite packed w x h at 4bpp (the sheet: see
                  Character.sheet_of)
  else:           source = v << 8 | u in the main page
Read only; writes PNG files under --out.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from vpundub.archive import slz  # noqa: E402
from vpundub.assets.voice import parse_pack  # noqa: E402
from vpundub.build import DEFAULT_CUE, _archive, _open  # noqa: E402
from timview import Tim  # noqa: E402

JP_OFFSET = 123          # battle character packs: JP slot = US slot + 123
TAG_PAGE, TAG_ANIM, TAG_SHEETS = 0x100110, 0x400, 0x100500


def items(pack: bytes) -> dict[int, bytes]:
    out = {}
    for it in parse_pack(pack):
        d = pack[it.offset:it.offset + it.size]
        out.setdefault(it.tag, slz.decompress(d) if slz.is_slz(d) else d)
    return out


def sheets(data: bytes) -> list[bytes]:
    n = struct.unpack_from("<I", data, 0)[0] >> 16
    offs = list(struct.unpack_from(f"<{n}I", data, 4)) + [len(data)]
    return [data[offs[i]:offs[i + 1]] for i in range(n)]


def animations(data: bytes) -> dict[int, list[bytes]]:
    """{animation id: [frame record, ...]}."""
    n = struct.unpack_from("<I", data, 4)[0] >> 16
    ents = [struct.unpack_from("<II", data, 8 + 8 * i) for i in range(n)]
    out = {}
    for i, (off, info) in enumerate(ents):
        end = ents[i + 1][0] if i + 1 < n else len(data)
        recs, o = [], off
        while o < end and data[o]:
            recs.append(data[o:o + data[o]])
            o += data[o]
        out[info >> 24] = recs
    return out


def parts(rec: bytes) -> list[dict]:
    out, p = [], 0x14
    for _ in range(rec[2]):
        fl, clut, src, size = struct.unpack_from("<4H", rec, p)
        h, w = size >> 8, size & 0xFF
        if fl & 8:
            pts = struct.unpack_from("<8h", rec, p + 8)
            xs, ys = pts[0::2], pts[1::2]
            x, y, p = min(xs), min(ys), p + 24
            dw, dh = max(xs) - x, max(ys) - y
        else:
            x, y = struct.unpack_from("<2h", rec, p + 8)
            dw, dh, p = w, h, p + 14
        out.append(dict(flags=fl, clut=clut >> 8, src=src, w=w, h=h, x=x, y=y, dw=dw, dh=dh))
    return out


def unpack4(raw: bytes, w: int, h: int) -> np.ndarray:
    a = np.frombuffer(raw[:(w * h + 1) // 2].ljust((w * h + 1) // 2, b"\0"), np.uint8)
    px = np.empty(a.size * 2, np.uint8)
    px[0::2], px[1::2] = a & 15, a >> 4
    return px[:w * h].reshape(h, w)


def coherence(idx: np.ndarray) -> float:
    """Share of pixels equal to the one below: high for a real sprite, low for a wrong offset or stride."""
    return float(np.mean(idx[1:] == idx[:-1])) if idx.shape[0] > 1 else 0.0


def colours(clut_row: np.ndarray) -> np.ndarray:
    c = clut_row.astype(np.uint32)
    rgb = np.stack([(c & 31) << 3, ((c >> 5) & 31) << 3, ((c >> 10) & 31) << 3], -1).astype(np.uint8)
    alpha = np.where(c == 0, 0, 255).astype(np.uint8)
    return np.concatenate([rgb, alpha[:, None]], -1)


class Character:
    def __init__(self, pack: bytes):
        it = items(pack)
        self.page = Tim(it[TAG_PAGE])
        self.sheets = sheets(it[TAG_SHEETS])
        self.anims = animations(it[TAG_ANIM])

    def sprite(self, p: dict) -> np.ndarray | None:
        w, h = p["w"], p["h"]
        if not w or not h:
            return None
        if p["flags"] & 0x2000:
            k = self.sheet_of(p)
            if k is None:
                return None
            idx = unpack4(self.sheets[k][p["src"]:], w, h)
        else:
            u, v = p["src"] & 0xFF, p["src"] >> 8
            idx = self.page.pix[v:v + h, u:u + w]
            if idx.shape != (h, w):
                return None
        clut = self.page.clut[min(p["clut"], len(self.page.clut) - 1)]
        return colours(clut)[idx]

    def sheet_of(self, p: dict) -> int | None:
        """Sheet holding a 0x2000 part. The flag bits (flags >> 8) & 3 name a sheet *slot*, not always the
        pack's sheet (JP animation 70 uses slot 0 for sheet 2), so pick the sheet in which the w x h sprite
        at that offset decodes most coherently (rows alike), trying the named one first."""
        w, h, src = p["w"], p["h"], p["src"]
        best, score = None, 0.0
        named = (p["flags"] >> 8) & 3
        for k in [named] + [i for i in range(len(self.sheets)) if i != named]:
            if k >= len(self.sheets) or src + (w * h + 1) // 2 > len(self.sheets[k]):
                continue
            s = coherence(unpack4(self.sheets[k][src:], w, h))
            if s > score + 0.02:
                best, score = k, s
        return best if score >= 0.55 else None

    def frame(self, rec: bytes, size: int = 160) -> Image.Image:
        img = Image.new("RGBA", (size, size), (40, 44, 52, 255))
        ox, oy = size // 2, size - 12
        for p in reversed(parts(rec)):              # first part on top
            s = self.sprite(p)
            if s is None:
                continue
            im = Image.fromarray(s, "RGBA")
            if p["flags"] & 8 and p["dw"] and p["dh"]:
                im = im.resize((abs(p["dw"]), abs(p["dh"])), Image.NEAREST)
            img.alpha_composite(im, (max(0, ox + p["x"]), max(0, oy + p["y"])))
        return img


def strip(ch: Character | None, aid: int, label: str, size: int = 112, scale: int = 1) -> Image.Image:
    recs = ch.anims.get(aid, []) if ch else []
    cell = size * scale
    img = Image.new("RGB", (max(1, len(recs)) * cell, cell + 16), (20, 20, 20))
    d = ImageDraw.Draw(img)
    for i, rec in enumerate(recs):
        f = ch.frame(rec, size).convert("RGB").resize((cell, cell), Image.NEAREST)
        img.paste(f, (i * cell, 16))
        d.text((i * cell + 3, 2), f"{i} ({rec[3]}f)", fill=(200, 200, 200))
    if not recs:
        d.text((4, 2), f"{label}: no animation {aid}", fill=(255, 120, 120))
    else:
        d.text((img.width - 60, 2), label, fill=(255, 220, 0))
    return img


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--disc", type=int, default=1)
    ap.add_argument("--us", type=int, required=True, help="US battle pack slot (JP = US + 123)")
    ap.add_argument("--jp", type=int, help="JP slot (default US + 123)")
    ap.add_argument("--anim", help="comma list of animation ids (default: all)")
    ap.add_argument("--differ", action="store_true", help="only animations whose frame records differ")
    ap.add_argument("--scale", type=int, default=2, help="pixel zoom (default 2)")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    us, _ = _archive(_open(DEFAULT_CUE[("us", a.disc)]))
    jp, _ = _archive(_open(DEFAULT_CUE[("jp", a.disc)]))
    U, J = Character(us[a.us]), Character(jp[a.jp or a.us + JP_OFFSET])
    ids = sorted(set(U.anims) | set(J.anims))
    if a.anim:
        ids = [int(x) for x in a.anim.split(",")]
    a.out.mkdir(parents=True, exist_ok=True)
    for aid in ids:
        same = U.anims.get(aid) == J.anims.get(aid) and aid in U.anims
        if a.differ and same:
            continue
        su, sj = (strip(U if aid in U.anims else None, aid, "US", scale=a.scale),
                  strip(J if aid in J.anims else None, aid, "JP", scale=a.scale))
        img = Image.new("RGB", (max(su.width, sj.width), su.height + sj.height), (0, 0, 0))
        img.paste(su, (0, 0))
        img.paste(sj, (0, su.height))
        path = a.out / f"anim_{aid:03d}.png"
        img.save(path)
        print(f"{aid:3d} US {len(U.anims.get(aid, [])):2d} frames, JP {len(J.anims.get(aid, [])):2d}"
              f"{'  same' if same else '  DIFFERS'} -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
