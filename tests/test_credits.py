"""Ending credits with the JP cast (vpundub.credits): script codes, the layout simulator, the strip codec,
and (with the US disc 2 image) the layout D pack."""
from __future__ import annotations

import hashlib
import struct
import sys
import unittest
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vpundub.credits import image as I  # noqa: E402
from vpundub.credits import script as S  # noqa: E402


class TestCodes(unittest.TestCase):
    def test_op_bytes(self):
        self.assertEqual(S.op(S.KEY, 0x14), bytes.fromhex("828014"))
        self.assertEqual(S.op(S.RIGHT, 304), bytes.fromhex("87803001"))
        self.assertEqual(S.op(S.LEFT, 320), bytes.fromhex("86804001"))
        self.assertEqual(S.op(S.GAP, 10), bytes.fromhex("85800a"))
        self.assertEqual(S.op(S.BREAK), bytes.fromhex("8080"))
        self.assertEqual(S.op(S.YOFF, -6), bytes.fromhex("8880faff"))      # as US entry 0x7B

    def test_unsafe_yoff_rejected(self):
        for v in (1, -1000):            # 01 00: the line measure would stop at the 00
            with self.assertRaises(ValueError):
                S.op(S.YOFF, v)

    def test_strip_index(self):
        self.assertEqual(S.strip(0x14), b"\x14")
        self.assertEqual(S.strip(148), bytes.fromhex("9401"))             # as US entry 0x101
        with self.assertRaises(ValueError):
            S.strip(0)

    def test_assemble_parse(self):
        ents = [(0x64, b"\x01\x00"), (0x65, S.op(S.GAP, 3) + b"\x00")]
        d = S.assemble(b"\x00", ents)
        self.assertEqual(struct.unpack_from("<I", d)[0], 4 + 16)
        self.assertEqual(S.parse(d), (b"\x00", ents))
        with self.assertRaises(ValueError):
            S.assemble(b"\x00", ents[::-1])


SIZES = {(0x14, 1): (100, 20), (0x14, 2): (40, 20), (0x18, 1): (120, 24), (0x18, 2): (60, 22)}
size = lambda k, i: SIZES[(k, i)]


class TestLayout(unittest.TestCase):
    def test_staff_line(self):
        # role right-aligned at 304 (20 px), name at 320 (24 px): one 28 px line
        e = S.op(S.KEY, 0x14) + S.op(S.RIGHT, 304) + b"\x01" + S.op(S.LEFT, 320) + S.op(S.KEY, 0x18) + b"\x01\x00"
        draws, tops, total = S.layout([(1, e)], size)
        self.assertEqual(draws, [(1, 204, 4, 0x14, 1), (1, 320, 2, 0x18, 1)])
        self.assertEqual(total, 0xF0 + 28)

    def test_centred_run_and_gap(self):
        e = S.op(S.KEY, 0x14) + b"\x01\x02" + S.op(S.GAP, 3) + b"\x00"
        draws, _, total = S.layout([(1, e)], size)
        self.assertEqual([d[1] for d in draws], [250, 350])               # (640 - 140) / 2, then + 100
        self.assertEqual(total, 0xF0 + 24 + 2 * 20 + 24)                  # line, gap, empty line (key 0x14: 24)

    def test_key_carries_into_next_entry(self):
        a = S.op(S.KEY, 0x18) + b"\x01\x00"
        b = S.op(S.KEY, 0x14) + b"\x01\x00"                               # 20 px strip, line still 28 (carry)
        _, tops, total = S.layout([(1, a), (2, b)], size)
        self.assertEqual(tops, [0, 28])
        self.assertEqual(total, 0xF0 + 56)
        c = S.op(S.KEY, 0x18) + b"\x01" + S.op(S.KEY, 4) + S.op(S.BREAK) + b"\x00"   # 8 px empty line
        _, tops, _ = S.layout([(1, c), (2, b)], size)
        self.assertEqual(tops, [0, 36])

    def test_22px_strip_bottom_aligned_with_20px(self):
        e = S.op(S.KEY, 0x14) + b"\x02" + S.op(S.KEY, 0x18) + b"\x02\x00"
        draws, _, _ = S.layout([(1, e)], size)
        (_, _, y20, _, _), (_, _, y22, _, _) = draws
        self.assertEqual(y20 + 20, y22 + 22)


