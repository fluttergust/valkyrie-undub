"""Voice Collection subtitles (subtitles.vcsub; ported from vpsub tests/test_vcsub.py), and the committed code
vcsub_rt.json: its shape, the table fill, and (with LLVM) that vcsub.c compiles to it."""
from __future__ import annotations

import json
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from vpundub.subtitles import bsub as B  # noqa: E402
from vpundub.subtitles import cues  # noqa: E402
from vpundub.subtitles import options as O  # noqa: E402
from vpundub.subtitles import vcsub as V  # noqa: E402
from vpundub.subtitles.font import Font  # noqa: E402

LLVM = all(shutil.which(t) for t in ("clang", "ld.lld", "llvm-objcopy", "llvm-nm"))


def synth(n=101) -> Font:
    widths = bytes((3 + i % 5) for i in range(n))
    glyph = struct.pack("<12H", *[0x8000 if j == 5 else 0 for j in range(12)])   # one pixel at column 0, row 5
    return Font(struct.pack("<II", n, 12) + widths + glyph * n)


def entry(sid, name, pages):
    return B.Entry(sid, name, [B.Page(s, e, lines) for s, e, lines in pages])


ONE = {0x1100: entry(0x1100, "Lenneth", [(0, 90, ["abc"])])}


class TestData(unittest.TestCase):
    def setUp(self):
        self.font = synth()

    def test_table_reads_slots_until_zero(self):
        slots = list(range(1000, 1000 + V.NSLOTS))
        mod = bytearray(V.TABLE - O.OVL_BASE) + struct.pack(f"<{V.NSLOTS + 1}H", *slots, 0)
        self.assertEqual(V.table(bytes(mod)), slots)
        with self.assertRaises(ValueError):
            V.table(bytes(mod[:-4]) + b"\0\0\0\0")             # one slot short

    def test_wrap_page_joins_battle_lines_and_fits(self):
        font = self.font
        lines = V.wrap_page(V.Glyphs(font), "Lenneth", ["abc abc abc abc abc abc", "abc abc abc abc abc abc abc abc"],
                            cues)
        self.assertTrue(lines[0].startswith(B.name_prefix("Lenneth")))
        self.assertEqual(" ".join(lines), B.name_prefix("Lenneth") + " ".join(["abc"] * 14))
        self.assertTrue(all(font.width(ln) <= V.MAX_W for ln in lines) and len(lines) <= V.MAX_LINES)
        with self.assertRaises(ValueError):
            V.wrap_page(V.Glyphs(font), None, ["abc " * 200], cues)

    def test_no_speaker_name_by_default(self):
        self.assertIs(V.NAMES, False)
        gl, sids, offs, data = V.pack(self.font, ONE, cues, "vision")
        pre, pages = V.parse_entry(data, 0)
        self.assertEqual(pre, 0)
        self.assertEqual(V.enc_width(gl, pages[0][2][0]), self.font.width("abc"))

    def test_pack_and_parse_round_trip(self):
        font = self.font
        es = {0x1200: entry(0x1200, "Arngrim", [(0, 60, ["abc"]), (60, 130, ["cab abc", "b"])]),
              0x1100: entry(0x1100, None, [(0, 90, ["a b c"])])}
        with mock.patch.object(V, "NAMES", True):
            gl, sids, offs, data = V.pack(font, es, cues, "vision")
            self.assertEqual((sids, offs[0]), ([0x1100, 0x1200], 0))
            pre, pages = V.parse_entry(data, offs[0])
            self.assertEqual((pre, [(s, e, len(ls)) for s, e, ls in pages]), (0, [(0, 90, 1)]))
            pre, pages = V.parse_entry(data, offs[1])
            self.assertEqual(pre, len(gl.encode(B.name_prefix("Arngrim"))))
            self.assertEqual([p[:2] for p in pages], [(0, 60), (60, 130)])
            for (_, _, ls), src in zip(pages, es[0x1200].pages):
                want = V.wrap_page(gl, "Arngrim", src.lines, cues)
                self.assertEqual([V.enc_width(gl, ln) for ln in ls], [font.width(t) for t in want])
                self.assertEqual(ls[0][:pre], gl.encode(B.name_prefix("Arngrim")))

    def test_render_matches_font_ink_and_outline(self):
        font = self.font
        gl = V.Glyphs(font)
        img = V.render(gl, gl.encode("ab"), 1)
        self.assertEqual(len(img), gl.nrows + 2)
        self.assertTrue(all(len(r) == V.LINE_PX for r in img))
        ink = sum(bin(r).count("1") for ch in "ab" for r in font.rows(font.index(ch)))
        flat = [v for r in img for v in r]
        self.assertEqual(flat.count(2) + flat.count(3), ink)
        self.assertTrue(flat.count(3) > 0 and flat.count(1) > 0)
        cols = [x for r in img for x, v in enumerate(r) if v]
        x0 = (V.LINE_PX - font.width("ab")) // 2
        self.assertTrue(min(cols) >= x0 and max(cols) <= x0 + font.width("ab") + 1)   # centred, outline within 1 px
        for y, r in enumerate(img):                             # every ink pixel is surrounded
            for x, v in enumerate(r):
                if v >= 2:
                    self.assertTrue(all(img[y + dy][x + dx] for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))))

    def test_header_has_aligned_clut_words(self):
        gl, sids, offs, data = V.pack(self.font, ONE, cues)
        h = V.header(gl, sids, offs, data)
        c = V.clut()
        self.assertIn("extern const u32 clut[8];\n", h)
        self.assertIn(f"const u32 clut[8] = {{{c[0] | c[1] << 16},{c[2] | c[3] << 16},", V.data_source(gl, sids, offs, data))
        self.assertIn(f"#define LINE_PX {V.LINE_PX}", h)
        self.assertIn("#define NENT 1\n", h)
        self.assertTrue(2 * V.MAX_W + 4 <= 512 and V.LINE_PX % 4 == 0 and V.TEX_X % 64 == 0 and V.CLUT_X % 16 == 0)

    def test_battle_style_uses_the_battle_font(self):
        font = self.font
        self.assertEqual(V.STYLE, "battle")
        es = {0x1100: entry(0x1100, "Lenneth", [(0, 90, ["abc cab"])])}
        gl, sids, offs, data = V.pack(font, es, cues, "battle")
        sub = B.make_subset(font, ["abc cab"])
        self.assertTrue(gl.nrows == sub.nrows < 12 and all(len(g) == gl.nrows for g in gl.rows()))
        _, pages = V.parse_entry(data, 0)
        self.assertTrue(V.enc_width(gl, pages[0][2][0]) == gl.width("abc cab") <= font.width("abc cab"))
        h = V.header(gl, sids, offs, data)
        self.assertIn(f"#define ROWS {gl.nrows}\n", h)
        self.assertIn(f"#define BOTTOM {V.LAST_ROW + 1 - gl.nrows}\n", h)
        img = V.render(gl, pages[0][2][0], 0)
        self.assertTrue(len(img) == gl.nrows + 2 and any(2 in r for r in img))

    def test_header_declares_and_the_data_file_defines(self):
        """The header vcsub.c sees has the tables' types and lengths but no values (another text of the same size
        gives the same header); the values are in the data file, in the image's order."""
        a = V.pack(self.font, ONE, cues)
        b = V.pack(self.font, {0x1101: entry(0x1101, None, [(5, 95, ["cab"])])}, cues)
        self.assertEqual(V.header(*a), V.header(*b))
        self.assertNotIn("{", V.header(*a))
        da, db, pat = V.data_source(*a), V.data_source(*b), V.data_source(*a, pattern=True)
        self.assertNotEqual(da, db)
        self.assertEqual(pat, V.data_source(*b, pattern=True))
        names = [ln.split("[")[0].split(" ")[-1] for ln in da.split("\n") if ln.startswith("const ")]
        self.assertEqual(names, list(V.LAYOUT))
        self.assertEqual([ln.split("=")[0] for ln in da.split("\n")], [ln.split("=")[0] for ln in pat.split("\n")])
        for t, name, vals in V.values(*a):
            self.assertIn(f"extern const {t} {name}[{len(vals)}];\n", V.header(*a))
            self.assertIn(f"const {t} {name}[{len(vals)}] = {{" + ",".join(map(str, vals)) + "};\n", da)
        tb = V.table_bytes(*a)
        self.assertEqual(tb["vc_sids"], struct.pack("<H", 0x1100))
        self.assertEqual(tb["vc_data"], a[3])
        self.assertEqual(len(tb["grows"]), 2 * a[0].nrows * len(a[0].widths()))


