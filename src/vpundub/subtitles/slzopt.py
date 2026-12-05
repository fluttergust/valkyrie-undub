"""Optimal-parse encoder for SLZ type 1 (LZSS: a literal costs 9 bits, a 3..18 byte copy from up to 4095 bytes
back costs 17; format: archive/slz.py).

The battle engine's slot must stay within its original 97 sectors (the game reads it into a buffer of that size)
and the original stream leaves 279 B. The static layout (layout.py) replaces about 5 KB of dead engine code, more
than a span-wise re-encode (slz.patch_block) fits. Every copy costs the same whatever its length, so the cheapest
stream is a shortest path over the longest match at each position: about 2 % smaller than the original's.
"""
from __future__ import annotations

import struct

MAX_LEN, WINDOW, CANDS = 18, 0xFFF, 512


def longest(data: bytes) -> tuple[list[int], list[int]]:
    """per position: (length, distance) of the longest match in the window (length 0: none of 3 or more)"""
    n = len(data)
    lens, dists = [0] * n, [0] * n
    table: dict[bytes, list[int]] = {}
    for i in range(n - 2):
        key = data[i:i + 3]
        cands = table.get(key)
        if cands is None:
            table[key] = [i]
            continue
        lim = min(MAX_LEN, n - i)
        want = data[i:i + lim]
        best, bd, low = 3, i - cands[-1], i - WINDOW
        if bd <= WINDOW:
            for k in range(len(cands) - 1, max(len(cands) - 1 - CANDS, -1), -1):
                j = cands[k]
                if j < low:
                    break
                if data[j + best - 1] != want[best - 1] and best > 3:      # cannot beat the best so far
                    continue
                m = 3
                while m < lim and data[j + m] == want[m]:
                    m += 1
                if m > best or (m == best and k == len(cands) - 1):
                    best, bd = m, i - j
                    if m == lim:
                        break
            lens[i], dists[i] = best, bd
        cands.append(i)
        if len(cands) > 4 * CANDS and cands[0] < low:                       # drop what left the window
            table[key] = [j for j in cands if j >= low]
    return lens, dists


def compress(data: bytes) -> bytes:
    """a single SLZ type-1 block that decompresses to data, with the fewest tokens' bits"""
    n = len(data)
    lens, dists = longest(data)
    cost = [0] * (n + 1)
    step = [1] * n
    for i in range(n - 1, -1, -1):
        c, s = cost[i + 1] + 9, 1
        for m in range(lens[i], 2, -1):
            if cost[i + m] + 17 < c:
                c, s = cost[i + m] + 17, m
        cost[i], step[i] = c, s
    out = bytearray()
    group, flags, nflag = bytearray(), 0, 0
    i = 0
    toks = []
    while i < n:
        s = step[i]
        toks.append((True, data[i:i + 1]) if s == 1 else
                    (False, bytes([dists[i] & 0xFF, (s - 3) << 4 | dists[i] >> 8])))
        i += s
    toks.append((False, b"\x00\x00"))                       # distance 0: the end
    for lit, t in toks:
        if lit:
            flags |= 1 << nflag
        group += t
        nflag += 1
        if nflag == 8:
            out.append(flags)
            out += group
            group, flags, nflag = bytearray(), 0, 0
    if nflag:
        out.append(flags)
        out += group
    return b"SLZ\x01" + struct.pack("<III", len(out), n, 0) + bytes(out)
