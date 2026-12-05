"""Relink a block of Japanese MIPS code so that it runs inside the US game.

Scene packs and battle character packs carry small code blocks that are linked against the engine
(absolute `jal`/`j` targets and `lui`+lo16 address pairs). The engine sits at other addresses in the US
build, so a JP block cannot be dropped in as it is. `relink` moves every reference:

  * a target inside the block itself        -> shifted by (US load address - JP load address)
  * a target in the engine or the main exe  -> looked up in an address map (JP -> US)

The address map is learnt from blocks that are the same code in both builds (`learn`): when a JP and a US
block have the same instruction skeleton (equal once the address fields are masked), each pair of
references at the same position gives one JP -> US address. See TECHNICAL.md "JP restorations".
"""
from __future__ import annotations

import difflib
import struct
from collections import Counter

OP_J, OP_JAL, OP_LUI, OP_ORI = 2, 3, 15, 13
# I-type instructions whose imm16 is the low half of an address when rs holds a `lui` value
LO_SIGNED = {9, 32, 33, 34, 35, 36, 37, 38, 40, 41, 42, 43, 46}      # addiu, loads, stores
LO_OPS = LO_SIGNED | {OP_ORI}
LOADS = {32, 33, 34, 35, 36, 37, 38}
BRANCH_OPS = {1, 4, 5, 6, 7}
RAM = range(0x80010000, 0x80100000)      # main executable, engine and module code/data


class RelinkError(RuntimeError):
    pass


def words(code: bytes) -> list[int]:
    if len(code) % 4:
        raise RelinkError("code length is not a multiple of 4")
    return list(struct.unpack(f"<{len(code) // 4}I", code))


def _written(x: int) -> int | None:
    """The register an instruction writes (None: none or not modelled)."""
    op = x >> 26
    if op == 0:
        fn = x & 63
        if fn in (8, 24, 25, 26, 27, 12, 13, 17, 19):       # jr, mult/div, syscall/break, mthi/mtlo
            return None
        return x >> 11 & 31
    if op == OP_JAL:
        return 31
    if op in (8, 9, 10, 11, 12, 13, 14, 15) or op in LOADS:
        return x >> 16 & 31
    return None


def refs(code: bytes) -> list[tuple]:
    """Address references of a code block, in order:
        ("j", index, target)                jal / j
        ("hl", lui index, lo index, target) lui + lo16 pair (one entry per lo instruction)
        ("p", index, target)                a whole word that is an address (data table)
    A `lui` is tracked until its register is written again (an `addu` of an index onto it does not end
    it); `lui` values outside RAM are not addresses."""
    w = words(code)
    out = []
    hi: dict[int, tuple[int, int]] = {}          # reg -> (lui index, hi16)
    for i, x in enumerate(w):
        op = x >> 26
        if x in RAM and not x & 3:
            # a pointer in a data table (jump tables). As an instruction this would be `lb rt, imm($zero)`,
            # which compiled code never contains.
            out.append(("p", i, x))
            continue
        if op in (OP_J, OP_JAL) and (0x80000000 | (x & 0x3FFFFFF) << 2) in RAM:
            out.append(("j", i, 0x80000000 | (x & 0x3FFFFFF) << 2))
        rs, rt = x >> 21 & 31, x >> 16 & 31
        if op in LO_OPS and rs in hi:
            li, h = hi[rs]
            lo = x & 0xFFFF
            if op in LO_SIGNED and lo & 0x8000:
                lo -= 0x10000
            target = (h << 16) + lo
            if target in RAM:
                out.append(("hl", li, i, target))
        wr = _written(x)
        if wr is not None and wr in hi:
            # `addu r, r, index` (an indexed global: lui r / addu r, r, idx / lh x, lo(r)) keeps the lui value
            indexed = op == 0 and x & 0x7FF == 0x21 and wr in (rs, rt)
            if not indexed:
                del hi[wr]
        if op == OP_LUI:
            hi[rt] = (i, x & 0xFFFF)
    return out


def skeleton(code: bytes) -> bytes:
    """The code with every address field found by `refs` zeroed: equal for the same code linked elsewhere."""
    w = words(code)
    for r in refs(code):
        if r[0] == "p":
            w[r[1]] = 0x80000000
        elif r[0] == "j":
            w[r[1]] &= 0xFC000000
        else:
            w[r[1]] &= 0xFFFF0000
            w[r[2]] &= 0xFFFF0000
    return struct.pack(f"<{len(w)}I", *w)