class TestModule(unittest.TestCase):
    def module(self):
        mod = bytearray(0x80073000 - O.OVL_BASE)
        for a, w in ((V.ENTRY, V.ENTRY_WORDS[0]), (V.ENTRY + 4, V.ENTRY_WORDS[1]), (V.PLAY_CALL, V.PLAY_WORD),
                     (V.STOP_CALL, V.STOP_WORD)):
            struct.pack_into("<I", mod, a - O.OVL_BASE, w)
        return bytes(mod)

    def test_patch_module_checks_and_patches(self):
        mod = self.module()
        base = O.menu_base(mod)
        syms = {"vc_entry": base, "vc_play": base + 0x100, "vc_stop": base + 0x200}
        out = V.patch_module(mod, b"IMG!", syms, base + 0x1000)

        def w(a):
            return struct.unpack_from("<I", out, a - O.OVL_BASE)[0]
        self.assertEqual((w(V.ENTRY), w(V.ENTRY + 4)), (0x08000000 | base >> 2 & 0x03FFFFFF, 0))
        self.assertEqual((w(V.PLAY_CALL), w(V.STOP_CALL)), (V.jal(base + 0x100), V.jal(base + 0x200)))
        self.assertEqual(out[base - O.OVL_BASE:], b"IMG!")
        with self.assertRaises(ValueError):
            V.patch_module(out[:base - O.OVL_BASE], b"IMG!", syms, base + 0x1000)      # patched already
        with self.assertRaises(ValueError):
            V.patch_module(mod, b"IMG!", syms, O.OVL_LIMIT + 4)

    def test_entries_by_sample_id(self):
        slots = list(range(1000, 1000 + V.NSLOTS))
        mod = bytes(V.TABLE - O.OVL_BASE) + struct.pack(f"<{V.NSLOTS + 1}H", *slots, 0)
        e1, e2 = entry(0x1100, None, [(0, 90, ["abc"])]), entry(0x1101, None, [(0, 90, ["cab"])])
        vc, lost = V.entries(mod, {1000: [e1], 1001: [e2], 1002: [e1], 5: [entry(0x1102, None, [(0, 9, ["b"])])]})
        self.assertEqual((sorted(vc), lost), ([0x1100, 0x1101], V.NSLOTS - 3))    # slot 5 is not in the menu
        with self.assertRaises(V.VcError):
            V.entries(mod, {1000: [e1], 1001: [entry(0x1100, None, [(0, 90, ["cab"])])]})


