"""English text fixes (src/vpundub/textfix.py): "Nifleheim" -> "Niflheim".

    PYTHONPATH=src python3 -m unittest tests.test_textfix -v

The synthetic tests need no disc; the disc tests skip without the ROMs.
"""
from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from test_disc import need  # noqa: E402
from vpundub import textfix as T  # noqa: E402
from vpundub.archive import slz  # noqa: E402
from vpundub.assets.voice import parse_pack  # noqa: E402

ASCII = T.TextFix(0, "module", 0, b"Nifleheim", 2, space=ord(" "))


class TestSynthetic(unittest.TestCase):
    def test_lines_keep_length_and_glyph_count(self):
        x = b"\0Go to Nifleheim now\x80\x80next\0Nifleheim\0tail\0"
        y = T.fix_lines(x, ASCII)
        self.assertEqual(y, b"\0Go to Niflheim now \x80\x80next\0Niflheim \0tail\0")
        self.assertEqual(len(x), len(y))

    def test_offset_strings_pad_after_terminator(self):
        x = b"abc\0of Nifleheim!\0end\0"
        f = T.TextFix(0, "table", 0, b"Nifleheim", 1)
        y = T.fix_offset_strings(x, [0, 4, 18], f)
        self.assertEqual(y, b"abc\0of Niflheim!\0\0end\0")

    def test_count_is_checked(self):
        with self.assertRaises(T.TextFixError):
            T.fix_lines(b"Nifleheim\0", ASCII)

    def test_module_block_grows_into_zero_tail(self):
        text = b"x" * 200 + b"\0Queen of Nifleheim\0" * 2 + b"y" * 100
        blk = slz.compress(text, 1)
        head = struct.pack("<II", 1, 8)
        data = head + blk + bytes(64)
        out = T.fix_slot(data, ASCII)
        self.assertEqual(len(out), len(data))
        self.assertEqual(slz.decompress_block(out, 8)[0], text.replace(b"Nifleheim\0", b"Niflheim \0"))


class TestDiscs(unittest.TestCase):
    def _arc(self, disc):
        from vpundub.build import DEFAULT_CUE, _archive, _open
        return _archive(_open(ROOT / DEFAULT_CUE[("us", disc)]))[0]

    @need("us1")
    @need("us2")
    def test_all_twenty_places(self):
        for disc in (1, 2):
            us = self._arc(disc)
            out = T.fixed_slots(lambda s: us[s])
            self.assertEqual(sum(f.count for f in T.FIXES), 20)
            for f in T.FIXES:
                x, y = T.text_blocks(us[f.slot], f), T.text_blocks(out[f.slot], f)
                with self.subTest(disc=disc, slot=f.slot):
                    self.assertEqual(len(out[f.slot]), len(us[f.slot]))   # US slots have zero tails
                    self.assertEqual(len(x), len(y))
                    self.assertEqual(y.count(f.word), 0)
                    short = T._short(f.word)
                    self.assertEqual(y.count(short) - x.count(short), f.count)
                    if f.kind == "module":       # each line keeps its glyph count: changes end at a control byte
                        from collections import Counter
                        d = Counter(y)
                        d.subtract(Counter(x))
                        self.assertEqual({k: v for k, v in d.items() if v}, {f.space: f.count, f.word[4]: -f.count})
                        self.assertEqual(sum(b >= 0x80 or b == 0 for b in x), sum(b >= 0x80 or b == 0 for b in y))
                    else:                        # only the changed strings differ; one extra 0 each
                        self.assertEqual(y.count(b"\0") - x.count(b"\0"), f.count)
                    if f.kind != "module":
                        pack, pout = parse_pack(us[f.slot]), parse_pack(out[f.slot])
                        self.assertEqual([i.offset % 4 for i in pout], [0] * len(pout))
                        self.assertEqual([i.size % 4 for i in pout], [i.size % 4 for i in pack])
                        for i, (a, b) in enumerate(zip(pack, pout)):
                            if i != f.where:
                                self.assertEqual(us[f.slot][a.offset:a.offset + a.size],
                                                 out[f.slot][b.offset:b.offset + b.size])

    @need("us1")
    def test_niflheim_already_right_in_the_game(self):
        us = self._arc(1)
        f = next(f for f in T.FIXES if f.slot == 4807)
        self.assertEqual(T.text_blocks(us[4807], f).count(T._short(f.word)), 1)


if __name__ == "__main__":
    unittest.main()
