#!/usr/bin/env python3
"""Assemble the turbo stub: src/vpundub/turbo/turbo.S -> turbo.bin (needs llvm-mc, ld.lld, llvm-objcopy).

    python3 tools/turbo_stub.py            # rewrite turbo.bin
    python3 tools/turbo_stub.py --check    # exit 1 if turbo.bin is not what turbo.S assembles to
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vpundub import turbo  # noqa: E402
from vpundub.subtitles.layout import not_mips1  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as t:
        code = turbo.assemble(Path(t))
    bad = not_mips1(code)
    if bad or len(code) > turbo.ROOM:
        print(f"turbo.S: {len(code)} B (room {turbo.ROOM}), not MIPS I: {bad}")
        return 1
    if a.check:
        same = turbo.BIN.exists() and turbo.BIN.read_bytes() == code
        print(f"turbo.bin {'matches' if same else 'differs from'} turbo.S ({len(code)} B of {turbo.ROOM})")
        return 0 if same else 1
    turbo.BIN.write_bytes(code)
    print(f"{turbo.BIN}: {len(code)} B of {turbo.ROOM} at {turbo.BASE:#x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
