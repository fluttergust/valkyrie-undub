"""The held-button turbo stub (vpundub.turbo): layout, encoding, and what it does, run on a small MIPS I model.

    PYTHONPATH=src python3 -m unittest tests.test_turbo -v
"""
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from vpundub import turbo as T  # noqa: E402
from vpundub.subtitles import layout as L  # noqa: E402

COUNTER = 0x1F801110            # root counter 1 (where D_8002BF60 points)
EXITS = {0x8001FEC4: "turbo", 0x8001FE3C: "wait0", 0x8001FE24: "waitn"}


class Cpu:
    """the instructions turbo.S uses, with branch delay slots and the R3000's load delay (a loaded value read by
    the very next instruction is an error)"""

    def __init__(self, code: bytes, mem: dict, a0: int, s1: int, tick: int = 1):
        self.code, self.mem, self.tick = code, mem, tick
        self.r = [0] * 32
        self.r[4], self.r[17] = a0, s1
        self.counter = mem.pop("counter")
        self.reads = 0

    def load(self, addr: int, size: int) -> int:
        if addr == COUNTER:
            self.reads += 1
            self.counter = (self.counter + self.tick) & 0xFFFF
            return self.counter
        return int.from_bytes(bytes(self.mem[addr + i] for i in range(size)), "little")

    def run(self, limit: int = 200000) -> str:
        pc, target, fresh = T.BASE, None, None
        for _ in range(limit):
            if pc in EXITS:
                return EXITS[pc]
            w = struct.unpack_from("<I", self.code, pc - T.BASE)[0]
            op, rs, rt, rd, sh, fn = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w >> 6 & 31, w & 63
            imm = w & 0xFFFF
            simm = imm - 0x10000 if imm & 0x8000 else imm
            r, nxt, loaded = self.r, None, None
            reads = {0: (rs, rt), 1: (rs,), 4: (rs, rt), 5: (rs, rt), 7: (rs,), 2: ()}.get(op, (rs,))
            if op == 0 and fn in (0, 2):
                reads = (rt,)
            if fresh is not None and fresh in reads and fresh != 0:
                raise AssertionError(f"load delay: {pc:#x} reads r{fresh}")
            if op == 0 and fn == 0:
                r[rd] = r[rt] << sh & 0xFFFFFFFF
            elif op == 0 and fn == 2:
                r[rd] = r[rt] >> sh
            elif op == 0 and fn in (0x21, 0x25):                    # addu / or (move)
                r[rd] = (r[rs] + r[rt]) & 0xFFFFFFFF if fn == 0x21 else r[rs] | r[rt]
            elif op == 0 and fn == 0x23:
                r[rd] = (r[rs] - r[rt]) & 0xFFFFFFFF
            elif op == 0 and fn == 0x2B:
                r[rd] = int(r[rs] < r[rt])
            elif op == 2:
                nxt = pc & 0xF0000000 | (w & 0x3FFFFFF) << 2
            elif op in (4, 5):
                if (r[rs] == r[rt]) == (op == 4):
                    nxt = pc + 4 + simm * 4
            elif op == 1 and rt == 0:                               # bltz
                if r[rs] & 0x80000000:
                    nxt = pc + 4 + simm * 4
            elif op == 7:
                if 0 < r[rs] < 0x80000000:
                    nxt = pc + 4 + simm * 4
            elif op == 9:
                r[rt] = (r[rs] + simm) & 0xFFFFFFFF
            elif op == 0xC:
                r[rt] = r[rs] & imm
            elif op == 0xD:
                r[rt] = r[rs] | imm
            elif op == 0xE:
                r[rt] = r[rs] ^ imm
            elif op == 0xF:
                r[rt] = imm << 16
            elif op in (0x23, 0x24):
                r[rt] = self.load((r[rs] + simm) & 0xFFFFFFFF, 4 if op == 0x23 else 1)
                loaded = rt
            else:
                raise AssertionError(f"{pc:#x}: instruction {w:#010x} not modelled")
            r[0] = 0
            fresh = loaded
            pc, target = (target, None) if target is not None else (pc + 4, nxt)
            if target is None and nxt is not None:
                target = nxt
        raise AssertionError("the stub did not leave")


DRV = 0x800964B4                # the sound driver: busy flags +0x10DC, 8 tracks of 0x34 B at +0x112C
FLAGS, TRACKS = DRV + 0x10DC, DRV + 0x112C


def pad(status=0, ident=0x73, high=0xFF, last=1000, now=1000, flags=0, tracks=()):
    """tracks: (number, on word, id word) of the driver tracks that are not idle"""
    m = {T.PAD: status, T.PAD + 1: ident, T.PAD + 2: 0xFF, T.PAD + 3: high, "counter": now}
    m.update({a: 0 for a in range(FLAGS, TRACKS + 8 * 0x34)})
    for i, b in enumerate(struct.pack("<I", flags)):
        m[FLAGS + i] = b
    for t, on, ident_ in tracks:
        for i, b in enumerate(struct.pack("<II", on, ident_)):
            m[TRACKS + t * 0x34 + i] = b
    for i, b in enumerate(struct.pack("<II", COUNTER, last)):
        m[0x8002BF60 + i] = b
    return m


