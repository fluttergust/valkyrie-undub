"""Tests for tools/psp_config.py (PSP POPS config edit; TECHNICAL.md "PSP freeze after a PWS kill").

    PYTHONPATH=src python3 -m unittest tests.test_psp_config -v

Whether the PSP still hangs is the user's PSP test; this checks that only the config bytes of each disc change.
"""
from __future__ import annotations

import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import psp_config  # noqa: E402
from psp_discid import disc_offsets  # noqa: E402

VP_CFG = bytearray(b"\xff" * psp_config.SIZE)
struct.pack_into("<II", VP_CFG, 0, 0x06070070, 0x06060000)
struct.pack_into("<I", VP_CFG, 0x38, 0x10004)
struct.pack_into("<I", VP_CFG, 0x50, 0x800123CC)


def fake_pbp(discs: int = 2) -> bytes:
    """PBP header, then a PSTITLEIMG with `discs` PSISOIMG headers (0x2000 bytes each) carrying VP_CFG"""
    psar = 0x100
    out = bytearray(psar)
    out[:4] = b"\0PBP"
    struct.pack_into("<I", out, 0x24, psar)
    head = bytearray(0x400)
    head[:16] = b"PSTITLEIMG000000"
    for i in range(discs):
        struct.pack_into("<I", head, 0x200 + 4 * i, 0x400 + 0x2000 * i)
    out += head
    for i in range(discs):
        d = bytearray(0x2000)
        d[:12] = b"PSISOIMG0000"
        d[0x400:0x40b] = b"_SLUS_01156"
        d[psp_config.BASE:psp_config.BASE + psp_config.SIZE] = VP_CFG
        d[0x1000:0x1010] = bytes(range(16))
        out += d
    return bytes(out)


class TestPspConfig(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.src = self.dir / "in.pbp"
        self.src.write_bytes(fake_pbp())

    def tearDown(self):
        self.tmp.cleanup()

    def configs(self, path: Path) -> list[bytes]:
        with open(path, "rb") as f:
            out = []
            for o in disc_offsets(f):
                f.seek(o + psp_config.BASE)
                out.append(f.read(psp_config.SIZE))
            return out

    def test_fix_inplace(self):
        before = self.src.read_bytes()
        self.assertEqual(psp_config.main([str(self.src), "--inplace", "--set", "0x0c=7", "--set", "0x90=7"]), 0)
        after = self.src.read_bytes()
        diff = [i for i in range(len(before)) if before[i] != after[i]]
        self.assertEqual(len(diff), 16)                 # 2 discs x 2 fields x 4 bytes, nothing else
        for cfg in self.configs(self.src):
            self.assertEqual(struct.unpack_from("<I", cfg, 0x0c)[0], 7)
            self.assertEqual(struct.unpack_from("<I", cfg, 0x90)[0], 7)
            self.assertEqual(struct.unpack_from("<I", cfg, 0x50)[0], 0x800123CC)   # VP command 0x11 kept

    def test_copy_and_replace(self):
        dst = self.dir / "out" / "out.pbp"
        cfg = self.dir / "c.bin"
        cfg.write_bytes(bytes(range(256)) + bytes(16))
        psp_config.main([str(self.src), str(dst), "--config", str(cfg)])
        self.assertEqual(self.src.read_bytes(), fake_pbp())   # source untouched
        self.assertEqual(self.configs(dst), [cfg.read_bytes()] * 2)
        psp_config.main([str(dst), str(self.dir / "z.pbp"), "--clear"])
        self.assertEqual(self.configs(self.dir / "z.pbp"), [bytes(psp_config.SIZE)] * 2)

    def test_bad_args(self):
        with self.assertRaises(SystemExit):
            psp_config.main([str(self.src), "--inplace", "--set", "0x0d=7"])
        with self.assertRaises(SystemExit):
            psp_config.main([str(self.src), str(self.src)])


if __name__ == "__main__":
    unittest.main()
