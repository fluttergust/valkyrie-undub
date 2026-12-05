"""layout (the battle runtime in dead code) and slzopt (the engine's encoder); ported from vpsub tests/test_layout.py.

    PYTHONPATH=src python3 -m unittest tests.test_layout -v
"""
import random
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from vpundub.archive import slz as vp  # noqa: E402
from vpundub.subtitles import battle as bt  # noqa: E402
from vpundub.subtitles import layout as L  # noqa: E402
from vpundub.subtitles import slzopt  # noqa: E402

# what bsub.c compiles to (disc 2, 2026-11-24): the sizes pack() has to place
SECS = [(".text.voice", 560), (".text.frame", 504), (".text.upload", 476), (".text.scan", 404), (".data.V", 400),
        (".text.mark", 364), (".text.raster", 348), (".text.start", 340), (".text.sprite", 336),
        (".rodata.names", 336), (".text.place", 300), (".rodata.sidbits", 292), (".text.build", 288),
        (".text.put", 284), (".exe.text", 268), (".text.begin", 268), (".data.list", 232), (".data.list1", 224),
        (".text.lookup", 212), (".text.send", 208), (".text.pick", 184), (".rodata.sidhead", 136),
        (".text.boxed", 116), (".text.dot", 96), (".text.play", 92), (".text.play_actor", 92), (".text.width", 92),
        (".text.grow", 76), (".text.node", 76), (".rodata.clut", 64), (".rodata.gwidth", 60), (".exe.rodata", 56),
        (".rodata.growtab", 60), (".rodata.piece", 48), (".exe.stub", 16), (".data.qclip", 8), (".data.qt", 8),
        (".data.qp", 8), (".data.budget", 4), (".data.link", 4), (".rodata.grows14", 48)] \
    + [(f".rodata.grows{k}", 64) for k in range(14)]


def decode(block: bytes) -> bytes:
    """SLZ type 1 (archive/slz.py): flag bits LSB first, 1 = literal, 0 = (distance, length - 3), distance 0 ends"""
    assert block[:4] == b"SLZ\x01"
    csize, usize = int.from_bytes(block[4:8], "little"), int.from_bytes(block[8:12], "little")
    src, out, pos = block[16:16 + csize], bytearray(), 0
    while True:
        flags = src[pos]
        pos += 1
        for bit in range(8):
            if flags >> bit & 1:
                out.append(src[pos])
                pos += 1
                continue
            dist, n = src[pos] | (src[pos + 1] & 15) << 8, (src[pos + 1] >> 4) + 3
            pos += 2
            if not dist:
                assert len(out) == usize and pos == csize
                return bytes(out)
            for _ in range(n):
                out.append(out[-dist])


