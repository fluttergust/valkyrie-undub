"""Twin battle slots: the US discs hold pairs of battle packs that differ only in a header id and a small
item (0x001600), sharing their voice items (1021 wraps slot 2100's clip). Only one of each pair is loaded by
the test movies (and slot 1390 by tests/play/gabriel_celeste.json), so the build must change both alike:
within each pair it must keep exactly the US difference. Needs the US ROMs and a build in build/out."""
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from vpundub import build  # noqa: E402

US = [ROOT / f"roms/us/Valkyrie Profile (USA) (Disc {d})/Valkyrie Profile (USA) (Disc {d}).cue" for d in (1, 2)]
OUT = [ROOT / f"build/out/Valkyrie Profile (USA) (Disc {d}) [Undub].cue" for d in (1, 2)]
PAIRS = [(1352, 1388), (1429, 1353), (1434, 1114), (1386, 1389)]   # untested slot, slot a movie loads
VOICE = 0x701800   # pack item tags 0x7018xx: the battle voices


def diff(x: bytes, y: bytes) -> dict:
    return {i: (x[i], y[i]) for i in range(min(len(x), len(y))) if x[i] != y[i]}


def items(b: bytes) -> dict:
    n = struct.unpack_from("<I", b)[0]
    off, out = 8 + 8 * n, {}
    for i in range(n):
        tag, size = struct.unpack_from("<II", b, 8 + 8 * i)
        out[tag] = b[off:off + size]
        off += size
    return out


@unittest.skipUnless(all(p.exists() for p in US + OUT), "US ROMs or build/out missing")
class TwinTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.arc = [(build._archive(build._open(u))[0], build._archive(build._open(o))[0]) for u, o in zip(US, OUT)]

    def test_pairs_keep_us_difference(self):
        for d, (us, out) in enumerate(self.arc, 1):
            for a, b in PAIRS:
                with self.subTest(disc=d, pair=(a, b)):
                    self.assertLess(len(diff(us[a], us[b])), 64)
                    self.assertEqual(len(out[a]), len(out[b]))
                    self.assertEqual(diff(out[a], out[b]), diff(us[a], us[b]))

    def test_loki_voices_shared(self):
        for d, (us, out) in enumerate(self.arc, 1):
            for arc in (us, out):
                x, y = items(arc[1432]), items(arc[1435])
                voices = [t for t in x if t & 0xFFFF00 == VOICE]
                with self.subTest(disc=d):
                    self.assertEqual(len(voices), 6)
                    self.assertEqual([x[t] for t in voices], [y[t] for t in voices])

    def test_1021_wraps_2100(self):
        for d, (us, out) in enumerate(self.arc, 1):
            for arc in (us, out):
                n, _, tag, size = struct.unpack_from("<IIII", arc[1021])
                with self.subTest(disc=d):
                    self.assertEqual((n, tag), (1, 0x3E7))
                    self.assertEqual(arc[1021][16:16 + size], arc[2100][:size])


if __name__ == "__main__":
    unittest.main()
