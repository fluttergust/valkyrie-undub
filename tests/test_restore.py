"""JP restorations (src/vpundub/restore.py): pack item swaps, title katakana routine, teleport routine;
the JP -> US relinker (src/vpundub/relink.py).

    PYTHONPATH=src python3 -m unittest tests.test_restore -v

The synthetic tests need no disc; the disc tests skip without the ROMs.
"""
from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from test_disc import need  # noqa: E402
from vpundub import relink, restore  # noqa: E402
from vpundub.archive import slz  # noqa: E402
from vpundub.assets.voice import parse_pack  # noqa: E402


def pack(items, tags=None):
    tags = tags or [3] * len(items)
    out = struct.pack("<II", len(items), 0)
    for t, it in zip(tags, items):
        out += struct.pack("<II", t, len(it))
    return out + b"".join(items)


def _arc(key, disc):
    from vpundub.build import DEFAULT_CUE, _archive, _open
    return _archive(_open(ROOT / DEFAULT_CUE[(key, disc)]))[0]


class TestSlotSet(unittest.TestCase):
    def test_all_and_selected(self):
        allslots = restore.slot_set()
        self.assertTrue({1, 6, 4723, 1521, 2013, 4767, 4793} <= allslots)
        self.assertTrue(set(restore.TELEPORT_SLOTS) <= allslots)
        self.assertEqual(len(allslots), 2 + 1 + 2 + 27 + len(restore.TELEPORT_SLOTS))
        self.assertEqual(restore.slot_set(["ending-text"]), {4723})
        self.assertEqual(restore.slot_set(["title-logo", "badrach"]), {6, 1521, 2013})
        self.assertEqual(restore.slot_set([]), set())


class TestSwap(unittest.TestCase):
    def test_only_named_items_change(self):
        us = pack([b"aaaa", b"bbbbbbbb", b"cccc"])
        jp = pack([b"AAAAAAAA", b"BBBB", b"CCCCCCCCCCCC"])
        out = restore.swap_items(us, jp, (1,))
        self.assertEqual(restore.restored_slots({5: us}, {9: jp}, swaps={5: (9, (1,))}, slot_swaps={}), {5: out})
        got = [out[i.offset:i.offset + i.size] for i in parse_pack(out)]
        self.assertEqual(got, [b"aaaa", b"BBBB", b"cccc"])
        self.assertEqual([i.tag for i in parse_pack(out)], [3, 3, 3])

    def test_layout_mismatch_rejected(self):
        with self.assertRaises(restore.RestoreError):
            restore.swap_items(pack([b"aaaa"], [3]), pack([b"aaaa"], [4]), (0,))
        with self.assertRaises(restore.RestoreError):
            restore.swap_items(b"\0" * 8, pack([b"aaaa"]), (0,))

    def test_verifier(self):
        us = pack([b"aaaa", b"bbbbbbbb"])
        jp = {9: pack([b"AAAA", b"BBBB"])}
        check = restore.verifier(jp, {5: (9, (0,))}, {})[5]
        check(us, restore.swap_items(us, jp[9], (0,)))
        with self.assertRaises(restore.RestoreError):
            check(us, us)                                           # not swapped
        with self.assertRaises(restore.RestoreError):
            check(us, restore.swap_items(us, jp[9], (0, 1)))        # too much swapped


    def test_whole_slot(self):
        us, jp = {5: b"u" * 8}, {9: b"j" * 6}
        new = restore.restored_slots(us, jp, swaps={}, slot_swaps={5: 9})
        self.assertEqual(new, {5: b"j" * 6})
        check = restore.verifier(jp, {}, {5: 9})[5]
        check(us[5], new[5])
        check(us[5], new[5] + b"\0" * 4)                            # sector padding
        with self.assertRaises(restore.RestoreError):
            check(us[5], us[5])
        with self.assertRaises(restore.RestoreError):
            restore.restored_slots(us, jp, {5: b"x"}, swaps={}, slot_swaps={5: 9})


