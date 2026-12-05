"""Tests for the dialogue window voice start retry (field engine slot 2292, window task
func_8004bf6c; src/vpundub/codepatch.py FIELD_VOICE_PATCHES, src/vpundub/asm/field_voice_retry.s;
TECHNICAL.md "Field voice start retry").

    PYTHONPATH=src python3 -m unittest tests.test_field_voice -v

The in-game check (Loki soft lock state, build/vptas/repro_1646509/state_1717500, with
`tools/emu/codeswap.py --add FIELD_VOICE_PATCHES`) needs the emulator, so it is not a unit test.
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
from vpundub.codepatch import (FIELD_BASE, FIELD_SLOT, FIELD_VOICE_PATCHES, SLOT_PATCHES,  # noqa: E402
                               apply_slot_patches, patched_slot_data, slot_patches)


def words(b: bytes) -> list[int]:
    return list(struct.unpack(f"<{len(b) // 4}I", b))


class TestFieldVoicePatch(unittest.TestCase):
    def test_layout(self):
        (p,) = FIELD_VOICE_PATCHES
        self.assertIn(p, SLOT_PATCHES)
        self.assertEqual(p.slot, FIELD_SLOT)
        self.assertEqual((p.addr, p.addr + len(p.old)), (0x8004D7FC, 0x8004D878))
        self.assertEqual(len(p.new), len(p.old))
        self.assertEqual(p.offset, p.addr - FIELD_BASE)

    def test_control_flow(self):
        # same call as the original, retry branch and exit both go to the block end 0x8004d90c
        (p,) = FIELD_VOICE_PATCHES
        old, new = words(p.old), words(p.new)
        jal = lambda w: [x for x in w if x >> 26 == 3]
        self.assertEqual(jal(new), jal(old))
        self.assertEqual(jal(new), [0x0C00F881])                            # jal 0x8003e204
        i = new.index(0x10430038)                                           # beq $v0, $v1 (-1 from the driver)
        self.assertEqual(p.addr + 4 * i + 4 + 0x38 * 4, 0x8004D90C)
        self.assertEqual(new[i - 1], 0x2403FFFF)                            # addiu $v1, $zero, -1
        self.assertLess(i, new.index(0xA022F20C))                           # channel stored only after the test
        self.assertEqual([x for x in new if x >> 26 == 2], [0x08013643])    # j 0x8004d90c

    @unittest.skipIf(shutil.which("llvm-mc") is None or shutil.which("llvm-objcopy") is None,
                     "llvm-mc / llvm-objcopy not installed")
    def test_asm_source_matches(self):
        src = ROOT / "src/vpundub/asm/field_voice_retry.s"
        with tempfile.TemporaryDirectory() as d:
            obj, binf = Path(d) / "t.o", Path(d) / "t.bin"
            subprocess.run(["llvm-mc", "-triple=mipsel", "-mcpu=mips1", "-filetype=obj", str(src), "-o", str(obj)],
                           check=True)
            subprocess.run(["llvm-objcopy", "-O", "binary", "-j", ".text", str(obj), str(binf)], check=True)
            self.assertEqual(binf.read_bytes(), FIELD_VOICE_PATCHES[0].new)

    @need("us1")
    @need("us2")
    def test_field_engine_on_us_discs(self):
        ps = slot_patches()[FIELD_SLOT]
        for d in (1, 2):
            arc, _ = _archive(_open(DEFAULT_CUE[("us", d)]))
            old = slz.decompress(arc[FIELD_SLOT])
            (p,) = FIELD_VOICE_PATCHES
            self.assertEqual(old[p.offset:p.offset + len(p.old)], p.old)
            new = apply_slot_patches(lambda s: arc[s], {}, ps)
            want = patched_slot_data(arc[FIELD_SLOT], ps)
            self.assertEqual(slz.decompress(new[FIELD_SLOT]), want)
            self.assertEqual(want[p.offset:p.offset + len(p.new)], p.new)


if __name__ == "__main__":
    unittest.main()