class TestCommitted(unittest.TestCase):
    def setUp(self):
        self.meta = json.loads(V.RT_JSON.read_text())

    def test_one_image_per_title_module(self):
        """Code for both link addresses (after the option code of the US title module and of the one with the
        katakana routine); only code is stored, the state lies a page apart and the end is inside the free RAM."""
        self.assertEqual(sorted(self.meta["images"]), [f"{b:#x}" for b in V.bases()])
        for k, e in self.meta["images"].items():
            base, s = int(k, 16), e["syms"]
            self.assertEqual(s["vc_entry"], base)
            self.assertEqual(len(e["code"]) // 2, s["code_end"] - base)
            self.assertTrue(base < s["vc_play"] < s["code_end"] and base < s["vc_stop"] < s["code_end"])
            self.assertEqual([t[0] for t in e["tables"]], list(V.LAYOUT))
            for _, at, n in e["tables"]:
                self.assertTrue(s["code_end"] <= at and at + n <= s["data_end"])
            page = s["data_end"] - 1 & ~0xFFF                   # the state (.data) starts a page, after the tables
            last = max(at + n for _, at, n in e["tables"])
            self.assertTrue(last <= page < last + 0x1000 and s["data_end"] - page < 0x100)
            self.assertTrue(s["data_end"] < s["bss_end"] <= O.OVL_LIMIT)

    def test_fill_puts_the_tables_in_place(self):
        k, e = next(iter(self.meta["images"].items()))
        base = int(k, 16)
        tabs = {name: bytes([i + 1]) * n for i, (name, _, n) in enumerate(e["tables"])}
        img = V.fill(e, base, tabs)
        self.assertEqual(len(img), e["syms"]["data_end"] - base)
        self.assertEqual(img[:len(e["code"]) // 2].hex(), e["code"])
        rest = bytearray(img)
        for i, (name, at, n) in enumerate(e["tables"]):
            self.assertEqual(img[at - base:at - base + n], bytes([i + 1]) * n)
            rest[at - base:at - base + n] = bytes(n)
        self.assertFalse(any(rest[len(e["code"]) // 2:]))
        with self.assertRaises(V.VcError):
            V.fill(e, base, {**tabs, "vc_data": b"x"})

    def test_stale_runtime_refused(self):
        with self.assertRaises(V.VcError):                 # another text shape than the committed code's
            V.runtime(synth(), ONE, V.bases()[0])

    @unittest.skipUnless(LLVM, "LLVM toolchain not installed")
    def test_code_does_not_depend_on_the_tables(self):
        """vcsub.c compiles from a synthetic text; the committed way (tables a pattern, only the code kept, tables
        filled in) gives the image of a compile with the real tables: the code sees only their declarations.
        (With the values in its header the compiler dropped a test: no byte of the pattern was zero.)"""
        base = V.bases()[0]
        words = ["abc", "cab", "b a", "a b c", "ca b", "bca"]
        es = {0x1100 + 3 * i: entry(0x1100 + 3 * i, None, [(0, 60 + i, [w]), (60 + i, 130, [w + " " + w])])
              for i, w in enumerate(words)}
        for vc in (es, ONE):                                    # (a single entry as well)
            tabs = V.pack(synth(), vc, cues)
            with tempfile.TemporaryDirectory() as td:
                img, syms, _ = V.compile(Path(td) / "real", V.header(*tabs), V.data_source(*tabs), base)
                e = V.compile_committed(Path(td) / "pattern", V.header(*tabs), V.data_source(*tabs, pattern=True), base)
            self.assertEqual(V.fill(e, base, V.table_bytes(*tabs)), img)
            self.assertEqual({k: syms[k] for k in V.SYMS}, e["syms"])


if __name__ == "__main__":
    unittest.main()