def _lui(rt, v): return 15 << 26 | rt << 16 | v & 0xFFFF
def _addiu(rt, rs, v): return 9 << 26 | rs << 21 | rt << 16 | v & 0xFFFF
def _lw(rt, off, rs): return 35 << 26 | rs << 21 | rt << 16 | off & 0xFFFF
def _jal(a): return 3 << 26 | a >> 2 & 0x3FFFFFF
def _j(a): return 2 << 26 | a >> 2 & 0x3FFFFFF
def _code(*w): return struct.pack(f"<{len(w)}I", *w)


def _block(base, fn, var):
    """A small routine at `base`: calls `fn`, reads `var`, jumps inside itself, with a one-entry table."""
    return _code(_jal(fn), 0, _lui(2, (var + 0x8000) >> 16), _lw(3, var, 2), _j(base + 0x1C), 0,
                 _lui(4, (base + 0x20 + 0x8000) >> 16), _addiu(4, 4, base + 0x20), base + 0x10)


class TestRelink(unittest.TestCase):
    JP, US = 0x80089558, 0x800899B0

    def test_refs(self):
        c = _block(self.JP, 0x80059084, 0x8007EC98)
        self.assertEqual(relink.refs(c), [("j", 0, 0x80059084), ("hl", 2, 3, 0x8007EC98),
                                          ("j", 4, self.JP + 0x1C), ("hl", 6, 7, self.JP + 0x20),
                                          ("p", 8, self.JP + 0x10)])

    def test_learn_and_relink(self):
        """Learning from one pair gives the map that turns the JP block into the US block."""
        jp, us = _block(self.JP, 0x80059084, 0x8007EC98), _block(self.US, 0x80059180, 0x8007F0E0)
        self.assertEqual(relink.skeleton(jp), relink.skeleton(us))
        amap = {}
        self.assertTrue(relink.learn(jp, us, self.JP, self.US, amap))
        self.assertEqual(amap, {0x80059084: 0x80059180, 0x8007EC98: 0x8007F0E0})
        self.assertEqual(relink.relink(jp, self.JP, self.US, amap), us)
        votes = {}
        relink.learn_aligned(jp, us, self.JP, self.US, votes, min_run=4)
        self.assertEqual(relink.resolve(votes, self.JP, len(jp))[0], amap)

    def test_unknown_address_rejected(self):
        with self.assertRaises(relink.RelinkError):
            relink.relink(_block(self.JP, 0x80059084, 0x8007EC98), self.JP, self.US, {0x80059084: 0x80059180})

    def test_different_code_not_learnt(self):
        a = _block(self.JP, 0x80059084, 0x8007EC98)
        b = bytearray(_block(self.US, 0x80059180, 0x8007F0E0))
        struct.pack_into("<I", b, 4, 0x00021040)
        amap = {}
        self.assertFalse(relink.learn(a, bytes(b), self.JP, self.US, amap))
        self.assertEqual(amap, {})

    def test_low_half_carry(self):
        """An address whose low half is >= 0x8000 needs the high half one up for addiu, not for ori."""
        c = _code(_lui(2, 0x8008), _addiu(2, 2, 0x1000), _lui(3, 0x8008), 13 << 26 | 3 << 21 | 3 << 16 | 0x1000)
        out = struct.unpack("<4I", relink.relink(c, 0, 0, {0x80081000: 0x8007F000}))
        self.assertEqual([x & 0xFFFF for x in out], [0x8008, 0xF000, 0x8007, 0xF000])


