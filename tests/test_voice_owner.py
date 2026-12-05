"""Tests for the voice task owner check (battle engine slot 1490, task func_80052a78 end;
src/vpundub/codepatch.py VOICE_OWNER_PATCHES, src/vpundub/asm/voice_owner_check.s;
TECHNICAL.md "Voice task owner pointer").

    PYTHONPATH=src python3 -m unittest tests.test_voice_owner -v

The in-game check (play test gm_gandar_shadowservant: back at the command menu at about the
US time) needs the emulator, so it is not a unit test.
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
from vpundub.codepatch import (BATTLE_BASE, BATTLE_SLOT, SLOT_PATCHES, VOICE_OWNER_PATCHES,  # noqa: E402
                               patched_slot_data, slot_patches)

ADDR = 0x80052DC0


def words(b: bytes) -> list[int]:
    return list(struct.unpack(f"<{len(b) // 4}I", b))


def branch_target(pc: int, w: int) -> int:
    off = w & 0xFFFF
    off -= 0x10000 if off & 0x8000 else 0
    return pc + 4 + 4 * off


class TestVoiceOwnerPatch(unittest.TestCase):
    def test_layout(self):
        (p,) = VOICE_OWNER_PATCHES
        self.assertIn(p, SLOT_PATCHES)
        self.assertEqual((p.slot, p.addr, p.offset), (BATTLE_SLOT, ADDR, ADDR - BATTLE_BASE))
        self.assertEqual(len(p.old), 0x80052E08 - ADDR)
        self.assertEqual(len(p.new), len(p.old))

    def test_branches(self):
        # the original's exits (0x80052e30 next line, 0x80052e08 task end) and nothing else;
        # no branch in a delay slot; no calls
        (p,) = VOICE_OWNER_PATCHES
        w = words(p.new)
        targets = []
        for i, x in enumerate(w):
            op = x >> 26
            self.assertNotEqual(op, 3)                      # jal
            if op in (4, 5, 6, 7):                          # beq bne blez bgtz
                self.assertNotIn(w[i + 1] >> 26, (2, 3, 4, 5, 6, 7))
                targets.append(branch_target(ADDR + 4 * i, x))
        self.assertEqual(targets, [ADDR + 0x30, 0x80052E30, 0x80052E08, 0x80052E08])

    def test_load_delay(self):
        # R3000: the instruction executed right after a load must not read the loaded register,
        # on every path (fall-through and, for a load in a delay slot, the branch target)
        (p,) = VOICE_OWNER_PATCHES
        w = words(p.new)

        def reads(x):
            op, rs, rt = x >> 26, (x >> 21) & 31, (x >> 16) & 31
            if op == 0:
                return {rs, rt} - {0}
            if op in (4, 5, 0x2B, 0x29, 0x28):              # beq bne sw sh sb: rs and rt
                return {rs, rt} - {0}
            return {rs} - {0}

        for i, x in enumerate(w):
            if x >> 26 not in (0x23, 0x21, 0x25, 0x20, 0x24):  # lw lh lhu lb lbu
                continue
            rt = (x >> 16) & 31
            nxt = [i + 1]
            if i and w[i - 1] >> 26 in (4, 5, 6, 7):        # in a delay slot: the target too
                t = (branch_target(ADDR + 4 * (i - 1), w[i - 1]) - ADDR) // 4
                nxt.append(t)
            for j in nxt:
                if j < len(w):
                    self.assertNotIn(rt, reads(w[j]), f"load at +{4 * i:#x} used at +{4 * j:#x}")

    def test_owner_store_guarded(self):
        # the only store to the owner ($5) +0x14 comes after the check owner->+0x14 == $s1
        (p,) = VOICE_OWNER_PATCHES
        w = words(p.new)
        self.assertEqual(w[-1], 0xACA00014)                 # sw $zero, 0x14($a1)
        self.assertIn(0x14710002, w)                        # bne $v1, $s1, +2
        self.assertEqual(sum(1 for x in w if x == 0xACA00014), 1)
        self.assertEqual(words(p.old).count(0xAE220014), 1)  # sw $v0, 0x14($s1) kept once
        self.assertEqual(w.count(0xAE220014), 1)

    @unittest.skipIf(shutil.which("llvm-mc") is None or shutil.which("llvm-objcopy") is None,
                     "llvm-mc / llvm-objcopy not installed")
    def test_asm_source_matches(self):
        src = ROOT / "src/vpundub/asm/voice_owner_check.s"
        with tempfile.TemporaryDirectory() as d:
            obj, binf = Path(d) / "t.o", Path(d) / "t.bin"
            subprocess.run(["llvm-mc", "-triple=mipsel", "-mcpu=mips1", "-filetype=obj", str(src), "-o", str(obj)],
                           check=True)
            subprocess.run(["llvm-objcopy", "-O", "binary", "-j", ".text", str(obj), str(binf)], check=True)
            self.assertEqual(binf.read_bytes(), VOICE_OWNER_PATCHES[0].new)

    @need("us1")
    @need("us2")
    def test_battle_engine_on_us_discs(self):
        ps = slot_patches()[BATTLE_SLOT]
        (p,) = VOICE_OWNER_PATCHES
        for d in (1, 2):
            arc, _ = _archive(_open(DEFAULT_CUE[("us", d)]))
            old = slz.decompress(arc[BATTLE_SLOT])
            self.assertEqual(old[p.offset:p.offset + len(p.old)], p.old)
            want = patched_slot_data(arc[BATTLE_SLOT], ps)
            self.assertEqual(want[p.offset:p.offset + len(p.new)], p.new)


if __name__ == "__main__":
    unittest.main()
