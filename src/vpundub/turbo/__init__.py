"""Held-button turbo (TECHNICAL "Native turbo"): while L2 and R2 are both held, the game's frame waits are cut to a third.

``turbo.S`` (assembled into ``turbo.bin``, committed: the build needs no compiler; ``tools/turbo_stub.py``
reassembles / checks it) is written into a dead function of the boot executable (``BASE``; a region of
``subtitles.layout.EXE`` that the battle subtitle runtime does not use) and entered from PsyQ VSync's wait path
(``HOOK``: ``blez a0, 0x8001FE3C; nop`` becomes ``j turbo; nop``). The stub reads the pad itself and keeps no
state; without L2 + R2 held it runs the two replaced instructions, so the game behaves as before.
"""
from __future__ import annotations

import hashlib
import struct
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC, BIN = HERE / "turbo.S", HERE / "turbo.bin"
EXE_BASE = 0x80010000
BASE, ROOM = 0x80014B8C, 280            # dead function of the EXE (layout.EXE), unused by the battle runtime
DEAD_SHA1 = "8816d5117143818f06f51074c906bad57c6d7924"                    # SHA-1 of the region's bytes before the build (both discs)
HOOK = 0x8001FE1C
HOOK_ORIG = (0x18800007, 0)             # blez a0, 0x8001FE3C; nop
LINES = 263                             # scanlines per NTSC field (root counter 1 counts them)
PAD, MASK = 0x8002B6C8, 0x03            # pad 1 buffer; buttons high byte (PAD + 3): bit 0 L2, bit 1 R2


class TurboError(ValueError):
    pass


def jump(target: int) -> int:
    return 0x08000000 | target >> 2 & 0x3FFFFFF


def hook_words() -> tuple[int, int]:
    return jump(BASE), 0


def assemble(work: Path) -> bytes:
    """turbo.S linked at BASE (llvm-mc, ld.lld, llvm-objcopy)"""
    o, e, b = work / "turbo.o", work / "turbo.elf", work / "turbo.bin"
    subprocess.run(["llvm-mc", "-triple=mipsel", "-mcpu=mips1", "-filetype=obj", f"--defsym=LINES={LINES}",
                    str(SRC), "-o", str(o)], check=True)
    subprocess.run(["ld.lld", "-m", "elf32ltsmip", "-Ttext", hex(BASE), "-e", "turbo", str(o), "-o", str(e)],
                   check=True)
    subprocess.run(["llvm-objcopy", "-O", "binary", "-j", ".text", str(e), str(b)], check=True)
    return b.read_bytes()


def stub() -> bytes:
    code = BIN.read_bytes()
    if not code or len(code) % 4 or len(code) > ROOM:
        raise TurboError(f"turbo.bin: {len(code)} B does not fit the {ROOM} B region")
    return code


def _off(addr: int) -> int:
    return 0x800 + addr - EXE_BASE


def install(exe: bytes, used: list[tuple[int, int]] = ()) -> bytes:
    """the boot executable with the stub in its region and VSync's wait path jumping to it. ``used``: (address,
    size) of what the battle runtime wrote (must not touch the region)."""
    code = stub()
    if struct.unpack_from("<I", exe, 0x18)[0] != EXE_BASE:
        raise TurboError("EXE: unexpected load address")
    if any(a < BASE + ROOM and BASE < a + n for a, n in used):
        raise TurboError(f"the battle runtime uses the turbo region {BASE:#x}")
    o, h = _off(BASE), _off(HOOK)
    if hashlib.sha1(exe[o:o + ROOM]).hexdigest() != DEAD_SHA1:
        raise TurboError(f"EXE: region {BASE:#x} is not the dead function expected")
    if struct.unpack_from("<II", exe, h) != HOOK_ORIG:
        raise TurboError("EXE: VSync's wait path not as expected")
    out = bytearray(exe)
    out[o:o + len(code)] = code
    out[h:h + 8] = struct.pack("<II", *hook_words())
    return bytes(out)


def strip(out: bytes, ref: bytes) -> bytes:
    """``out`` checked to hold the stub and the hook, returned with both replaced by ``ref``'s bytes (the
    executable before ``install``), for the checks that know nothing of the turbo"""
    code = stub()
    o, h = _off(BASE), _off(HOOK)
    if out[o:o + len(code)] != code or out[o + len(code):o + ROOM] != ref[o + len(code):o + ROOM]:
        raise TurboError("executable: the turbo region does not hold the stub")
    if struct.unpack_from("<II", out, h) != hook_words():
        raise TurboError("executable: the turbo hook is missing")
    res = bytearray(out)
    res[o:o + ROOM] = ref[o:o + ROOM]
    res[h:h + 8] = ref[h:h + 8]
    return bytes(res)
