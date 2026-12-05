"""Battle subtitles (src/vpundub/subtitles/{battle,bsub,snapfont}.py, ported from ../vpsub with its tests; the
static layout and slzopt: tests/test_layout.py).

    PYTHONPATH=src python3 -m unittest tests.test_battle -v

Synthetic data needs no disc; the disc test skips without the US ROMs, the runtime recompile test without LLVM.
"""
from __future__ import annotations

import json
import random
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tools"))

from test_disc import need  # noqa: E402
from vpundub.archive import slz  # noqa: E402
from vpundub.subtitles import battle as bt  # noqa: E402
from vpundub.subtitles import bsub as B  # noqa: E402
from vpundub.subtitles import layout as L  # noqa: E402
from vpundub.subtitles import snapfont as F  # noqa: E402
from vpundub.subtitles.patch import check_hazards, jal  # noqa: E402

LLVM = all(shutil.which(t) for t in ("clang", "ld.lld", "llvm-objcopy", "llvm-nm", "llvm-size"))


class TestSites(unittest.TestCase):
    def test_engine_sites(self):
        self.assertEqual(bt.SITES[0x8004C838], ("play_actor", bt.PLAY_DRV))
        self.assertEqual({fn for fn, _ in bt.SITES.values()}, {"play", "play_actor"})      # no flip patched

    def test_clip_slots(self):
        plan = {"replacements": [
            {"slot": 1630, "item": None, "kind": "clip", "key": [0x2900]},
            {"slot": 2095, "item": None, "kind": "clip", "key": [0x3109]},
            {"slot": 2104, "item": None, "kind": "clip", "key": [0x130F]},     # victory line (results screen)
            {"slot": 2200, "item": None, "kind": "clip", "key": [0x1100]},     # past the bands
            {"slot": 1496, "item": 2, "kind": "clip", "key": [0x1106]},        # a pack item: not standalone
            {"slot": 394, "item": None, "kind": "clip", "key": [7428]},        # battle quip: outside the bands
            {"slot": 1600, "item": None, "kind": "bank", "key": [1]}]}
        self.assertEqual(bt.clip_slots(plan), [(1630, 0x2900), (2095, 0x3109), (2104, 0x130F)])
        self.assertEqual(bt.clip_slots(plan, quips=True), [(394, 7428)])


