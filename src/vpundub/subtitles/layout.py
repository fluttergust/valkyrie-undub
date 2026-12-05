"""Layout of the battle-subtitle runtime (from vpsub; TECHNICAL "Static layout"): bsub.c in code that
never runs, on the disc; nothing in the BIOS kernel area (which the PSP's PS1 emulator overwrites).

- ``ENGINE``: dead functions of the battle engine (slot 1490 at 0x8002F824; adjacent ones merged). Present while
  the engine is loaded. Each region starts with a sentinel word (``SENT_MAGIC + index``): the VSync hook only calls
  into the engine when every sentinel is there, so a module loaded over the engine (always from its base on) or an
  engine still being read is never entered.
- ``EXE``: dead functions of the boot executable (always present): the VSync hook and what it needs, constants.

``pack()`` puts the object's sections (one per function / variable: -ffunction-sections -fdata-sections) into the
regions, ``script()`` writes the linker script for that, ``compile()`` does both and returns the bytes per region.
"""
from __future__ import annotations

import hashlib
import struct
import subprocess
from pathlib import Path

ENGINE_BASE = 0x8002F824
# (start, size): tools/deadcode.py --overlay battle (no reference anywhere) and never run in the 58 battles of
# both test movies (tools/lua/poison.lua, build/runs/po9_*)
ENGINE = [(0x800305C4, 96), (0x80032210, 176), (0x80038190, 72), (0x800431F0, 1008), (0x8004C964, 80),
          (0x8004C9BC, 612), (0x8004D790, 112), (0x800567C8, 668), (0x80066150, 580), (0x8006EF28, 316),
          (0x80079A48, 784), (0x8007A74C, 956), (0x8007AC7C, 100), (0x8007AD3C, 128)]
# tools/deadcode.py (EXE) and never run in either whole test movie (tools/poisonall.sh, build/runs/pex_*).
# 0x800236D0: the dead libgpu block after the options block (options.py); LoadImage2 ends where that begins.
EXE = [(0x80013304, 104), (0x80013428, 280), (0x80014B8C, 280), (0x8001A398, 120), (0x8001BDFC, 168),
       (0x8001C1A8, 100), (0x8001EE28, 128), (0x8001F9D0, 140), (0x80021298, 264), (0x80021BF0, 64),
       (0x80021CD4, 504), (0x800235D4, 236), (0x800236D0, 796), (0x8002757C, 428)]
ENGINE_SHA1 = "6fb541240a5510b8f9db359fbb37eaaf03222313"     # digest() of the regions before the build
EXE_SHA1 = "040ad3446afdb023c178594300f348f54ac02982"        # (the same on both discs, undub or original)
# vptrans' held-button turbo (vpundub.turbo, in the undub since vptrans f0e4704) lives in this EXE region, which the
# runtime leaves free: with it there the region is neither checked nor written (TURBO_REST_SHA1: the others).
TURBO = (0x80014B8C, 280)
TURBO_REST_SHA1 = "12cfb541b2fc580db92b5857cbd062bd1ef65b23"
SENT_MAGIC = 0x56500000


class LayoutError(ValueError):
    pass


# bsub.c's `struct state` (everything the runtime writes; about 0.9 KB): the unused low end of the stack's
# room, 0x801FE000..0x801FEC00 (zero in every frame of all 58 TAS battles and their results screens,
# tools/ramwatch.sh; the stack's deepest return address seen is above 0x801FF900). Not 0x801EBD00: also zero
# throughout, but the results screen reads it and hangs on our data (TECHNICAL "State out of the code").
# Not the first 0x9A bytes either: the game's heap ends at 0x801FE000 with the 0x3000-byte music sequence buffer
# (block 0x801FAFF0), and song 0x4F (slot 2288, 0x309A B; the only one over 0x3000) is loaded over its end, up to
# 0x801FE09A. With the state at 0x801FE000 that song and the state overwrote each other (PSP hang after the
# ending A FMV, D30). MUSIC_END is the lowest address allowed (tests).
MUSIC_BUF, MUSIC_MAX = 0x801FB000, 0x309A
MUSIC_END = MUSIC_BUF + MUSIC_MAX
STATE_ROOM = (0x801FE100, 0x801FEC00)
STATE = 0x801FE100
STATE_V = STATE + 8                       # the voices (tools/lua/subshots.lua SUBSHOTS_V)
VSYNC = 0x8001FDA0
VSYNC_HEAD = (0x3C028003, 0x8C42BF5C)      # lui v0,0x8003; lw v0,-0x40A4(v0): run by bsub.c vsync0 instead
# return addresses of the frame flips (`jal VSync` with a0 = 0, then PutDispEnv / DrawOTag): the engine, the Great
# Magic overlay, slot 1491's battle overlay, the results screens 1989 / 1990 (two) / 1991. No other VSync call of
# these modules returns to one of them (checked over all six; tests/test_layout.py has the list).
FLIPS = (0x8005FE54, 0x80088A90, 0x8009CA10, 0x8009A5F0, 0x80099E58, 0x8009C0C4, 0x80099CCC)


