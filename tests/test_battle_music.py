"""Tests for the battle-end music stop (battle engine slot 1490, battle-end task func_8006bd44 case 2;
src/vpundub/codepatch.py BATTLE_MUSIC_PATCHES, src/vpundub/asm/battle_music_stop.s;
TECHNICAL.md "Battle-end music race").

    PYTHONPATH=src python3 -m unittest tests.test_battle_music -v

The in-game check (turbo hang scenario sg_bow_alone_r43_h1_t1 of tools/emu/pwsfreeze.py, and the
slowed sequencer runs) needs the emulator, so it is not a unit test.
"""
from __future__ import annotations

import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from test_disc import need  # noqa: E402
from vpundub.archive import slz  # noqa: E402
from vpundub.build import DEFAULT_CUE, _archive, _open  # noqa: E402
from vpundub.codepatch import (BATTLE_BASE, BATTLE_MUSIC_PATCHES, BATTLE_SLOT, SLOT_PATCHES,  # noqa: E402
                               apply_slot_patches, patched_slot_data, slot_patches)

END = 0x8006C24C                      # func_8006bd44 epilogue (frame end)


def words(b: bytes) -> list[int]:
    return list(struct.unpack(f"<{len(b) // 4}I", b))


def jal(t: int) -> int:
    return 0x0C000000 | (t >> 2 & 0x3FFFFFF)


def branch_target(pc: int, w: int) -> int:
    off = w & 0xFFFF
    return pc + 4 + ((off - 0x10000 if off & 0x8000 else off) << 2)


class TestBattleMusicPatch(unittest.TestCase):
    def test_layout(self):
        (p,) = BATTLE_MUSIC_PATCHES
        self.assertIn(p, SLOT_PATCHES)
        self.assertEqual(p.slot, BATTLE_SLOT)
        self.assertEqual((p.addr, p.addr + len(p.old)), (0x8006C0DC, 0x8006C194))
        self.assertEqual(len(p.new), len(p.old))
        self.assertEqual(p.offset, p.addr - BATTLE_BASE)

    def test_calls(self):
        # the original calls, in order, with the stop sequence between the tempo reset and the loads
        (p,) = BATTLE_MUSIC_PATCHES
        calls = lambda w: [x for x in words(w) if x >> 26 == 3]
        old, new = calls(p.old), calls(p.new)
        stop = [jal(0x80024B70), jal(0x80018394), jal(0x8001D720), jal(0x80024B60)]  # Disable, stop, key off, Enable
        self.assertEqual(new, old[:2] + stop + old[2:])
        self.assertEqual(old, [jal(0x80018F70), jal(0x8001A8C8), jal(0x80012220), jal(0x80019060),
                               jal(0x800122C0)])

    def test_exits(self):
        # every branch either skips to the busy test or leaves for the frame end, and the case ends there
        (p,) = BATTLE_MUSIC_PATCHES
        w = words(p.new)
        targets = [branch_target(p.addr + 4 * i, x) for i, x in enumerate(w) if x >> 26 in (4, 5, 6, 7)]
        self.assertEqual(targets, [0x8006C0F8, END, END])
        self.assertEqual([x for x in w if x >> 26 == 2], [0x08000000 | END >> 2 & 0x3FFFFFF])
        self.assertEqual(w[-1], 0)

    def test_next_case(self):
        (p,) = BATTLE_MUSIC_PATCHES
        w = words(p.new)
        self.assertIn(0xA2230006, w)                     # sb $v1, 6($s1) with $v1 = 0x19
        self.assertEqual(w[w.index(0xA2230006) - 1], 0x24030019)

    @unittest.skipIf(shutil.which("llvm-mc") is None or shutil.which("llvm-objcopy") is None,
                     "llvm-mc / llvm-objcopy not installed")
    def test_asm_source_matches(self):
        src = ROOT / "src/vpundub/asm/battle_music_stop.s"
        with tempfile.TemporaryDirectory() as d:
            obj, binf = Path(d) / "t.o", Path(d) / "t.bin"
            subprocess.run(["llvm-mc", "-triple=mipsel", "-mcpu=mips1", "-filetype=obj", str(src), "-o", str(obj)],
                           check=True)
            subprocess.run(["llvm-objcopy", "-O", "binary", "-j", ".text", str(obj), str(binf)], check=True)
            self.assertEqual(binf.read_bytes(), BATTLE_MUSIC_PATCHES[0].new)

    @need("us1")
    @need("us2")
    def test_battle_engine_on_us_discs(self):
        ps = slot_patches()[BATTLE_SLOT]
        (p,) = BATTLE_MUSIC_PATCHES
        for d in (1, 2):
            arc, _ = _archive(_open(DEFAULT_CUE[("us", d)]))
            old = slz.decompress(arc[BATTLE_SLOT])
            self.assertEqual(old[p.offset:p.offset + len(p.old)], p.old)
            new = apply_slot_patches(lambda s: arc[s], {}, ps)
            want = patched_slot_data(arc[BATTLE_SLOT], ps)
            self.assertEqual(slz.decompress(new[BATTLE_SLOT]), want)
            self.assertEqual(want[p.offset:p.offset + len(p.new)], p.new)
            self.assertLessEqual(len(new[BATTLE_SLOT]), len(arc[BATTLE_SLOT]) + (-len(arc[BATTLE_SLOT]) % 4))


if __name__ == "__main__":
    unittest.main()