class TestText(unittest.TestCase):
    def test_speaker_names(self):
        self.assertEqual((B.speaker(0x1106), B.speaker(0x2900), B.speaker(0x3109)), ("Lenneth", "Brahms", "Hrist"))
        self.assertEqual((B.speaker(0x2C0B), B.speaker(0x2C88)), ("Iseria Queen", "Gabriel Celeste"))
        self.assertEqual(B.speaker(0x2D0E), "Akhetamen")
        self.assertEqual(B.speaker(0x2D05), "Akhetamen")                   # 0x2D by half
        self.assertEqual(B.speaker(0x2D87), "Barbarossa")
        self.assertIsNone(B.speaker(0x3020))                              # unlisted: no name
        self.assertEqual(len(B.all_names()), len(set(B.all_names())))
        self.assertEqual((B.speaker(0x2F8B), B.speaker(0x300C), B.speaker(0x300B)), ("Surt", "Loki", "Loki"))
        self.assertEqual((B.speaker(0x2EA1), B.speaker(0x2F48)), ("Bloodbane", "Wraith"))
        self.assertEqual((B.speaker(0x2E5F), B.speaker(0x2F5F), B.speaker(0x2F9D)), ("Genevieve", "Wraith", "Surt"))
        self.assertEqual(B.speaker(0x3017), "Loki")                       # 0x30 by single ids (Lezard too)
        self.assertIsNone(B.speaker(0x3020))

    def test_clean_text(self):
        for cry in ("AHHHHHHHHHHHHHHHH", "UGH!", "Oh gaaaaaaaaaaaa", "Rawr!"):
            self.assertIsNone(B.clean_text(cry))
        self.assertEqual(B.clean_text("Noooooooooooooooo"), "Noooo")
        for t in ("DAMN!", "Enemies!", "I am the king!", "Hi."):
            self.assertEqual(B.clean_text(t), t)

    def test_unify_texts(self):
        a = "Surely thou canst feel it. Thy days are numbered. Thy death is at hand."
        t = {1: a, 2: a, 3: a.replace("canst", "can"),
             4: "Hark, it is an omen. As hymns resound, thou shalt be offered.",
             5: "Finishing strike!", 6: "Finishing strike!!"}
        u = B.unify_texts(t)
        self.assertTrue(u[1] == u[2] == u[3] == a and u[4] == t[4])
        self.assertEqual(u[6], "Finishing strike!!")                      # short lines are left alone

    def test_sid_map(self):
        sids = {0x1100, 0x1124, 0x2CBE, 0x3109, 0x1001}
        m = B.sid_map(sids)
        for sid in range(0x1000, 0x3200):
            self.assertEqual(B.has_sid(m, sid), sid in sids, hex(sid))
        self.assertFalse(B.has_sid(m, 0x0F00) or B.has_sid(m, 0x3200))

    def test_import_rules(self):
        """tools/import_bsub.py: cries dropped, hand lines override (null removes), foreign clips dropped unless
        written by hand, standalone clips have no item number."""
        import import_bsub as I
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "a.json").write_text(json.dumps({"us_d1_1906_0_2ec0": {"text": " ja "},
                                                  "us_d1_1662_0_1101": {"text": " Hi. "},
                                                  "us_d1_1662_0_1103": {"text": "UGH!"},
                                                  "us_d1_1836_0_2ca7": {"text": "x"}}))
            (d / "b.json").write_text(json.dumps({"us_d2_2095_3109": {"text": " Impossible! "}}))
            (d / "l.json").write_text(json.dumps({"us_d1_1906_0_2ec0": {"lang": "ja"},
                                                  "us_d1_1836_0_2ca7": {"lang": "ja"},
                                                  "us_d1_1662_0_1101": {"lang": "en"}}))
            (d / "f.json").write_text(json.dumps({"_comment": "x", "1662/1102": "Added.", "1836/2ca7": "Kept.",
                                                  "2095/3109": None}))
            got = I.texts([d / "a.json", d / "b.json"], [d / "l.json"], d / "f.json")
        self.assertEqual(got, {(1662, 0x1101): "Hi.", (1662, 0x1102): "Added.", (1836, 0x2CA7): "Kept."})

    def test_import_vc_only(self):
        """tools/import_bsub.py: bsub_text.json's "_vc_only" keys normalised and sorted; the loader reads them."""
        import import_bsub as I
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "f.json"
            f.write_text(json.dumps({"_vc_only": ["632/1416", "631/1415", "631/1415"], "631/1415": "Fire Lance!"}))
            self.assertEqual(I.vc_only(f), ["631/1415", "632/1416"])
            f.write_text(json.dumps({"_vc_only": ["631/1415"], "631/1415": "Fire Lance!"}))
            self.assertEqual(bt.load_vc_only(f), {(631, 0x1415)})
            self.assertEqual(bt.load_texts(f), {(631, 0x1415): "Fire Lance!"})
            f.write_text(json.dumps({"631/1415": "x"}))
            self.assertEqual(I.vc_only(f), [])

    def test_committed_vc_only(self):
        """vpsub df48dcf: the 239 normal magic spell names are Voice Collection only, each with a text."""
        t, vc = bt.load_texts(), bt.load_vc_only()
        self.assertEqual(len(vc), 239)
        self.assertTrue(vc <= set(t))
        self.assertEqual(t[(631, 0x1415)], "Fire Lance!")

    def test_committed_text(self):
        t = bt.load_texts()
        self.assertGreater(len(t), 700)
        self.assertTrue(all(v and v == v.strip() for v in t.values()))