def regions() -> list[tuple[str, int, int]]:
    """[(kind, start, size)], kind "exe" or "eng"; an engine region's first word is its sentinel"""
    return [("exe", a, n) for a, n in EXE] + [("eng", a, n) for a, n in ENGINE]


def header() -> str:
    """Lines for bsubdata.h: the sentinels and the flip test"""
    return "\n".join([
        "#define SENTS " + ",".join(f"(const u32 *){a:#x}u" for a, _ in ENGINE),
        f"#define SENT_MAGIC {SENT_MAGIC:#x}u",
        f"#define STATE {STATE:#x}u",
        f"#define STATE_END {STATE_ROOM[1]:#x}u",
        "#define FLIP(ra) (" + " || ".join(f"(ra) == {r:#x}u" for r in FLIPS) + ")", ""])


def sections(obj: Path) -> list[tuple[str, int]]:
    """[(name, size)] of the object's loadable sections, sizes rounded up to words"""
    out = []
    text = subprocess.run(["llvm-size", "-A", str(obj)], check=True, capture_output=True, text=True).stdout
    for line in text.splitlines():
        f = line.split()
        if len(f) == 3 and f[0].startswith((".text", ".rodata", ".data", ".bss", ".exe", ".sbss", ".sdata")) \
                and int(f[1]):
            if f[0] in (".text", ".data", ".bss"):         # (empty in the object; script() discards them)
                raise LayoutError(f"layout: {f[0]} holds {f[1]} B: not in a section of its own")
            out.append((f[0], int(f[1]) + 3 & ~3))
    return out


def exe_only(name: str) -> bool:
    return name.startswith(".exe")          # needed while the engine is not there


def pack(secs: list[tuple[str, int]], limit: int = 20000) -> dict[int, list[str]]:
    """{region start: [section names]}. The EXE-only sections first (each into the fullest EXE region holding it).
    Then, repeatedly: the largest section left goes into the smallest open region that holds it, the rest of that
    region is filled as well as the sections left allow (subset sum), and the region is closed; if sections are
    left over in the end, the search goes back and tries the next larger region (depth first, at most ``limit``
    steps). Deterministic. LayoutError if nothing fits."""
    regs = regions()
    free = {a: n - (4 if k == "eng" else 0) for k, a, n in regs}
    out: dict[int, list[str]] = {a: [] for a in free}
    for name, n in sorted((s for s in secs if exe_only(s[0])), key=lambda s: (-s[1], s[0])):
        fits = [a for k, a, _ in regs if k == "exe" and free[a] >= n]
        if not fits:
            raise LayoutError(f"layout: no EXE region for {name} ({n} B)")
        a = min(fits, key=lambda a: (free[a], a))
        out[a].append(name)
        free[a] -= n
    items = sorted((s for s in secs if not exe_only(s[0])), key=lambda s: (-s[1], s[0]))
    steps = 0

    def go(rest: tuple[int, ...], opened: tuple[int, ...]) -> list[tuple[int, tuple[int, ...]]] | None:
        nonlocal steps
        if not rest:
            return []
        steps += 1
        if steps > limit or sum(items[i][1] for i in rest) > sum(free[a] for a in opened):
            return None
        first, n0 = rest[0], items[rest[0]][1]
        seen = set()
        for a in sorted((a for a in opened if free[a] >= n0), key=lambda a: (free[a], a)):
            if free[a] in seen:
                continue
            seen.add(free[a])
            best: dict[int, tuple[int, ...]] = {n0: (first,)}
            for i in rest[1:]:
                n = items[i][1]
                for fill, idx in sorted(best.items(), reverse=True):
                    if fill + n <= free[a] and fill + n not in best:
                        best[fill + n] = idx + (i,)
            for fill in sorted(best, reverse=True)[:3]:
                take = best[fill]
                r = go(tuple(i for i in rest if i not in take), tuple(x for x in opened if x != a))
                if r is not None:
                    return [(a, take)] + r
        return None

    got = go(tuple(range(len(items))), tuple(sorted(free)))
    if got is None:
        raise LayoutError(f"layout: {sum(n for _, n in secs)} B in {len(secs)} sections do not fit the regions "
                         f"({sum(n for _, _, n in regs)} B in {len(regs)}); largest: "
                         + ", ".join(f"{s} {n}" for s, n in items[:6]))
    for a, take in got:
        out[a] += [items[i][0] for i in take]
    return out