class TurboStub(unittest.TestCase):
    def setUp(self):
        self.code = T.stub()

    def run_stub(self, a0, s1, tick=1, **kw):
        last = kw.setdefault("last", 1000)
        kw.setdefault("now", (last + s1) & 0xFFFF)
        cpu = Cpu(self.code, pad(**kw), a0, s1, tick)
        return cpu.run(), (cpu.counter - last) & 0xFFFF, cpu.reads

    def test_fits_and_is_mips1(self):
        self.assertLessEqual(len(self.code), T.ROOM)
        self.assertEqual(L.not_mips1(self.code), [])
        self.assertIn((T.BASE, T.ROOM), L.EXE)                      # a dead function the battle runtime may use:
        self.assertEqual(T.hook_words(), (0x08000000 | T.BASE >> 2 & 0x3FFFFFF, 0))   # install() checks it does not
        self.assertEqual((T.PAD & 0xFFFF) - 0x10000, -0x4938)
        self.assertEqual(T.MASK, 3)

    def test_committed_bin_is_the_source(self):
        if not all(shutil.which(x) for x in ("llvm-mc", "ld.lld", "llvm-objcopy")):
            self.skipTest("no LLVM")
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(T.assemble(Path(t)), self.code)

    def test_not_held_is_the_original_code(self):
        for kw in ({}, {"high": 0xFE}, {"high": 0xFD}, {"high": 0xFE, "ident": 0x41}, {"high": 0xFD, "ident": 0x41},
                   {"high": 0xFC, "status": 0xFF}, {"high": 0xFC, "ident": 0x23}, {"high": 0xFC, "ident": 0x12},
                   {"high": 0xFC, "ident": 0x63}, {"high": 0x03}):  # one of the two only, other devices, all the rest
            self.assertEqual(self.run_stub(0, 100, **kw)[0], "wait0", kw)
            self.assertEqual(self.run_stub(2, 100, **kw)[0], "waitn", kw)
            self.assertEqual(self.run_stub(2, 100, **kw)[2], 0)      # no wait of its own

    def test_held_waits_a_third(self):
        for low in ((0xFC, 0x73), (0xFC, 0x41), (0x00, 0x41)):       # L2 + R2: DualShock, digital pad, with others
            for a0, s1, fields in ((0, 50, 1), (0, 263, 1), (0, 264, 2), (0, 600, 3), (2, 50, 2), (2, 300, 2),
                                   (2, 530, 3), (4, 10, 4), (8, 10, 8)):
                where, elapsed, _ = self.run_stub(a0, s1, high=low[0], ident=low[1])
                want = max(s1 + 1, -(-fields * T.LINES // 3))        # (one more tick: the stub's first read)
                self.assertEqual((where, elapsed), ("turbo", want), (low, a0, s1))

    def test_counter_wraps(self):
        where, elapsed, _ = self.run_stub(0, 10, high=0xFC, last=0xFFF0)
        self.assertEqual((where, elapsed), ("turbo", 88))

    def test_no_load_delay_hazard_on_any_path(self):
        for a0 in (0, 2, 3):
            for kw in ({}, {"high": 0xFC}, {"high": 0xFC, "ident": 0x41}, {"ident": 0x41}, {"ident": 0x23}, {"status": 1}):
                self.run_stub(a0, 400, tick=7, **kw)                  # Cpu raises on a hazard

    def test_no_turbo_while_a_voice_clip_plays(self):
        held = {"high": 0xFC}
        clip, bank = 0x800F75A8, 0x48                               # a clip's address / a bank sound id
        for t in range(8):                                           # a clip on any track: the original wait
            self.assertEqual(self.run_stub(0, 100, tracks=[(t, 0x801F99E8, clip)], **held)[0], "wait0", t)
            self.assertEqual(self.run_stub(2, 100, tracks=[(t, 0x801F99E8, clip)], **held)[0], "waitn", t)
        for flags in (0x00000300, 0x00010000, 0x00040000, 1):       # upload in flight, stream starting / running
            self.assertEqual(self.run_stub(0, 100, flags=flags, **held)[0], "wait0", flags)
        every = [(t, 0x801F99E8, bank + t) for t in range(8)]        # bank sounds on every track: turbo
        self.assertEqual(self.run_stub(0, 100, tracks=every, **held)[0], "turbo")
        self.assertEqual(self.run_stub(0, 100, tracks=[(3, 0, clip)], **held)[0], "turbo")   # a track that is off
        self.assertEqual(self.run_stub(0, 100, tracks=[(7, 1, clip)])[0], "wait0")           # not held: as before

    def test_driver_addresses(self):
        w = struct.unpack(f"<{len(self.code) // 4}I", self.code)
        self.assertIn(0x3C0E8009, w)                                 # lui t6, 0x8009
        self.assertIn(0x8DCD0000 | (FLAGS & 0xFFFF), w)              # lw t5, flags
        self.assertIn(0x25CF0000 | (TRACKS & 0xFFFF), w)             # addiu t7, t6, track 0
        self.assertIn(0x25D80000 | ((TRACKS + 8 * 0x34) & 0xFFFF), w)


class TurboInstall(unittest.TestCase):
    def exe(self):
        from vpundub.build import DEFAULT_CUE, EXE_NAME, _open, parse
        cue = ROOT / DEFAULT_CUE[("us", 1)]
        if not cue.exists():
            self.skipTest("no US disc")
        return parse(_open(cue)).read(EXE_NAME[1])

    def test_install_and_strip(self):
        exe = self.exe()
        out = T.install(exe)
        diff = [i for i in range(len(exe)) if exe[i] != out[i]]
        o, h = T._off(T.BASE), T._off(T.HOOK)
        self.assertTrue(all(o <= i < o + len(T.stub()) or h <= i < h + 8 for i in diff))
        self.assertEqual(T.strip(out, exe), exe)
        with self.assertRaises(T.TurboError):
            T.strip(exe, exe)
        with self.assertRaises(T.TurboError):
            T.install(out)                                           # twice
        with self.assertRaises(T.TurboError):
            T.install(exe, [(T.BASE + 16, 8)])                       # the battle runtime in the region


if __name__ == "__main__":
    unittest.main()