class TestEngineAndExe(unittest.TestCase):
    def fake_engine(self) -> bytes:
        rnd = random.Random(4)
        eng = bytearray(rnd.randrange(256) for _ in range(0x52000))
        for site, (_, orig) in bt.SITES.items():
            struct.pack_into("<I", eng, site - bt.ENGINE_BASE, jal(orig))
        return bytes(eng)

    def regions(self) -> list[tuple[int, bytes]]:
        """an image per engine region (sentinel first) and per EXE region"""
        rnd = random.Random(6)
        out = [(a, struct.pack("<I", L.SENT_MAGIC + i) + bytes(rnd.randrange(256) for _ in range(n - 8)))
               for i, (a, n) in enumerate(L.ENGINE)]
        return out + [(a, bytes(rnd.randrange(256) for _ in range(n))) for a, n in L.EXE]

    SYMS = {"play": 0x800431F4, "play_actor": 0x8004C968, "frame": 0x800236D0, "vsync_hook": 0x80013428}

    def test_engine_patch(self):
        from unittest import mock
        eng = self.fake_engine()
        out = bt.patch_engine(eng, self.SYMS)
        for site, (fn, _) in bt.SITES.items():
            self.assertEqual(struct.unpack_from("<I", out, site - bt.ENGINE_BASE)[0], jal(self.SYMS[fn]))
        with self.assertRaises(bt.BattleError):
            bt.patch_engine(out, self.SYMS)                # sites no longer hold the original calls
        slot = slz.compress(eng, 1)
        slot += bytes(-len(slot) % 2048 or 2048)          # (room for the re-encoded stream)
        blobs = self.regions()
        with mock.patch.object(L, "ENGINE_SHA1", L.digest(eng, bt.ENGINE_BASE, L.ENGINE)):
            new, used = bt.engine_slot(slot, blobs, self.SYMS)
        self.assertEqual(len(new), len(slot))
        self.assertLessEqual(used, len(slot))
        bt.verify_engine(slot, new, blobs, self.SYMS)
        with self.assertRaises(bt.BattleError):
            bt.verify_engine(slot, new, blobs, {**self.SYMS, "play": 0x800431F8})
        with self.assertRaises(bt.BattleError):           # the regions must hold the code they were made for
            bt.engine_slot(slot, blobs, self.SYMS)

    def fake_exe(self) -> bytes:
        rnd = random.Random(1)
        img = bytearray(rnd.randrange(256) for _ in range(0x1F800))
        struct.pack_into("<II", img, L.VSYNC - bt.EXE_BASE, *L.VSYNC_HEAD)
        hdr = bytearray(0x800)
        hdr[:8] = b"PS-X EXE"
        struct.pack_into("<4I", hdr, 0x10, 0x8001F7A8, 0, bt.EXE_BASE, len(img))
        return bytes(hdr + img)

    def test_install_exe(self):
        from unittest import mock
        exe, blobs = self.fake_exe(), self.regions()
        with mock.patch.object(L, "EXE_SHA1", L.digest(exe[0x800:], bt.EXE_BASE, L.EXE)):
            out = bt.install_exe(exe, blobs, self.SYMS)
        o = 0x800 + L.VSYNC - bt.EXE_BASE
        self.assertEqual(struct.unpack_from("<II", out, o), (0x08000000 | 0x80013428 >> 2 & 0x3FFFFFF, 0))
        bt.verify_exe(out, exe, blobs, self.SYMS)
        bad = bytearray(out)
        bad[0x900] ^= 1                                  # outside every region
        with self.assertRaises(bt.BattleError):
            bt.verify_exe(bytes(bad), exe, blobs, self.SYMS)
        with self.assertRaises(bt.BattleError):
            bt.install_exe(exe, blobs, self.SYMS)        # (real digest: not the fake's bytes)


def pieces(m) -> int:
    pts = {(y, x) for y, r in enumerate(m) for x, v in enumerate(r) if v}
    seen, n = set(), 0
    for p in pts:
        if p in seen:
            continue
        n += 1
        st = [p]
        while st:
            q = st.pop()
            if q in seen:
                continue
            seen.add(q)
            st += [(q[0] + a, q[1] + b) for a in (-1, 0, 1) for b in (-1, 0, 1) if (q[0] + a, q[1] + b) in pts]
    return n