class TestLayout(unittest.TestCase):
    def test_regions_are_apart_and_inside(self):
        regs = sorted((a, n) for _, a, n in L.regions())
        for (a, n), (b, _) in zip(regs, regs[1:]):
            assert a % 4 == 0 and n % 4 == 0 and a + n <= b
        assert all(0x80010000 <= a and a + n <= 0x8002F800 for a, n in L.EXE)
        assert all(L.ENGINE_BASE <= a and a + n <= L.ENGINE_BASE + 336596 for a, n in L.ENGINE)
        assert not any(a <= 0x800236C0 < a + n for a, n in L.EXE)           # the options block (options.py) stays
        assert not any(a <= L.VSYNC < a + n for a, n in L.EXE)

    def test_pack_places_everything_once(self):
        placed = L.pack(SECS)
        size = dict(SECS)
        names = [s for v in placed.values() for s in v]
        assert sorted(names) == sorted(size)
        kind = {a: (k, n) for k, a, n in L.regions()}
        for a, v in placed.items():
            k, n = kind[a]
            assert sum(size[s] for s in v) <= n - (4 if k == "eng" else 0)      # the sentinel word
            assert k == "exe" or not any(s.startswith(".exe") for s in v)       # the hook: where it is always there
        assert L.pack(list(reversed(SECS))) == placed                           # the same whatever the order

    def test_pack_refuses_what_does_not_fit(self):
        with self.assertRaises(L.LayoutError):
            L.pack(SECS + [(".text.big", 1200)])
        with self.assertRaises(L.LayoutError):
            L.pack([(".exe.text", 900)])

    def test_script_and_header(self):
        placed = L.pack(SECS)
        text = L.script(placed)
        for i, (a, _) in enumerate(L.ENGINE):
            assert f"LONG({L.SENT_MAGIC + i:#x})" in text or not placed[a]
        assert f"vsync_body = {L.VSYNC + 8:#x};" in text and text.count("*(.text.voice)") == 1
        head = L.header()
        assert head.count("(const u32 *)") == len(L.ENGINE) and all(f"{r:#x}u" in head for r in L.FLIPS)

    def test_flips_are_the_hooked_sites(self):
        M = bt
        # the `jal VSync` of: the engine; the Great Magic overlay (item 1 of 13 packs, 0x80088000); the battle overlay
        # of slot 1491 and the results screens 1989, 1990 (two loops), 1991 (all loaded at 0x80099800)
        sites = [0x8005FE4C, 0x80088A88, 0x8009CA08, 0x8009A5E8, 0x80099E50, 0x8009C0BC, 0x80099CC4]
        assert sorted(L.FLIPS) == sorted(s + 8 for s in sites)                  # jal, delay slot, then the return
        assert not {fn for fn, _ in M.SITES.values()} - {"play", "play_actor"}  # no flip is patched in a module

    def test_not_mips1(self):
        ok = struct.pack("<4I", 0x0041001B, 0x00000810, 0x27BDFFC8, 0x0C008E54)     # divu, mfhi, addiu, jal
        assert L.not_mips1(ok) == []
        teq = 0x002001F4                                                            # teq at, zero, 7
        assert L.not_mips1(ok + struct.pack("<3I", teq, 0x0041100A, 0x70410002)) == [
            (16, teq), (20, 0x0041100A), (24, 0x70410002)]                          # movz, mul

    def test_digest_covers_the_regions(self):
        img = bytearray(range(256)) * 16
        regs = [(0x1010, 16), (0x1100, 8)]
        d = L.digest(bytes(img), 0x1000, regs)
        img[0x20] ^= 1
        assert L.digest(bytes(img), 0x1000, regs) == d
        img[0x104] ^= 1
        assert L.digest(bytes(img), 0x1000, regs) != d

    def test_slzopt_round_trip(self):
        for seed in (1, 2, 3):
            rnd = random.Random(seed)
            words = [bytes(rnd.randrange(256) for _ in range(rnd.randrange(1, 9))) for _ in range(40)]
            data = b"".join(rnd.choice(words) for _ in range(3000)) + bytes(700) + bytes(rnd.randrange(256) for _ in range(300))
            assert decode(slzopt.compress(data)) == data

    def test_slzopt_edges(self):
        for data in (b"", b"a", b"ab", b"abc", b"aaaa", bytes(5000), bytes(range(256)) * 20):
            assert decode(slzopt.compress(data)) == data
        assert len(slzopt.compress(bytes(5000))) < 16 + 5000 // 8             # copies of 18 bytes: 17 bits each

    def test_slzopt_beats_greedy(self):
        rnd = random.Random(7)
        words = [bytes(rnd.randrange(256) for _ in range(rnd.randrange(2, 12))) for _ in range(60)]
        data = b"".join(rnd.choice(words) for _ in range(4000))
        best = slzopt.compress(data)
        assert vp.decompress(best) == data and len(best) <= len(vp.compress(data, 1))

    def test_state_is_outside_the_code_regions(self):
        lo, hi = L.STATE_ROOM
        assert lo <= L.STATE and L.STATE % 4 == 0 and L.STATE_V == L.STATE + 8
        assert hi - L.STATE >= 1024                                     # struct state: about 0.9 KB
        assert L.STATE >= L.MUSIC_END                                   # the longest song runs past the heap's end
        for a, n in L.EXE + L.ENGINE:
            assert a + n <= lo                                               # nothing written next to the code
        assert f"#define STATE {L.STATE:#x}u" in L.header()


if __name__ == "__main__":
    unittest.main()
