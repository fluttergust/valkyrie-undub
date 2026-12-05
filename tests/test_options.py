"""In-game Subtitles option (src/vpundub/subtitles/options.py, optmenu.S, campmenu.S; ported from ../vpsub
8f9e0d6 tests/test_options.py): title overlay and camp Configure page patch lists, EXE flag, card image, the
committed images, and (with the US ROMs) the slots built from the discs.

    PYTHONPATH=src python3 -m unittest tests.test_options -v
"""
from __future__ import annotations

import json
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from test_disc import need  # noqa: E402
from vpundub.archive import slz  # noqa: E402
from vpundub.subtitles import options as O  # noqa: E402


class TestOptionData(unittest.TestCase):
    def test_card_image_layout(self):
        img = O.card_image(subs=0, voice=1)
        self.assertEqual((len(img), img[:4]), (384, b"SC\x11\x01"))
        self.assertEqual(img[0x100:0x10B], b"VPOPTION\x01\x01\x00")
        self.assertEqual(O.card_image()[0x10A], 1)                  # default: Subtitles ON

    def test_card_asm_splits_at_data_frame(self):
        head, data = O.card_asm().split("img_data:\n")
        count = lambda s: sum(len(ln.split()[1].split(",")) for ln in s.splitlines())  # noqa: E731
        self.assertEqual((count(head), count(data)), (O.CARD_DATA, 384 - O.CARD_DATA))

    def test_bake_exe(self):
        t_addr = 0x80010000
        exe = bytearray(b"PS-X EXE".ljust(0x800, b"\0") + bytes(0x20000))
        struct.pack_into("<2I", exe, 0x18, t_addr, 0x20000)
        o = 0x800 + O.OPTIONS_ADDR - t_addr
        exe[o:o + 8] = O.STOREIMAGE2
        out = O.bake_exe(bytes(exe))
        self.assertEqual(out[o:o + 4], bytes([0x4F, 0, 1, 0]))
        self.assertEqual(out[o + 4:o + 8], O.STOREIMAGE2[4:])
        self.assertEqual(O.bake_exe(out), out)                     # already baked: unchanged
        exe[o] = 0x12
        with self.assertRaises(ValueError):
            O.bake_exe(bytes(exe))

    def test_flag_without_block_reads_nonzero(self):
        # an EXE without the block holds StoreImage2's code at the flag (0xBD), so the subtitles keep drawing
        self.assertNotEqual(O.STOREIMAGE2[2], 0)
        self.assertEqual(O.SUBS_ADDR, O.OPTIONS_ADDR + 2)

    def test_patch_module(self):
        syms = {k: 0x80072AAC + 4 * i for i, k in enumerate(
            ("opt_item", "opt_draw", "opt_leave", "opt_boot", "opt_default", "opt_original", "opt_cfg_enter"))}
        size = 0x43288                                              # title overlay with the katakana routine
        module = bytearray(size)
        for _name, addr, old, _new in O.ovl_patches(syms):
            module[addr - O.OVL_BASE:addr - O.OVL_BASE + len(old)] = old
        self.assertEqual(O.menu_base(bytes(module)), 0x80072AAC)
        out = O.patch_module(bytes(module), b"\xAA" * 8, syms)
        self.assertEqual((len(out), out[-8:]), (size + 8, b"\xAA" * 8))
        o = O.item_addr(0x0C) - O.OVL_BASE                          # item 0x0C stays the load prompt's on disc
        self.assertEqual(out[o:o + 32], O.ITEM_0C_GAME)
        item = struct.unpack("<IIIHHHHhhhhI", O.item_row(syms["opt_item"]))
        self.assertEqual((item[2], item[3:5], item[8], item[11]), (syms["opt_item"], (0x20, 0x23), O.ROW, 6))
        self.assertEqual(struct.unpack_from("<I", out, 0x8003595C - O.OVL_BASE)[0],
                         0x0C000000 | syms["opt_draw"] >> 2 & 0x3FFFFFF)
        with self.assertRaises(ValueError):                         # already patched
            O.patch_module(out[:size], b"", syms)

    def test_patch_camp_module(self):
        base = O.CAMP_LINK                                          # end of the Configure page's code (11212 B)
        self.assertEqual(base, O.CAMP_BASE + 11212)
        syms = {k: base + 4 * i for i, k in enumerate(("cmp_item", "cmp_draw", "cmp_leave", "cmp_enter"))}
        module = bytearray(base - O.CAMP_BASE)
        for _name, addr, old, _new in O.camp_patches(syms):
            module[addr - O.CAMP_BASE:addr - O.CAMP_BASE + len(old)] = old
        self.assertEqual(O.menu_base(bytes(module), O.CAMP_BASE), base)
        out = O.patch_camp_module(bytes(module), b"\xAA" * 8, syms)
        self.assertEqual((len(out), out[-8:]), (len(module) + 8, b"\xAA" * 8))
        word = lambda a: struct.unpack_from("<I", out, a - O.CAMP_BASE)[0]  # noqa: E731
        self.assertEqual(word(0x8005B830), 0x0C000000 | syms["cmp_draw"] >> 2 & 0x3FFFFFF)
        self.assertEqual(word(0x8005C02C), 0x30420000)              # Voice Vol's Down no longer scrolls
        self.assertEqual(word(0x8005C290 + (O.CAMP_ITEM - 0x0C) * 4), 0x8005BA18)   # help: Face display's
        item = struct.unpack("<IIIHHHHhhhhI", O.camp_item_row(syms["cmp_item"]))
        self.assertEqual((item[1:5], item[8], item[11]),
                         ((O.CAMP_CANCEL, syms["cmp_item"], 0x8C, 0x19), O.CAMP_ROW, 6))
        with self.assertRaises(ValueError):                         # already patched
            O.patch_camp_module(out[:len(module)], b"", syms)
        with self.assertRaises(ValueError):                         # past the page buffer
            O.patch_camp_module(bytes(module), bytes(O.CAMP_LIMIT - base + 4), syms)