class TestPackCopies(unittest.TestCase):
    """vpsub f607660 / 2bff4b3: records for lines played from a battle pack's own copy."""

    def test_item_records_in_item_spare(self):
        # a pack copy's record goes into its own item's zero bytes after the clip; no room -> skipped
        from types import SimpleNamespace as N
        from unittest import mock
        items = [N(offset=0x20, size=0x100), N(offset=0x120, size=0x30)]
        two = [N(), N()]                                   # two regions: not trimmable
        refs = [N(item=0, compressed=True, slz_type=0, obj=N(offset=0, length=0x80, samples=[N(sample_id=0x2E82)])),
                N(item=1, compressed=True, slz_type=0, obj=N(offset=0, length=0x18,
                                                             samples=[N(sample_id=0x2E84, regions=two)]))]
        es = [N(sid=0x2E82), N(sid=0x2E84)]
        with mock.patch("vpundub.assets.voice.parse_pack", lambda buf: items), \
                mock.patch.object(bt.B, "pack_record", lambda sub, names, es: b"R" * 0x20):
            out, far, msgs, placed, trims = bt.item_records(bytes(0x150), refs, es, None, None)
        at = 0x20 + bt.ITEM_HEAD + 0x80
        self.assertEqual(out[at:at + 0x20], b"R" * 0x20)
        self.assertEqual((far, placed, trims), (0x80, [(at, 0x20)], []))
        self.assertIn("cannot trim", msgs[1])
        self.assertIn("skipped", msgs[2])
        self.assertEqual(out[0x120:], bytes(0x30))

    def test_trim_clip_drops_tail_blocks(self):
        # the audio blocks before the silent end block go; the size field and the region end are lowered
        from types import SimpleNamespace as N
        audio = [bytes([0x00, 0x00]) + bytes([0x11 + k]) * 14 for k in range(5)]
        adpcm = b"".join(audio) + bytes([0x00, 0x07]) + bytes(14) + bytes(16)
        table = struct.pack("<HBBI", 0x2C, 0x14, 0, 0) + struct.pack("<HHHBB", 0x1E11, 0, 0, 0, 1)
        table += struct.pack("<IIIH", 0, 0, 96, 0xEE7F) + bytes(6) + b"\xff\xff\xff\xff" + bytes(4)
        size = len(table) + len(adpcm)
        body = struct.pack("<II", 8, 0) + struct.pack("<I", size) + table + adpcm
        obj = N(samples=[N(regions=[N(adpcm_length=96)])], adpcm_size=len(adpcm), script_end=8, size=size)
        out = bt.trim_clip(body, obj, 2)
        self.assertEqual(len(out), len(body))
        self.assertEqual(struct.unpack_from("<I", out, 8)[0], size - 32)
        self.assertEqual(struct.unpack_from("<I", out, 12 + 16 + 8)[0], 96 - 32)
        a = 12 + len(table)
        self.assertEqual(out[a:a + 48], b"".join(audio[:3]))
        self.assertEqual(out[a + 48:a + 50], b"\x00\x07")
        self.assertFalse(any(out[a + 64:]))

    def test_verify_record_slot_trim(self):
        # the build check takes the records and an exact trim, and rejects any other change
        from types import SimpleNamespace as N
        from unittest import mock
        before = bytes(range(64)) + bytes(64)
        after = bytearray(before)
        after[10:20] = b"T" * 10                          # "trimmed" clip bytes
        info = {"records": {5: [(100, 8)]}, "trims": {5: [(8, 16, 1, N())]}}
        with mock.patch.object(bt, "trim_clip", lambda body, obj, n: body[:2] + b"T" * 10 + body[12:]), \
                mock.patch.object(bt.B, "parse_record", lambda b: None):
            after[100:108] = b"RECORD!!"
            self.assertEqual(bt.verify_record_slot(info, 5)(b"", bytes(after), before), before)
            after[50] ^= 1
            with self.assertRaises(bt.BattleError):
                bt.verify_record_slot(info, 5)(b"", bytes(after), before)