def learn(jp_code: bytes, us_code: bytes, jp_base: int, us_base: int, amap: dict[int, int]) -> bool:
    """Add the JP -> US addresses of one block pair to `amap`. False (nothing added) when the two blocks are
    not the same code. Targets inside the blocks are skipped. A contradiction raises RelinkError."""
    if len(jp_code) != len(us_code) or skeleton(jp_code) != skeleton(us_code):
        return False
    rj, ru = refs(jp_code), refs(us_code)
    if [r[:-1] for r in rj] != [r[:-1] for r in ru]:
        return False
    inside = range(jp_base, jp_base + len(jp_code))
    for a, b in zip(rj, ru):
        j, u = a[-1], b[-1]
        if j in inside:
            if u - us_base != j - jp_base:
                return False
            continue
        if amap.setdefault(j, u) != u:
            raise RelinkError(f"address map conflict: JP {j:#x} -> US {amap[j]:#x} and {u:#x}")
    return True


def learn_aligned(jp_code: bytes, us_code: bytes, jp_base: int, us_base: int,
                  votes: dict[int, Counter], min_run: int = 12) -> int:
    """Like `learn` for blocks that were edited between the builds: the two skeletons are aligned
    (difflib) and only references whose instructions all lie in a common run of at least `min_run`
    instructions are paired. Each pair is one vote in `votes` (JP address -> Counter of US addresses);
    targets inside the JP block vote too (they are how a block-internal move shows). Returns the number of
    votes added."""
    wj, wu = words(skeleton(jp_code)), words(skeleton(us_code))
    sm = difflib.SequenceMatcher(None, wj, wu, autojunk=False)
    at: dict[int, int] = {}
    for a, b, n in sm.get_matching_blocks():
        if n >= min_run:
            at.update((a + k, b + k) for k in range(n))
    us_refs = {r[:-1]: r[-1] for r in refs(us_code)}
    added = 0
    for r in refs(jp_code):
        if any(i not in at for i in r[1:-1]):
            continue
        key = (r[0], *(at[i] for i in r[1:-1]))
        if key in us_refs:
            votes.setdefault(r[-1], Counter())[us_refs[key]] += 1
            added += 1
    return added


def resolve(votes: dict[int, Counter], jp_base: int = 0, jp_len: int = 0) -> tuple[dict[int, int], dict]:
    """(address map, conflicts) from votes: an address with one candidate is mapped; one with several is a
    conflict ({JP address: Counter}) and left out. Addresses inside [jp_base, jp_base + jp_len) are
    block-local and never mapped."""
    amap, bad = {}, {}
    for j, c in votes.items():
        if jp_base <= j < jp_base + jp_len:
            continue
        if len(c) == 1:
            amap[j] = next(iter(c))
        else:
            bad[j] = c
    return amap, bad


def relink(jp_code: bytes, jp_base: int, us_base: int, amap: dict[int, int]) -> bytes:
    """The JP block rewritten to run at `us_base` in the US build. Every reference must resolve."""
    w = words(jp_code)
    inside = range(jp_base, jp_base + len(jp_code) + 1)
    new_hi: dict[int, int] = {}
    missing = set()
    for r in refs(jp_code):
        t = r[-1]
        if t in inside:
            n = t - jp_base + us_base
        elif t in amap:
            n = amap[t]
        else:
            missing.add(t)
            continue
        if r[0] == "p":
            w[r[1]] = n
            continue
        if r[0] == "j":
            if n & 3 or n >> 28 != 8:
                raise RelinkError(f"bad jump target {n:#x}")
            w[r[1]] = w[r[1]] & 0xFC000000 | (n >> 2 & 0x3FFFFFF)
            continue
        _, li, i, _ = r
        op = w[i] >> 26
        lo = n & 0xFFFF
        h = n >> 16 if op == OP_ORI else (n + 0x8000) >> 16
        if new_hi.setdefault(li, h) != h:
            raise RelinkError(f"lui at {li * 4:#x} would need two values ({new_hi[li]:#x}, {h:#x})")
        w[li] = w[li] & 0xFFFF0000 | h
        w[i] = w[i] & 0xFFFF0000 | lo
    if missing:
        raise RelinkError("no US address for JP " + ", ".join(f"{a:#x}" for a in sorted(missing)))
    return struct.pack(f"<{len(w)}I", *w)