class TestCommitted(unittest.TestCase):
    def test_images_current(self):
        meta = json.loads(O.RT_JSON.read_text())
        self.assertEqual(meta["source"], O.source_hash())
        self.assertEqual(sorted(meta["images"]), sorted(f"{b:#x}" for b in O.bases()))
        for k in meta["images"]:
            code, syms = O.committed(int(k, 16))
            self.assertEqual(syms["opt_item"], int(k, 16))
            self.assertEqual(len(code), syms["optmenu_end"] - syms["opt_item"])
        base, code, syms = O.committed_camp()
        self.assertEqual((base, syms["cmp_item"]), (O.CAMP_LINK, O.CAMP_LINK))
        self.assertEqual(len(code), syms["campmenu_end"] - base)
        self.assertLessEqual(base + len(code), O.CAMP_LIMIT)

    @unittest.skipIf(any(shutil.which(t) is None for t in ("clang", "ld.lld", "llvm-objcopy", "llvm-nm")),
                     "LLVM not installed")
    def test_images_match_source(self):
        with tempfile.TemporaryDirectory() as t:
            for b in O.bases():
                self.assertEqual(O.compile(Path(t) / f"{b:x}", b)[0], O.committed(b)[0])
            self.assertEqual(O.compile_camp(Path(t) / "camp", O.CAMP_LINK)[0], O.committed_camp()[1])


class TestOnDisc(unittest.TestCase):
    @need("us1")
    @need("us2")
    def test_slots(self):
        from vpundub.build import DEFAULT_CUE, _archive, _open
        from vpundub.restore import title_module
        for d in (1, 2):
            arc, _ = _archive(_open(DEFAULT_CUE[("us", d)]))
            # title overlay: US module and the one with the katakana routine
            for slot in (arc[O.OVL_SLOT], slz.compress(title_module(slz.decompress(arc[O.OVL_SLOT])), 2)):
                out = O.menu_slot(slot)
                O.verify_menu_slot(slot, out)
                with self.assertRaises(O.OptionError):
                    O.verify_menu_slot(slot, slot)
            # camp Configure page: items 1, 2 kept, the next items word aligned
            camp = O.camp_slot(arc[O.CAMP_SLOT], arc[O.CAMP_ENGINE_SLOT])
            O.verify_camp_slot(arc[O.CAMP_SLOT], camp)
            from vpundub.assets.voice import parse_pack
            self.assertTrue(all(p.offset % 4 == 0 for p in parse_pack(camp)))
            self.assertEqual(-(-len(camp) // 2048), 4)              # 3 -> 4 sectors, as in vpsub's build
            with self.assertRaises(O.OptionError):
                O.camp_slot(camp, arc[O.CAMP_ENGINE_SLOT])          # already patched


if __name__ == "__main__":
    unittest.main()