class FakeFont:
    """Glyphs drawn as text, 12 rows, bit 15 = column 0 (the Font interface Snap uses)."""

    def __init__(self, glyphs: dict[str, list[str]]):
        self.chars = list(glyphs)
        self.widths = [len(g[0]) for g in glyphs.values()]
        self.data = [[sum(1 << (15 - x) for x, ch in enumerate(r) if ch == "#") for r in g] for g in glyphs.values()]

    def index(self, c: str) -> int:
        return self.chars.index(c) if c in self.chars else -1

    def rows(self, i: int) -> list[int]:
        return self.data[i]

    def layout(self, text):
        out, x = [], 0
        for c in text:
            out.append((self.index(c), x))
            x += self.widths[self.index(c)]
        return out


GLYPHS = {"y": ["......"] * 4 + ["#...#.", "#...#.", ".#.#..", ".#.#..", "..#...", "..#...", ".#....", "#....."],
          "x": ["......"] * 4 + ["#...#.", ".#.#..", "..#...", "..#...", ".#.#..", "#...#."] + ["......"] * 2}


def name_font() -> FakeFont:
    """GLYPHS plus a made-up 12-row glyph for every character of the speaker names (what header() needs)."""
    rnd = random.Random(5)
    chars = sorted(set("".join(B.name_prefix(n) for n in B.all_names())) - set(GLYPHS))
    g = dict(GLYPHS)
    for c in chars:
        w = 3 if c in " :'" else 6
        g[c] = ["." * w] * 2 + ["".join(rnd.choice(".#") for _ in range(w - 1)) + "." for _ in range(8)] + ["." * w] * 2
    return FakeFont(g)


def name_subset() -> F.Snap:
    return B.make_subset(name_font(), [B.name_prefix(n) for n in B.all_names()] + ["yx"])


class TestSnapFont(unittest.TestCase):
    def test_snap8_glyphs_stay_joined(self):
        font = FakeFont(GLYPHS)
        s = F.Snap(font, ["yx"], True, (2, 5, 1))
        for c in GLYPHS:
            shape = s.shape(font.index(c))
            self.assertEqual(len(shape), 8)
            self.assertLessEqual(pieces(shape), pieces(F.bits(font, font.index(c))), c)

    def test_touching_neighbours_get_a_gap(self):
        font = FakeFont({"I": ["..."] + ["###"] + [".#."] * 7 + ["###", "...", "..."],
                         "b": ["....."] * 2 + ["#...."] * 8 + ["....."] * 2})
        s = F.Snap(font, ["Ib"], True, (2, 5, 1))
        self.assertEqual(s.encode("Ib"), bytes([s.local[0], F.bsub.GAP, s.local[1]]))

    def test_snapped_rows_pack_to_one_bit(self):
        font = FakeFont(GLYPHS)
        s = F.Snap(font, ["yx"], True, (2, 5, 1))
        lines = F.bsub.glyph_rows(s)
        chunks = [x for x in lines if x.startswith("static const u16 grows")]      # GCHUNK glyphs each, in order
        self.assertEqual(lines[0], "#define GBITS 1")
        self.assertTrue(chunks)
        packed = [int(v, 16) for x in chunks
                  for v in x.split("= {", 1)[1].replace("{", "").replace("}", "").rstrip(";").split(",")]
        full = [r for g in s.rows() for r in g]
        self.assertEqual(len(packed), len(full))
        for p, r in zip(packed, full):
            self.assertEqual(sum(3 << (2 * k) for k in range(16) if p >> k & 1), r)

    def test_font_tables_match_header(self):
        """battle.font_bytes (what the build fills into the committed images) holds the header's gwidth and
        grows<k> values in order; split_header moves only those tables out of the header bsub.c sees."""
        s = name_subset()
        sidmap = B.sid_map({0x1106, 0x2900})
        hdr = bt.full_header(s, 0x25700, sidmap)
        fb = bt.font_bytes(s)

        def values(line):
            return [int(v, 0) for v in line.split("=", 1)[1].replace("{", " ").replace("}", " ").replace(";", " ")
                    .replace(",", " ").split()]
        lines = hdr.split("\n")
        grows = [ln for ln in lines if ln.startswith("static const u16 grows")]
        self.assertEqual(list(fb["gwidth"]), values(next(ln for ln in lines if " gwidth[" in ln)))
        self.assertEqual(list(struct.unpack(f"<{len(fb['grows']) // 2}H", fb["grows"])),
                         [v for ln in grows for v in values(ln)])
        code, data = bt.split_header(hdr)
        self.assertEqual(code, bt.code_header(s, 0x25700, sidmap))
        diff = [(a, b) for a, b in zip(lines, code.split("\n")) if a != b]
        self.assertEqual(len(diff), 1 + len(grows))
        self.assertTrue(all(bt.FONT_LINE.match(a) for a, _ in diff))
        for a, b in diff:                                  # declared with their dimensions, no value
            self.assertEqual(b, a.split("=")[0].replace("static const", "extern const").rstrip() + ";")
            self.assertIn(a.replace("static const", "const", 1), data.split("\n"))
        self.assertIn(f"#define NGLYPH {len(s.glyphs)}", data)
        pat = bt.split_header(hdr, pattern=True)
        self.assertEqual(pat[0], code)                     # the pattern file: same shapes, other values
        self.assertEqual([ln.split("=")[0] for ln in pat[1].split("\n")], [ln.split("=")[0] for ln in data.split("\n")])
        self.assertEqual([ln.count(",") for ln in pat[1].split("\n")], [ln.count(",") for ln in data.split("\n")])
        self.assertNotEqual(pat[1], data)
        self.assertIn("sidhead", hdr)
        self.assertIn(f"#define STATE {L.STATE:#x}u", hdr)