def script(placed: dict[int, list[str]]) -> str:
    """the linker script: one output section per region (r<index>), sentinel first in engine regions"""
    lines = ["ENTRY(play)", f"vsync_body = {VSYNC + 8:#x};", "SECTIONS", "{"]
    sent = {a: SENT_MAGIC + i for i, (a, _) in enumerate(ENGINE)}
    for i, (_, a, n) in enumerate(regions()):
        body = (f"LONG({sent[a]:#x}) " if a in sent else "") + " ".join(f"*({s})" for s in placed[a])
        if not body:
            continue
        lines.append(f"    .r{i} {a:#x} : SUBALIGN(4) {{ {body} . = ALIGN(4); }}")
        lines.append(f"    ASSERT(SIZEOF(.r{i}) <= {n}, \"region {a:#x} overflows\")")
    lines += ["    /DISCARD/ : { *(.comment) *(.MIPS.*) *(.reginfo) *(.pdr) *(.gnu.attributes) *(.note*) *(.got) "
              "*(.llvm_addrsig) *(.mdebug*) *(.text) *(.data) *(.bss) }", "}", ""]
    return "\n".join(lines)


def compile(work: Path, cflags: list[str], src: Path, data: Path | None = None
            ) -> tuple[list[tuple[int, bytes]], dict[str, int], list[tuple[int, int]]]:
    """bsub.c (bsubdata.h in ``work``) built into the regions:
    ([(address, bytes)] per used region, symbols, [(address, size)] of the functions). ``data``: a second source
    (tables the code only has declarations of), compiled apart and placed with the rest."""
    obj, elf, ld = work / "bsub.o", work / "bsub.elf", work / "bsub_static.ld"
    objs = [obj]
    for s, o in ((src, obj), (data, work / "bsubdata.o")):
        if s is None:
            continue
        subprocess.run(["clang", *cflags, "-ffunction-sections", "-fdata-sections", "-fno-jump-tables",
                        "-fno-zero-initialized-in-bss",          # variables as bytes in the regions (zeros)
                        "-mno-check-zero-division",              # no `teq` (MIPS II) after a division
                        "-I", str(work), "-c", str(s), "-o", str(o)], check=True)
        if o != obj:
            objs.append(o)
    secs = [x for o in objs for x in sections(o)]
    if len({n for n, _ in secs}) != len(secs):
        raise LayoutError("layout: a section name in both objects")
    placed = pack(secs)
    ld.write_text(script(placed))
    subprocess.run(["ld.lld", "-T", str(ld), *map(str, objs), "-o", str(elf)], check=True)
    blobs = []
    for i, (_, a, n) in enumerate(regions()):
        if not placed[a] and a not in dict(ENGINE):
            continue
        part = work / f"bsub_r{i}.bin"
        if placed[a]:
            subprocess.run(["llvm-objcopy", "-O", "binary", f"--only-section=.r{i}", str(elf), str(part)],
                           check=True)
            data = part.read_bytes()
        else:                                   # an engine region nothing went to: only its sentinel
            data = struct.pack("<I", SENT_MAGIC + [x for x, _ in ENGINE].index(a))
        if not data or len(data) > n:
            raise LayoutError(f"layout: region {a:#x}: {len(data)} B of {n}")
        blobs.append((a, data))
    syms, funcs = {}, []
    nm = lambda p: subprocess.run(["llvm-nm", "-S", str(p)], check=True, capture_output=True,  # noqa: E731
                                  text=True).stdout.splitlines()
    code = {f[-1] for o in objs for f in map(str.split, nm(o)) if len(f) >= 3 and f[-2] in "tT"}   # (in the ELF, data in a
    for line in nm(elf):                                                               # region is "t" as well)
        f = line.split()
        if len(f) == 4:
            syms[f[3]] = int(f[0], 16)
            if f[3] in code:
                funcs.append((int(f[0], 16), int(f[1], 16)))
        elif len(f) == 3:
            syms[f[2]] = int(f[0], 16)
    return blobs, syms, sorted(funcs)


def vsync_patch(entry: int) -> bytes:
    """The 8 bytes for VSync's head: j entry; nop"""
    return struct.pack("<II", 0x08000000 | entry >> 2 & 0x3FFFFFF, 0)


def not_mips1(code: bytes) -> list[tuple[int, int]]:
    """[(offset, word)] of instructions the R3000 (MIPS I) does not have: traps (clang's division checks, `teq`),
    conditional moves, branch-likely, SPECIAL2 (mul, clz). The CPU would take a reserved-instruction exception."""
    out = []
    for o in range(0, len(code) - 3, 4):
        w = struct.unpack_from("<I", code, o)[0]
        op, fn, rt = w >> 26, w & 63, w >> 16 & 31
        if (op == 0 and (0x30 <= fn <= 0x36 or fn in (0x01, 0x0A, 0x0B, 0x0F))) or op in (0x14, 0x15, 0x16, 0x17, 0x1C) \
                or (op == 1 and (rt in (2, 3, 0x12, 0x13) or 8 <= rt <= 14)):
            out.append((o, w))
    return out


def digest(image: bytes, base: int, regs: list[tuple[int, int]]) -> str:
    """SHA-1 over the regions' bytes in a module image loaded at base (what the build expects to replace)"""
    h = hashlib.sha1()
    for a, n in regs:
        h.update(image[a - base:a - base + n])
    return h.hexdigest()