class TestImage(unittest.TestCase):
    def test_codec(self):
        im = (np.arange(6 * 8).reshape(6, 8) % 16 * 17).astype(np.uint8)
        d = I.encode(im)
        self.assertEqual(d[:4], struct.pack("<HH", 8, 6))
        self.assertTrue((I.decode(d) == im).all())

    def test_padding_side(self):
        im = np.full((2, 5), 255, np.uint8)
        self.assertTrue((I.decode(I.encode(im, "left"))[:, :3] == 0).all())
        self.assertTrue((I.decode(I.encode(im))[:, 5:] == 0).all())
        self.assertEqual(I.decode(I.encode(im)).shape, (2, 8))

    def test_resize_matches_pillow(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")
        rng = np.random.default_rng(1)
        im = (rng.integers(0, 16, (24, 131)) * 17).astype(np.uint8)
        ref = np.asarray(Image.fromarray(im).resize((120, 22), Image.LANCZOS))
        self.assertTrue((I.resize(im, 120, 22) == ref).all())


US2 = ROOT / "roms/us/Valkyrie Profile (USA) (Disc 2)/Valkyrie Profile (USA) (Disc 2).cue"


@lru_cache(None)
def us_pack() -> bytes:
    from vpundub.build import _archive, _open
    return _archive(_open(US2))[0][4795]


@unittest.skipUnless(US2.exists(), "US disc 2 image not available")
class TestUSRoll(unittest.TestCase):
    def test_us_script_roundtrip_and_height(self):
        from vpundub.credits import layout as L
        d = L._script(us_pack())
        lead, ents = S.parse(d)
        self.assertEqual(S.assemble(lead, ents), d)
        self.assertEqual((len(ents), ents[0][0], ents[-1][0]), (165, 0x64, 0x108))
        tabs = L.strip_tables(us_pack())
        self.assertEqual([len(tabs[k]) - 1 for k in (0x10, 0x14, 0x18)], [1, 66, 152])
        total = S.layout(ents, lambda k, i: tabs[k if k in tabs else 0x10][i].shape[::-1])[2]
        self.assertEqual(total, 8404)


@unittest.skipUnless(US2.exists(), "US disc 2 image not available")
class TestLayoutD(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from vpundub.credits import layout as L
        cls.L = L
        cls.out, cls.info = L.patch_pack(us_pack())

    def test_pinned(self):
        # change deliberately: a new layout must be looked at (python3 -m credits.preview) before re-pinning
        self.assertEqual(hashlib.sha1(self.out).hexdigest(), "53d93a9663225384b5f9f1f4e4678ff42fe8f9de")
        self.assertEqual(self.info["entries"], 175)
        self.assertEqual((self.info["strips20"], self.info["strips24"]), (90, 186))
        self.assertEqual(self.info["columns"], (175, 191, 394))

    def test_pack_shape(self):
        from vpundub.assets.voice import parse_pack
        n, data = struct.unpack_from("<II", self.out)     # word 1 = item data offset (func_80030250)
        self.assertEqual(data, 8 + 8 * n)
        u, a = parse_pack(us_pack()), parse_pack(self.out)
        self.assertEqual([i.tag for i in a[:len(u)]], [i.tag for i in u])
        self.assertTrue(all(i.tag in (0x14, 0x15) for i in a[len(u):]))
        for x, y in zip(u, a):                    # code, CLUT and the voice clip untouched
            if x.tag not in (4, 0x14, 0x15):
                self.assertEqual(us_pack()[x.offset:x.offset + x.size], self.out[y.offset:y.offset + y.size])
        self.assertLessEqual(-(-len(self.out) // 2048), self.L.MAX_SECTORS)

    def test_roll(self):
        L = self.L
        tabs = L.strip_tables(self.out)
        self.assertTrue(all(len(t) - 1 <= L.MAX_STRIPS for t in tabs.values()))
        lead, ents = S.parse(L._script(self.out))
        draws, tops, total = S.layout(ents, lambda k, i: tabs[k if k in tabs else 0x10][i].shape[::-1])
        self.assertEqual(total, 9578)
        for _, x, y, k, i in draws:               # everything on screen, strips all exist
            h, w = tabs[k][i].shape
            self.assertTrue(0 <= x and x + w <= 640, (x, w, k, i))
        # cast: 28 character lines, each with a 20 px name bottom-aligned with a 22 px JP name
        cast = [d for d in draws if 0x65 <= d[0] <= 0x6F]
        lines = {}
        for eid, x, y, k, i in cast:
            lines.setdefault((eid, y + tabs[k][i].shape[0]), []).append((k, tabs[k][i].shape[0]))
        self.assertEqual(len(lines), 28)
        self.assertTrue(all(sorted(h for _, h in v)[0] == 20 and 22 in [h for _, h in v] for v in lines.values()))

    def test_no_stale_vram_draw(self):
        from vpundub.credits.vram import stale
        self.assertEqual(stale(us_pack())[0], {})
        self.assertEqual(stale(self.out)[0], {})

    def test_shared_strip_far_down_is_stale(self):
        """The first build shared one "Urara Takano" strip between Jayle (entry 0x66) and the Iseria
        Queen (0x6F): the game drew "Lokia Takano". The simulator must flag that."""
        from vpundub.credits.vram import stale
        from vpundub.assets.voice import parse_pack
        L = self.L
        tabs = L.strip_tables(self.out)
        lead, ents = S.parse(L._script(self.out))
        draws = S.layout(ents, lambda k, i: tabs[k if k in tabs else 0x10][i].shape[::-1])[0]
        jayle = [d for d in draws if d[0] == 0x66 and d[3] == 0x18][2][4]    # Freya: EN, JP; Jayle: JP
        iseria = [d for d in draws if d[0] == 0x6F and d[3] == 0x18][-1][4]
        ents = [(e, b.replace(S.strip(iseria), S.strip(jayle)) if e == 0x6F else b) for e, b in ents]
        script = L._pad4(L.slz.compress(S.assemble(lead, ents)))
        items = parse_pack(self.out)
        hdr = bytearray(self.out[:8]); data = []
        for it in items:
            d = script if it.tag == 4 else self.out[it.offset:it.offset + it.size]
            hdr += struct.pack("<II", it.tag, len(d)); data.append(d)
        bad = stale(bytes(hdr) + b"".join(data))[0]
        self.assertEqual([k for k in bad], [(0x6F, 0x18, jayle)])

    def test_verify_slot(self):
        L = self.L
        L.verify_slot(us_pack(), self.out, frozenset({227}))
        bad = bytearray(self.out)
        bad[-10] ^= 0x11
        with self.assertRaises(L.CreditsError):
            L.verify_slot(us_pack(), bytes(bad), frozenset({227}))

    def test_jp_voice_item_kept(self):
        """The build patches the pack after the JP clip went in: item 227 stays whatever it was."""
        from vpundub.assets.voice import parse_pack
        u = us_pack()
        items = parse_pack(u)
        clip = b"\x12" * 64
        hdr = bytearray(u[:8]); payload = []
        for j, it in enumerate(items):
            d = clip if j == 227 else u[it.offset:it.offset + it.size]
            hdr += struct.pack("<II", it.tag, len(d)); payload.append(d)
        src = bytes(hdr) + b"".join(payload)
        out, _ = self.L.patch_pack(src)
        it = parse_pack(out)[227]
        self.assertEqual(out[it.offset:it.offset + it.size], clip)
        self.L.verify_slot(u, out, frozenset({227}))


if __name__ == "__main__":
    unittest.main()