class TestRuntime(unittest.TestCase):
    def test_committed_images(self):
        meta = json.loads(bt.RT_JSON.read_text())
        data = bt.RT_BIN.read_bytes()
        self.assertEqual(sum(n for _, n in meta["regions"]), len(data))
        regs = {a: (k, n) for k, a, n in L.regions()}
        imgs, o = {}, 0
        for a, n in meta["regions"]:
            self.assertIn(a, regs)
            self.assertLessEqual(n, regs[a][1])
            imgs[a] = data[o:o + n]
            o += n
        for i, (a, _) in enumerate(L.ENGINE):            # every engine region has its sentinel
            self.assertEqual(struct.unpack_from("<I", imgs[a])[0], L.SENT_MAGIC + i)
        for _, at, n in meta["tables"]:                  # nothing from the disc's font is committed
            a = next(a for a in imgs if a <= at < a + len(imgs[a]))
            self.assertFalse(any(imgs[a][at - a:at - a + n]))
        self.assertEqual(meta["defines"], ["BOX_FILTER"])
        exe = [(a, n) for a, n in L.EXE]
        for fn in ("vsync_hook", "frame"):               # needed while the engine is not there
            self.assertTrue(any(a <= meta["syms"][fn] < a + n for a, n in exe), fn)

    @unittest.skipUnless(LLVM, "LLVM toolchain not installed")
    def test_runtime_compiles(self):
        """bsub.c compiles into the dead-code regions from a synthetic header (R3000 code, no hazards)."""
        s = name_subset()
        with tempfile.TemporaryDirectory() as td:
            blobs, syms, tables = bt.compile_runtime(Path(td), bt.full_header(s, 0x25700, B.sid_map({0x1106})),
                                                     ["BOX_FILTER"])
        regs = dict((a, n) for _, a, n in L.regions())
        self.assertTrue(all(a in regs and len(b) <= regs[a] for a, b in blobs))
        self.assertIn("vsync_hook", syms)
        self.assertIn("gwidth", tables)
        filled = bt.fill_tables([(a, bytes(len(b))) for a, b in blobs], [[k, *tables[k]] for k in
                                                                         bt._table_order(tables)], s)
        self.assertEqual(len(filled), len(blobs))

    @unittest.skipUnless(LLVM, "LLVM toolchain not installed")
    def test_code_does_not_depend_on_the_font_values(self):
        """The committed images' way (font tables a pattern, zeroed, filled from the subset) gives the images of
        a compile with the real tables: bsub.c sees only the tables' declarations."""
        s = name_subset()
        hdr = bt.full_header(s, 0x25700, B.sid_map({0x1106}))
        with tempfile.TemporaryDirectory() as td:
            real, syms, tables = bt.compile_runtime(Path(td) / "real", hdr, ["BOX_FILTER"])
            pat, syms2, tables2 = bt.compile_runtime(Path(td) / "pattern", hdr, ["BOX_FILTER"], pattern=True)
        self.assertEqual((syms, tables), (syms2, tables2))
        self.assertNotEqual(real, pat)
        zero = []
        for a, b in pat:
            b = bytearray(b)
            for at, n in tables.values():
                if a <= at < a + len(b):
                    b[at - a:at - a + n] = bytes(n)
            zero.append((a, bytes(b)))
        self.assertEqual(bt.fill_tables(zero, [[k, *tables[k]] for k in bt._table_order(tables)], s), real)