class TestDisc(unittest.TestCase):
    @need("us2")
    @need("jp2")
    def test_swaps_on_disc(self):
        """Disc 2: every swap applies, the swapped items differ from US, and the slots still parse."""
        us, jp = _arc("us", 2), _arc("jp", 2)
        new = restore.restored_slots(us, jp)
        self.assertEqual(sorted(new), sorted([restore.TITLE_SLOT, *restore.ITEM_SWAPS, *restore.SLOT_SWAPS,
                                              *restore.TELEPORT_SLOTS, restore.BADRACH_SLOT,
                                              restore.BADRACH_VICTORY_SLOT]))
        for slot, jslot in restore.SLOT_SWAPS.items():
            self.assertTrue(slz.is_slz(us[slot]) and slz.is_slz(jp[jslot]))
            tim = slz.decompress(new[slot])
            self.assertEqual(struct.unpack_from("<II", tim), (0x10, 2))            # 16-bit TIM
            self.assertEqual(struct.unpack_from("<4H", tim, 12), (0, 0, 512, 480))
            self.assertNotEqual(new[slot], us[slot])
        checks = restore.verifier(jp)
        for slot in new:
            checks[slot](us[slot], new[slot])
        for slot, (jslot, items) in restore.ITEM_SWAPS.items():
            a, b = parse_pack(us[slot]), parse_pack(new[slot])
            self.assertEqual([i.tag for i in a], [i.tag for i in b])
            for n in items:
                self.assertNotEqual(us[slot][a[n].offset:a[n].offset + a[n].size],
                                    new[slot][b[n].offset:b[n].offset + b[n].size])

    @need("us1")
    @need("us2")
    def test_title_katakana(self):
        """Slot 1 (both discs): only the hook pair changes, the routine sits behind the module, and it ends
        with the two replaced instructions around `jr ra`; no instruction uses a register in the slot right
        after its load (MIPS I load delay)."""
        for disc in (1, 2):
            us = _arc("us", disc)
            old = slz.decompress(us[restore.TITLE_SLOT])
            new = slz.decompress(restore.title_slot(us[restore.TITLE_SLOT]))
            self.assertEqual(len(old), restore.TITLE_LEN)
            site = restore.TITLE_SITE
            self.assertEqual(new[:site], old[:site])
            self.assertEqual(new[site + 8:len(old)], old[site + 8:])
            hook = restore.TITLE_BASE + len(old)
            self.assertEqual(struct.unpack_from("<2I", new, site), (0x0C000000 | hook >> 2 & 0x3FFFFFF, 0))
            code = struct.unpack(f"<{(len(new) - len(old)) // 4}I", new[len(old):])
            self.assertEqual((code[-3], code[-2], code[-1]),
                             (restore.TITLE_SITE_OLD[0], 0x03E00008, restore.TITLE_SITE_OLD[1]))
            for a, b in zip(code, code[1:]):
                if a >> 26 == 35 and b:                              # lw rt, then a non-nop
                    rt = a >> 16 & 31
                    uses = {b >> 21 & 31, b >> 16 & 31} if b >> 26 in (0, 43, 40) else {b >> 21 & 31}
                    self.assertNotIn(rt, uses, hex(b))
            restore.verify_title_slot(us[restore.TITLE_SLOT], restore.title_slot(us[restore.TITLE_SLOT]))
            with self.assertRaises(restore.RestoreError):
                restore.verify_title_slot(us[restore.TITLE_SLOT], us[restore.TITLE_SLOT])

    @need("jp1")
    def test_katakana_matches_jp_code(self):
        """The sprite words are the ones the JP title module loads (lui/ori pairs at file 0x7C20..0x7C54)."""
        jp = slz.decompress(_arc("jp", 1)[restore.TITLE_SLOT])
        w = struct.unpack_from("<14I", jp, 0x7C20)
        pair = lambda hi, lo: (hi & 0xFFFF) << 16 | lo & 0xFFFF     # noqa: E731
        self.assertEqual(pair(w[0], w[1]), restore.KANA_UV_CLUT)
        self.assertEqual(pair(w[2], w[3]), restore.KANA_WH[1] << 16 | restore.KANA_WH[0])
        self.assertEqual(pair(w[12], struct.unpack_from("<I", jp, 0x7C74)[0]),
                         restore.KANA_XY[1] << 16 | restore.KANA_XY[0])

    @need("us1")
    @need("jp1")
    def test_teleport_routine(self):
        """The ten scene packs: the code item keeps its size, only the US routine's bytes change, the new
        routine is the JP one (same instructions once addresses are masked), every call and jump lands in
        the US engine or inside the routine, and the rest of the pack is untouched."""
        us, jp = _arc("us", 1), _arc("jp", 1)
        fn_len = restore.TELE_LEN + 4 * restore.TELE_TABLE
        for slot in restore.TELEPORT_SLOTS:
            n, old = restore._code_item(us[slot], slot)
            _, jpc = restore._code_item(jp[slot + 117], slot)
            new_pack = restore.teleport_pack(us[slot], us[slot], jp[slot + 117], slot)
            a, b = restore._items(us[slot], slot), restore._items(new_pack, slot)
            self.assertEqual([x for i, x in enumerate(a) if i != n], [x for i, x in enumerate(b) if i != n])
            new = b[n]
            t0 = restore._tele_find(jpc)
            self.assertEqual(len(new), len(old))
            self.assertEqual(new[:t0], old[:t0])
            self.assertEqual(new[t0 + restore.TELE_US_LEN:], old[t0 + restore.TELE_US_LEN:])
            self.assertFalse(any(new[t0 + fn_len:t0 + restore.TELE_US_LEN]))
            self.assertEqual(relink.skeleton(new[t0:t0 + restore.TELE_LEN]),
                             relink.skeleton(jpc[t0:t0 + restore.TELE_LEN]))
            lo, hi = restore.SCENE_BASE_US + t0, restore.SCENE_BASE_US + t0 + fn_len
            for r in relink.refs(new[t0:t0 + fn_len]):
                self.assertTrue(lo <= r[-1] <= hi or r[-1] in restore.TELEPORT_MAP.values(), hex(r[-1]))
            table = struct.unpack_from(f"<{restore.TELE_TABLE}I", new, t0 + restore.TELE_LEN)
            self.assertTrue(all(lo <= e < lo + restore.TELE_LEN for e in table))
            with self.assertRaises(restore.RestoreError):                # applied twice
                restore.teleport_pack(new_pack, us[slot], jp[slot + 117], slot)

    @need("us1")
    @need("jp1")
    def test_teleport_address_map(self):
        """TELEPORT_MAP against the discs: scene code that is the same in both builds gives every JP -> US address the routine needs, without a contradiction; and no
        other JP pack holds the routine."""
        us, jp = _arc("us", 1), _arc("jp", 1)
        amap, found = {}, []
        for slot in range(2100, 4800):
            try:
                cu, cj = restore._code_item(us[slot], slot)[1], restore._code_item(jp[slot + 117], slot)[1]
            except Exception:
                continue
            if slz.is_slz(cu) or slz.is_slz(cj) or len(cu) % 4 or len(cj) % 4:
                continue
            relink.learn(cj, cu, restore.SCENE_BASE_JP, restore.SCENE_BASE_US, amap)
            try:
                restore._tele_find(cj)
                found.append(slot)
            except restore.RestoreError:
                pass
        self.assertEqual(found, list(restore.TELEPORT_SLOTS))
        for j, u in restore.TELEPORT_MAP.items():
            self.assertEqual(amap.get(j), u, hex(j))

    @staticmethod
    def _battle_code(arc, slot):
        """{position: decompressed code} of a battle character pack ({} when the slot is none)."""
        try:
            data = arc[slot]
            pack = parse_pack(data) or []
        except Exception:
            return {}
        return {it.tag & 3: slz.decompress(data[it.offset:it.offset + it.size]) for it in pack
                if it.tag & ~3 == restore.BATTLE_CODE_TAG}

    @need("us1")
    @need("jp1")
    def test_badrach_pack(self):
        """Slot 1521: the four code items are the JP code with every reference moved to the US engine (the
        instructions and the block's own addresses unchanged), items 5 and 6 are JP, the rest is US."""
        us, jp = _arc("us", 1), _arc("jp", 1)
        new = restore.badrach_pack(us[restore.BADRACH_SLOT], us[restore.BADRACH_SLOT],
                                   jp[restore.BADRACH_JP_SLOT])
        u, j, o = (restore._items(d, 0) for d in (us[restore.BADRACH_SLOT], jp[restore.BADRACH_JP_SLOT], new))
        us_engine = set(restore.BATTLE_MAP.values())
        for k in range(4):
            base = restore.BATTLE_BASE + k * restore.BATTLE_STEP
            cj, co = slz.decompress(j[k]), slz.decompress(o[k])
            self.assertEqual(relink.skeleton(cj), relink.skeleton(co))
            rj, ro = relink.refs(cj), relink.refs(co)
            self.assertEqual(len(rj), len(ro))
            for a, b in zip(rj, ro):
                if base <= a[-1] < base + restore.BATTLE_STEP:
                    self.assertEqual(a, b)
                else:
                    self.assertEqual(b[-1], restore.BATTLE_MAP[a[-1]])
                    self.assertIn(b[-1], us_engine)
        # every item starts on a 4-byte boundary (an item at an odd address hangs the battle intro)
        self.assertEqual([it.offset % 4 for it in restore.parse_pack(new)], [0] * 8)
        self.assertEqual(o[4], u[4])
        self.assertEqual((o[5], o[6]), (j[5], j[6]))
        self.assertNotEqual((u[5], u[6]), (j[5], j[6]))
        self.assertEqual(o[7], u[7])
        with self.assertRaises(restore.RestoreError):           # applied twice
            restore.badrach_pack(new, us[restore.BADRACH_SLOT], jp[restore.BADRACH_JP_SLOT])

    @need("us1")
    @need("jp1")
    def test_badrach_victory_sheet(self):
        """Slot 2013 (the sheet loaded at the win) becomes JP 2136: the JP victory animations 70 and 71 take
        their sheet sprites from it (each fits inside the sheet; the US sheet is laid out for the US frames)."""
        us, jp = _arc("us", 1), _arc("jp", 1)
        new = restore.restored_slots(us, jp, names=["badrach"])
        self.assertEqual(sorted(new), [restore.BADRACH_SLOT, restore.BADRACH_VICTORY_SLOT])
        self.assertEqual(new[restore.BADRACH_VICTORY_SLOT], bytes(jp[restore.BADRACH_VICTORY_JP_SLOT]))
        self.assertEqual(len(us[restore.BADRACH_VICTORY_SLOT]), len(jp[restore.BADRACH_VICTORY_JP_SLOT]))
        sys.path.insert(0, str(ROOT / "tools"))
        import battle_sprites as bs
        jp_anims = bs.animations(bs.items(jp[restore.BADRACH_JP_SLOT])[bs.TAG_ANIM])
        sheet = bs.sheets(bs.items(new[restore.BADRACH_VICTORY_SLOT])[bs.TAG_SHEETS])
        us_sheet = bs.sheets(bs.items(us[restore.BADRACH_VICTORY_SLOT])[bs.TAG_SHEETS])
        parts = {(p["src"], p["w"], p["h"]) for a in (70, 71) for r in jp_anims[a] for p in bs.parts(r)
                 if p["flags"] & 0x2000}
        self.assertEqual(len(sheet), 1)
        self.assertEqual(max(o + w * h // 2 for o, w, h in parts), len(sheet[0]))   # the last sprite ends the sheet
        self.assertNotEqual([len(x) for x in us_sheet], [len(sheet[0])])
        checks = restore.verifier(jp, names=["badrach"])
        checks[restore.BADRACH_VICTORY_SLOT](us[restore.BADRACH_VICTORY_SLOT], new[restore.BADRACH_VICTORY_SLOT])

    @need("us1")
    @need("jp1")
    def test_badrach_address_map(self):
        """BATTLE_MAP against the discs: the battle code of all character packs (JP slot = US slot + 123),
        aligned, gives one US address for every JP address Badrach's code uses, and code that is the same
        in both builds never contradicts it."""
        us, jp = _arc("us", 1), _arc("jp", 1)
        votes, exact = {}, {}
        for slot in range(1488, 1526):
            cu, cj = self._battle_code(us, slot), self._battle_code(jp, slot + 123)
            for k in cu:
                if k not in cj or len(cu[k]) % 4 or len(cj[k]) % 4:
                    continue
                base = restore.BATTLE_BASE + k * restore.BATTLE_STEP
                relink.learn(cj[k], cu[k], base, base, exact)
                relink.learn_aligned(cj[k], cu[k], base, base, votes)
        for j, u in restore.BATTLE_MAP.items():
            self.assertEqual(dict(votes[j]), {u: votes[j][u]}, hex(j))
            self.assertEqual(exact.get(j, u), u, hex(j))

    @need("us1")
    @need("jp1")
    def test_ending_text_screen(self):
        """Ending A text screen: the US script gains the 7 JP words, one string and its glyphs; everything
        else is the US script with calls/jumps behind the place moved on by 7; the new string draws the
        same pixels as the JP string."""
        us, jp = _arc("us", 1), _arc("jp", 1)
        n = restore.ENDING_SCRIPT_ITEM
        u = restore._items(us[restore.ENDING_SLOT], 0)[n]
        j = restore._items(jp[restore.ENDING_JP_SLOT], 0)[n]
        for x in (u, j):                                           # the parsers are lossless
            self.assertEqual(restore.Script(slz.decompress(x, 0)).encode(), slz.decompress(x, 0))
            self.assertEqual(restore.Font(slz.decompress(x, 1)).encode(), slz.decompress(x, 1))
        new = restore.ending_script(u, j)
        self.assertEqual(len(slz.blocks(new)), 2)
        su, sj, sn = (restore.Script(slz.decompress(x, 0)) for x in (u, j, new))
        fu, fj, fn = (restore.Font(slz.decompress(x, 1)) for x in (u, j, new))
        at = restore.ENDING_US_AT
        self.assertEqual(sn.strings[:-1], su.strings)
        self.assertEqual(fn.bitmaps[:len(fu.bitmaps)], fu.bitmaps)
        self.assertEqual(bytes(fn.widths[:len(fu.widths)]), bytes(fu.widths))
        self.assertEqual(len(fn.widths) % 4, 0)        # bitmaps stay halfword aligned (an odd count froze the ending)
        self.assertEqual(len(sn.code), len(su.code) + 7)
        self.assertEqual(sn.head[2], su.head[2] + 7 if su.head[2] >= at else su.head[2])
        self.assertEqual(sn.head[5:], su.head[5:])
        ins = sn.code[at:at + 7]
        want = list(sj.code[restore.ENDING_JP_AT:restore.ENDING_JP_AT + 7])
        want[4] = restore.OP_PUSH << 24 | len(su.strings)
        self.assertEqual(ins, want)
        moved = 0
        for a, b in zip(su.code, sn.code[:at] + sn.code[at + 7:]):
            if a >> 24 in (restore.OP_CALL, restore.OP_JUMP, restore.OP_JUMP_IF) and a & 0xFFFFFF >= at:
                self.assertEqual(b, a + 7)
                moved += 1
            else:
                self.assertEqual(b, a)
        self.assertGreater(moved, 0)

        def pixels(script, font, idx):
            return [(v, ) if k == "code" else (font.widths[v - 1], font.bitmaps[v - 1])
                    for k, v in restore._string_tokens(script.strings[idx])]
        self.assertEqual(pixels(sn, fn, -1), pixels(sj, fj, restore.ENDING_JP_STRING))
        # the whole slot: rebuilt, verified, and not applicable twice
        slots = restore.restored_slots(us, jp)
        restore.verifier(jp)[restore.ENDING_SLOT](us[restore.ENDING_SLOT], slots[restore.ENDING_SLOT])
        with self.assertRaises(restore.RestoreError):
            restore.ending_pack(slots[restore.ENDING_SLOT], us[restore.ENDING_SLOT], jp[restore.ENDING_JP_SLOT])


class TestScript(unittest.TestCase):
    def _script(self, code, strings):
        blob = b"".join(strings)
        offs, o = [], 0
        for st in strings:
            offs.append(o)
            o += len(st)
        return (struct.pack("<7I", 4 * len(code), 0, 2, len(strings), len(blob), 5, 6)
                + struct.pack(f"<{len(code)}I", *code) + struct.pack(f"<{len(offs)}H", *offs) + blob)

    def test_insert_moves_targets(self):
        code = [0x12000005, 0x14000003, 0x15000001, 0x16000004, 0xBE000000]
        sc = restore.Script(self._script(code, [b"a\0", b"bc\0"]))
        sc.insert(2, [0x12000007])
        self.assertEqual(sc.code, [0x12000005, 0x14000004, 0x12000007, 0x15000001, 0x16000005, 0xBE000000])
        self.assertEqual(sc.head[2], 3)                            # the entry point moved too
        back = restore.Script(sc.encode())
        self.assertEqual((back.code, back.strings), (sc.code, sc.strings))

    def test_jump_onto_insertion_point_rejected(self):
        sc = restore.Script(self._script([0x15000001, 0xBE000000], [b"\0"]))
        with self.assertRaises(restore.RestoreError):
            sc.insert(1, [0x12000000])

    def test_string_tokens(self):
        t = restore._string_tokens(bytes([0x85, 0x80, 0x83, 0x80, 8, 5, 0x8B, 2, 0x91, 0x80, 1, 2, 0x80, 0x80, 0]))
        self.assertEqual(t, [("code", b"\x85\x80"), ("code", b"\x83\x80\x08"), ("glyph", 5), ("glyph", 267),
                             ("code", b"\x91\x80\x01\x02"), ("code", b"\x80\x80")])

class Selection(unittest.TestCase):
    def test_names(self):
        self.assertEqual(restore.selection(None), set(restore.RESTORATIONS))
        self.assertEqual(restore.selection([]), set())
        with self.assertRaises(restore.RestoreError):
            restore.selection(["badrach", "nope"])

    def test_tables(self):
        item, whole, sel = restore._tables(None, None, ["title-logo", "badrach"])
        self.assertEqual(item, {6: restore.ITEM_SWAPS[6]})
        self.assertEqual(whole, {})
        self.assertEqual(sel, {"title-logo", "badrach"})
        item, whole, sel = restore._tables(None, None, None)
        self.assertEqual(item, restore.ITEM_SWAPS)
        self.assertEqual(whole, restore.SLOT_SWAPS)
        # explicit tables: no code restorations
        self.assertEqual(restore._tables({5: (9, (1,))}, None, None), ({5: (9, (1,))}, {}, set()))

    def test_verifier_slots(self):
        self.assertEqual(restore.verifier({}, names=[]), {})
        self.assertEqual(set(restore.verifier({}, names=["ending-text"])), {restore.ENDING_SLOT})
        self.assertEqual(set(restore.verifier({}, names=["teleport"])), set(restore.TELEPORT_SLOTS))
        self.assertEqual(set(restore.verifier({}, names=["disc-change"])), set(restore.SLOT_SWAPS))


if __name__ == "__main__":
    unittest.main()
