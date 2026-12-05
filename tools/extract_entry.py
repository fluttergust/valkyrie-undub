#!/usr/bin/env python3
"""Write one archive entry of a disc image to a file, as stored (still SLZ-compressed if it is).

usage: extract_entry.py <disc.bin> <index> <out file>

For builder overrides of entries that differ between the discs but are only used on one of them, e.g. the
undub's ending staff roll (entry 4795, disc 2 only in play):
  python3 tools/extract_entry.py "<undub disc2.bin>" 4795 build/entry4795.bin
  python3 src/builder.py <d1> <d2> --override 4795=build/entry4795.bin -o ...
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "vpsingle"))
import vptoc  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(__doc__.strip().splitlines()[2])
        return 2
    disc, index, out = argv[1], int(argv[2]), argv[3]
    toc, _ = vptoc.load(disc)
    e = toc.get(index)
    data = vptoc.read_user(disc, e.lba, e.size)
    Path(out).write_bytes(data)
    print(f"{out}: entry {index}, {len(data)} bytes from LBA {e.lba}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