@need("us1")
class TestDisc(unittest.TestCase):
    def test_slot_layouts(self):
        """The US disc's engine call sites, dead-code regions, VSync head and engine flip are where battle.py and
        layout.py expect them."""
        from vpundub.build import DEFAULT_CUE, EXE_NAME, _archive, _open
        from vpundub.disc.iso9660 import parse
        us, _ = _archive(_open(Path(DEFAULT_CUE[("us", 1)])))
        eng = slz.decompress(us[bt.ENGINE_SLOT])
        bt.patch_engine(eng, TestEngineAndExe.SYMS)
        self.assertEqual(L.digest(eng, bt.ENGINE_BASE, L.ENGINE), L.ENGINE_SHA1)
        self.assertEqual(struct.unpack_from("<I", eng, 0x8005FE4C - bt.ENGINE_BASE)[0], jal(bt.VSYNC))
        exe = parse(_open(Path(DEFAULT_CUE[("us", 1)]))).read(EXE_NAME[1])
        self.assertEqual(L.digest(exe[0x800:], bt.EXE_BASE, L.EXE), L.EXE_SHA1)
        self.assertEqual(struct.unpack_from("<II", exe, 0x800 + bt.VSYNC - bt.EXE_BASE), L.VSYNC_HEAD)


class TestChainedLengths(unittest.TestCase):
    def test_chained_lengths(self):
        """A Japanese line split into pieces (JP 1811: 142d, then 142e 0x14 and 142f 0x0a vsyncs after the
        previous piece ends) is timed as a whole; a sync tag (0x270f) or a piece with its own text ends the
        chain. (vpsub tests/test_bsub.py test_chained_lengths.)"""
        from types import SimpleNamespace as NS
        from unittest import mock
        import vpundub.assets.voice as V
        tags = [0x270F, 0x14, 0x0A, 0x270F, 0x3E7, 0x10]
        sids = [0x142D, 0x142E, 0x142F, 0x1430, 0x1431, 0x1432]
        lens = {0x142D: 124, 0x142E: 76, 0x142F: 131, 0x1430: 80, 0x1431: 50, 0x1432: 40}
        texts = {0x142D, 0x1430, 0x1431, 0x1432}
        with mock.patch.object(V, "parse_pack", lambda buf: [NS(tag=t) for t in tags]), \
                mock.patch.object(V, "find_sounds", lambda slot, buf: [
                    NS(item=i, obj=NS(samples=[NS(sample_id=s)])) for i, s in enumerate(sids)]), \
                mock.patch.object(bt, "jp_lengths", lambda slot, buf: dict(lens)):
            out = bt.chained_lengths(1811, b"", texts.__contains__)
        self.assertEqual(out[0x142D], 124 + 0x14 + 76 + 0x0A + 131)
        self.assertEqual(out[0x1430], 80)                           # next item is a sync tag
        self.assertEqual(out[0x1431], 50)                           # 0x1432 has its own text

    def test_play_stretch(self):
        self.assertAlmostEqual(bt.PLAY_STRETCH, 1.084)
        self.assertEqual(bt.CHAIN_TAG, 0x100)


if __name__ == "__main__":
    unittest.main()
