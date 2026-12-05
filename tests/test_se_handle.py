"""Tests for the stale sound handle fix (battle engine slot 1490, task 0x80056ae0;
src/vpundub/codepatch.py SE_HANDLE_PATCHES, src/vpundub/asm/se_handle_check.s;
TECHNICAL.md "Stale sound handle").

    PYTHONPATH=src python3 -m unittest tests.test_se_handle -v

The in-game check (first Loki fight, Arngrim's PWS after Mystina's and Aelia's attacks,
muted-copy recordings) needs the emulator, so it is not a unit test.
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
from vpundub.codepatch import (BATTLE_BASE, BATTLE_SLOT, SE_HANDLE_PATCHES, SLOT_PATCHES,  # noqa: E402
                               _SE_TASK_BODY_CODE, apply_slot_patches, patched_slot_data, slot_patches)


def words(b: bytes) -> list[int]:
    return list(struct.unpack(f"<{len(b) // 4}I", b))


class TestSeHandlePatch(unittest.TestCase):
    def test_layout(self):
        self.assertTrue(all(p in SLOT_PATCHES for p in SE_HANDLE_PATCHES))
        pro, body = SE_HANDLE_PATCHES
        self.assertEqual((pro.slot, body.slot), (BATTLE_SLOT, BATTLE_SLOT))
        self.assertEqual(pro.addr, 0x80056AE0)
        self.assertEqual(body.addr, 0x80056B78)
        self.assertEqual(len(body.old), 0x80056D0C - 0x80056B78)
        self.assertEqual(len(body.new), len(body.old))
        self.assertLessEqual(len(_SE_TASK_BODY_CODE), len(body.old))
        self.assertEqual(body.offset, body.addr - BATTLE_BASE)

    def test_frame_matches_epilogue(self):
        # prologue grows the frame to 0x30; the only stack release in the body undoes exactly that
        pro, body = SE_HANDLE_PATCHES
        self.assertEqual(words(pro.new), [0x27BDFFD0])            # addiu $sp, $sp, -0x30
        w = words(_SE_TASK_BODY_CODE)
        self.assertEqual([x for x in w if x >> 16 == 0x27BD], [0x27BD0030])
        self.assertIn(0xAFB30028, w)                               # sw $s3, 0x28($sp)
        self.assertIn(0x8FB30028, w)                               # lw $s3, 0x28($sp)

    def test_calls(self):
        # jal targets: start bank sound, set volume/pan/pitch, stop track; nothing else
        jal = {((x & 0x03FFFFFF) << 2) | 0x80000000 for x in words(_SE_TASK_BODY_CODE) if x >> 26 == 3}
        self.assertEqual(jal, {0x8004C4AC, 0x8001A4C4, 0x8001A174})

    @unittest.skipIf(shutil.which("llvm-mc") is None or shutil.which("llvm-objcopy") is None,
                     "llvm-mc / llvm-objcopy not installed")
    def test_asm_source_matches(self):
        src = ROOT / "src/vpundub/asm/se_handle_check.s"
        with tempfile.TemporaryDirectory() as d:
            obj, binf = Path(d) / "t.o", Path(d) / "t.bin"
            subprocess.run(["llvm-mc", "-triple=mipsel", "-mcpu=mips1", "-filetype=obj", str(src), "-o", str(obj)],
                           check=True)
            subprocess.run(["llvm-objcopy", "-O", "binary", "-j", ".text", str(obj), str(binf)], check=True)
            self.assertEqual(binf.read_bytes(), _SE_TASK_BODY_CODE)

    @need("us1")
    @need("us2")
    def test_battle_engine_on_us_discs(self):
        ps = slot_patches()[BATTLE_SLOT]
        for d in (1, 2):
            arc, _ = _archive(_open(DEFAULT_CUE[("us", d)]))
            old = slz.decompress(arc[BATTLE_SLOT])
            for p in SE_HANDLE_PATCHES:
                self.assertEqual(old[p.offset:p.offset + len(p.old)], p.old)
            new = apply_slot_patches(lambda s: arc[s], {}, ps)
            want = patched_slot_data(arc[BATTLE_SLOT], ps)
            self.assertEqual(slz.decompress(new[BATTLE_SLOT]), want)
            for p in SE_HANDLE_PATCHES:
                self.assertEqual(want[p.offset:p.offset + len(p.new)], p.new)


if __name__ == "__main__":
    unittest.main()
