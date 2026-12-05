"""In-game Subtitles option: the title Configuration row (``optmenu.S``), its overlay patch and the EXE flag.

Ported from ../vpsub 308241d (src/vpsub/options.py, optmenu.S; vpsub took it from ../vpdecomp's options build,
tools/options_menu.py, tools/options_bake.py; TECHNICAL 4c), Subtitles only, default ON. TECHNICAL "In-game
Subtitles option".

- Flag: the options block, 4 bytes at OPTIONS_ADDR in dead libgpu code of the EXE (no caller anywhere,
  unchanged in every RAM dump; vpdecomp TECHNICAL "Options global address"): magic 'O', voice, subtitles,
  widescreen. ``bake_exe`` writes 'O' 0 1 0. The subtitle code (overlay.c, fmvsub.S, bsub.c) reads SUBS_ADDR and
  draws nothing while it is 0. An EXE without the block holds code there (0xBD at SUBS_ADDR), so the subtitles
  stay on.
- Overlay: archive slot 1 (title overlay, SLZ type 2, base OVL_BASE). The menu code is linked right after the
  module (4-aligned), and the module is either the US one or the one with the JP katakana title routine
  appended (restore.title_module), so there are two link addresses. ``tools/subtitle_overlay.py`` assembles
  optmenu.S at both into ``optmenu_rt.json`` (the build needs no assembler; ``--check`` and a test compare).
"""
from __future__ import annotations

import hashlib
import json
import struct
import subprocess
from pathlib import Path

OPTIONS_ADDR = 0x800236C0
SUBS_ADDR = OPTIONS_ADDR + 2
MAGIC = 0x4F
BLOCK = bytes([MAGIC, 0, 1, 0])           # magic, voice EN (unused here), subtitles ON, widescreen off
DEAD_END = 0x800239EC                     # end of the dead libgpu block (StoreImage2..DrawOTag2)
OVL_SLOT = 1
OVL_BASE = 0x8002F824
OVL_LIMIT = 0x80090000                    # RAM after ovl0001 is zero in every title RAM dump up to here
ROW = 0x10C                               # = optmenu.S ROW
CARD_TITLE = "ＶＡＬＫＹＲＩＥ　ＰＲＯＦＩＬＥ　ＯＰＴＩＯＮＳ"  # shown by the BIOS card manager
CARD_DATA = 0x100
HERE = Path(__file__).resolve().parent
RT_JSON = HERE / "optmenu_rt.json"

ICON = """\
................
...##########...
..#WWWWWWWWWW#..
.#WWWWWWWWWWWW#.
.#WWWWWWWWWWWW#.
.#WWGGWWGGWWGGW#
.#WWGGWWGGWWGGW#
.#WWWWWWWWWWWW#.
.#WWWWWWWWWWWW#.
..#WWWWWWWWWW#..
...####WW####...
......#WW#......
.....#WW#.......
.....##.........
................
................"""  # speech bubble: 16x16, 4bpp


def card_image(subs: int = 1, voice: int = 0) -> bytes:
    """The 384-byte card file (vpdecomp's layout): header frame (SC, 1-frame icon, 1 block, Shift-JIS title,
    icon CLUT), the icon, and the data frame ("VPOPTION", version 1, voice, subtitles)."""
    def rgb(r, g, b):
        return (r >> 3) | (g >> 3) << 5 | (b >> 3) << 10
    clut = {".": rgb(24, 40, 96), "#": rgb(16, 16, 32), "W": rgb(248, 248, 248), "G": rgb(200, 160, 40)}
    order = ".#WG"
    hdr = b"SC\x11\x01" + CARD_TITLE.encode("shift_jis").ljust(64, b"\0") + bytes(28)
    hdr += struct.pack("<16H", *[clut[c] for c in order] + [0] * 12)
    rows = [r.ljust(16, ".")[:16] for r in ICON.splitlines()]
    icon = bytes(order.index(r[x]) | order.index(r[x + 1]) << 4 for r in rows for x in range(0, 16, 2))
    img = hdr + icon + (b"VPOPTION" + bytes([1, voice, subs])).ljust(128, b"\0")
    assert len(img) == 384 and len(hdr) == 128 and len(icon) == 128
    return img


def card_asm() -> str:
    """``cardimg.inc`` for optmenu.S: the header frame and icon, then label ``img_data`` and the data frame."""
    img = card_image()

    def rows(b):
        return "".join("    .byte " + ",".join(str(x) for x in b[i:i + 16]) + "\n" for i in range(0, len(b), 16))
    return rows(img[:CARD_DATA]) + "img_data:\n" + rows(img[CARD_DATA:])


def jal(t: int) -> bytes:
    return struct.pack("<I", 0x0C000000 | (t >> 2) & 0x3FFFFFF)


def item_addr(i: int) -> int:
    """Title menu item i: 32 bytes at 0x8005F888 + 32 i: confirm, cancel, per-frame handler, up/down/left/right
    links, x, y, w, h, window (6 = the Configuration rows, whose y offset is the scroll)."""
    return 0x8005F888 + i * 0x20


def item(confirm, cancel, handler, up, down, left, right, x, y, w, h, window) -> bytes:
    return struct.pack("<IIIHHHHhhhhI", confirm, cancel, handler, up, down, left, right, x, y, w, h, window)


ITEM_0C_GAME = item(0, 0, 0, 0, 0, 0, 0, -1, 0, 0, 0, 8)


def item_row(opt_item: int) -> bytes:
    """Item 0x0C while the Configuration screen is open: the Subtitles row (laid out as Window bright)."""
    return item(0, 0x80035A0C, opt_item, 0x20, 0x23, 0, 0, 28, ROW, 104, 16, 6)


def ovl_patches(syms: dict[str, int]) -> list[tuple[str, int, bytes, bytes]]:
    """(name, address, old bytes, new bytes) for the title overlay."""
    nop = bytes(4)
    wb_old = bytes.fromhex(  # Window bright, Down: spawn the scroll-to-top task (14 words)
        "b0c9000c00000000" "0400053c4020a534" "0380033ccc566324" "000043ac"
        "0680033c20e4638c" "48ff0424100044a4" "25186500" "0680013c20e423ac")
    wb_new = struct.pack("<3I", 0x3C018006,            # lui   at, 0x8006
                         0x24020000 | ROW,             # addiu v0, zero, ROW
                         0xA422FA1E) + nop * 11        # sh    v0, -0x5E2(at): item 0x0C y (already ROW)
    return [
        ("entry: read the card options file", 0x8002F830, jal(0x8004D524), jal(syms["opt_boot"])),
        ("draw: values + Subtitles row", 0x8003595C, jal(0x80034DC0), jal(syms["opt_draw"])),
        ("leave: write the card options file", 0x80035A14, jal(0x800326C0), jal(syms["opt_leave"])),
        ("Window bright Down: enter the Subtitles row (no scroll)", 0x80035C24, wb_old, wb_new),
        # item 0x0C stays the game's (the load prompt's hidden cursor); optmenu.S swaps the row in while the
        # screen is open (item_row / item_game, checked against these by mkpatch)
        ("item 0x0C: the game's (checked only)", item_addr(0x0C), ITEM_0C_GAME, ITEM_0C_GAME),
        ("Window bright: down -> 0x0C", item_addr(0x20) + 0xE, struct.pack("<H", 0x23), struct.pack("<H", 0x0C)),
        ("Default: up -> 0x0C", item_addr(0x1F) + 0xC, struct.pack("<H", 0x20), struct.pack("<H", 0x0C)),
        ("Original: up -> 0x0C", item_addr(0x23) + 0xC, struct.pack("<H", 0x20), struct.pack("<H", 0x0C)),
        ("Default: also Subtitles ON", item_addr(0x1F), struct.pack("<I", 0x800352B0),
         struct.pack("<I", syms["opt_default"])),
        ("Original: also Subtitles as on entry", item_addr(0x23), struct.pack("<I", 0x8003515C),
         struct.pack("<I", syms["opt_original"])),
        ("Config entry: snapshot Subtitles", 0x8004C198, jal(0x80035A60), jal(syms["opt_cfg_enter"])),
    ]


def apply(data: bytes, patches, base: int = OVL_BASE) -> bytes:
    out = bytearray(data)
    for name, addr, old, new in patches:
        o = addr - base
        if bytes(out[o:o + len(old)]) != old:
            raise ValueError(f"{name}: unexpected bytes at {addr:#x}: {bytes(out[o:o + len(old)]).hex()}")
        out[o:o + len(new)] = new
    return bytes(out)


def menu_base(module: bytes, base: int = OVL_BASE) -> int:
    """Where the menu code goes: right after the decompressed module (title overlay, camp page), 4-aligned."""
    return base + (len(module) + 3 & ~3)


def patch_module(module: bytes, code: bytes, syms: dict[str, int]) -> bytes:
    """Decompressed title overlay -> the same with the patches and ``code`` (linked at menu_base) appended."""
    base = menu_base(module)
    if syms.get("opt_item", 0) < base or base + len(code) > OVL_LIMIT:
        raise ValueError(f"menu code not linked at {base:#x} or too long ({len(code)} B)")
    return apply(module, ovl_patches(syms)).ljust(base - OVL_BASE, b"\0") + code


def exe_offset(exe: bytes, addr: int = OPTIONS_ADDR) -> int:
    if exe[:8] != b"PS-X EXE":
        raise ValueError("not a PS-X EXE")
    t_addr, t_size = struct.unpack_from("<2I", exe, 0x18)
    if not t_addr <= addr < t_addr + t_size - 4:
        raise ValueError(f"{addr:#x} is outside the text segment")
    return 0x800 + addr - t_addr


STOREIMAGE2 = bytes.fromhex("e0ffbd271000b0af")  # StoreImage2's first two words (addiu sp,-32; sw s0,16(sp))


def bake_exe(exe: bytes) -> bytes:
    """The EXE with the options block (Subtitles ON). Accepts an EXE that already has it."""
    o = exe_offset(exe)
    if exe[o:o + 8] != STOREIMAGE2 and exe[o] != MAGIC:
        raise ValueError(f"options block {OPTIONS_ADDR:#x}: unexpected bytes {exe[o:o + 8].hex()}")
    return exe[:o] + BLOCK + exe[o + 4:]


# ---------------------------------------------------------------- camp menu, Configure page (campmenu.S)
# Archive slot CAMP_SLOT is a pack of 3 items; item 0 (SLZ type 1) is the page's code, loaded at CAMP_BASE into the
# camp engine's page buffer. The largest page (slot 2179) ends at CAMP_LIMIT, so the page can grow up to there.
CAMP_SLOT = 2184
CAMP_BASE = 0x80059EE0
CAMP_LIMIT = 0x80062A54
CAMP_ROW = 0x154                          # = campmenu.S ROW
CAMP_ITEMS = 0x8004C584                   # the camp engine's item table (slot 2174)
CAMP_ITEM = 0x57                          # borrowed: all zero, linked from nowhere
CAMP_CANCEL = 0x8005BA94


def camp_item_row(cmp_item: int) -> bytes:
    """Item 0x57 while the Configure page is open: the Subtitles row under Voice Vol (x, h as every row)."""
    return item(0, CAMP_CANCEL, cmp_item, 0x8C, 0x19, 0, 0, 28, CAMP_ROW, 80, 16, 6)


def camp_patches(syms: dict[str, int]) -> list[tuple[str, int, bytes, bytes]]:
    """(name, address, old bytes, new bytes) for the Configure page's code (slot 2184 item 0)."""
    jtbl = 0x8005C290 + (CAMP_ITEM - 0x0C) * 4          # the help switch, on item - 0x0C
    return [
        ("draw: values + Subtitles row", 0x8005B830, jal(0x8005AC04), jal(syms["cmp_draw"])),
        ("leave: card file, items back", 0x8005B154, jal(0x8001409C), jal(syms["cmp_leave"])),
        ("init: the row's item and links", 0x8005C150, jal(0x8002F974), jal(syms["cmp_enter"])),
        ("Voice Vol Down: no scroll (the row is below it)", 0x8005C02C, struct.pack("<I", 0x30424000),
         struct.pack("<I", 0x30420000)),
        ("help for item 0x57: Face display's", jtbl, struct.pack("<I", 0x8005BA7C), struct.pack("<I", 0x8005BA18)),
    ]


def patch_camp_module(module: bytes, code: bytes, syms: dict[str, int]) -> bytes:
    base = menu_base(module, CAMP_BASE)
    if syms.get("cmp_item", 0) != base or base + len(code) > CAMP_LIMIT:
        raise ValueError(f"camp code not linked at {base:#x} or too long ({len(code)} B)")
    return apply(module, camp_patches(syms), CAMP_BASE).ljust(base - CAMP_BASE, b"\0") + code


# --- build side (vptrans) -------------------------------------------------------------------------------------

class OptionError(ValueError):
    pass


def bases() -> list[int]:
    """The two link addresses: after the US title module and after the one with the katakana routine."""
    from ..restore import TITLE_LEN, title_module_len
    return sorted({OVL_BASE + (TITLE_LEN + 3 & ~3), OVL_BASE + (title_module_len() + 3 & ~3)})


def source_hash() -> str:
    return hashlib.sha1((HERE / "optmenu.S").read_bytes() + (HERE / "campmenu.S").read_bytes()
                        + card_asm().encode()).hexdigest()[:12]


def compile(work: Path, base: int) -> tuple[bytes, dict[str, int]]:
    """optmenu.S (Subtitles row + card file) linked at ``base``: (image, symbols). As vpsub's mkpatch.compile_menu."""
    from .patch import CFLAGS, check_hazards
    work.mkdir(parents=True, exist_ok=True)
    (work / "cardimg.inc").write_text(card_asm())
    (work / "optmenu.ld").write_text(f"ENTRY(opt_item) SECTIONS {{ .text {base:#x} : SUBALIGN(4) {{ *(.text.optmenu) }} "
                                     "/DISCARD/ : { *(.reginfo) *(.MIPS.abiflags) *(.pdr) } }\n")
    obj, elf, binf = work / "optmenu.o", work / "optmenu.elf", work / "optmenu.bin"
    subprocess.run(["clang", *CFLAGS, "-I", str(work), "-c", str(HERE / "optmenu.S"), "-o", str(obj)], check=True)
    subprocess.run(["ld.lld", "-T", str(work / "optmenu.ld"), str(obj), "-o", str(elf)], check=True)
    subprocess.run(["llvm-objcopy", "-O", "binary", "--only-section=.text", str(elf), str(binf)], check=True)
    syms = {}
    for line in subprocess.run(["llvm-nm", str(elf)], check=True, capture_output=True, text=True).stdout.split("\n"):
        f = line.split()
        if len(f) == 3:
            syms[f[2]] = int(f[0], 16)
    img, n = binf.read_bytes(), syms["optmenu_end"] - base
    if syms["opt_item"] != base or len(img) < n:            # (lld may pad the section past optmenu_end)
        raise OptionError(f"optmenu: opt_item {syms['opt_item']:#x}, expected {base:#x}")
    img = img[:n]
    check_hazards(img, base, syms["optcode_end"])
    for k, want in (("item_row", item_row(base)), ("item_game", ITEM_0C_GAME)):
        o = syms[k] - base
        if img[o:o + 32] != want:
            raise OptionError(f"optmenu: {k} differs from options.py")
    return img, syms


SYMS = ("opt_item", "opt_boot", "opt_draw", "opt_leave", "opt_default", "opt_original", "opt_cfg_enter",
        "optcode_end", "optmenu_end")


def write_committed(work: Path) -> dict:
    imgs = {}
    for b in bases():
        img, syms = compile(work / f"{b:x}", b)
        imgs[f"{b:#x}"] = {"code": img.hex(), "syms": {k: syms[k] for k in SYMS}}
    img, syms = compile_camp(work / "camp", CAMP_LINK)
    meta = {"source": source_hash(), "images": imgs,
            "camp": {"base": f"{CAMP_LINK:#x}", "code": img.hex(), "syms": {k: syms[k] for k in CAMP_SYMS}}}
    RT_JSON.write_text(json.dumps(meta, indent=1) + "\n")
    return meta


def committed(base: int) -> tuple[bytes, dict[str, int]]:
    meta = json.loads(RT_JSON.read_text())
    if meta["source"] != source_hash():
        raise OptionError("optmenu_rt.json is stale (optmenu.S changed): run tools/subtitle_overlay.py")
    e = meta["images"].get(f"{base:#x}")
    if e is None:
        raise OptionError(f"no menu image linked at {base:#x} (title module changed?): run tools/subtitle_overlay.py")
    return bytes.fromhex(e["code"]), e["syms"]


def committed_camp() -> tuple[int, bytes, dict[str, int]]:
    meta = json.loads(RT_JSON.read_text())
    if meta["source"] != source_hash():
        raise OptionError("optmenu_rt.json is stale (campmenu.S changed): run tools/subtitle_overlay.py")
    e = meta["camp"]
    return int(e["base"], 16), bytes.fromhex(e["code"]), e["syms"]


def menu_module(module: bytes) -> bytes:
    """Decompressed title module (US or with the katakana routine) -> with the Subtitles row."""
    code, syms = committed(menu_base(module))
    try:
        return patch_module(module, code, syms)
    except ValueError as e:
        raise OptionError(f"slot {OVL_SLOT}: {e}") from e


def menu_slot(slot: bytes) -> bytes:
    """Slot 1 (one SLZ type 2 block) with the Subtitles row."""
    from ..archive import slz
    if slz.blocks(slot) != [0] or slz.header(slot)[0] != 2:
        raise OptionError(f"slot {OVL_SLOT}: expected one SLZ type 2 block")
    new = menu_module(slz.decompress(slot))
    comp = slz.compress(new, 2)
    if slz.decompress(comp) != new:
        raise OptionError(f"slot {OVL_SLOT}: SLZ round trip failed")
    return comp


def verify_menu_slot(before: bytes, out_data: bytes) -> None:
    """``out_data`` is ``before`` (slot 1 as the earlier build steps left it) with the Subtitles row."""
    from ..archive import slz
    if slz.decompress(out_data) != menu_module(slz.decompress(before)):
        raise OptionError(f"slot {OVL_SLOT}: unexpected content")


def check_exe(out_exe: bytes, before: bytes) -> None:
    """The options block is the only difference this step makes."""
    if out_exe != bake_exe(before):
        raise OptionError("EXE: options block missing or other bytes changed")


# --- camp Configure page (slot 2184), build side ---------------------------------------------------------------
CAMP_LINK = 0x8005CAAC                    # end of the disc's Configure page code (11212 B), both discs
CAMP_ENGINE_SLOT = 2174                   # the camp engine: its item table is checked, not changed
CAMP_SYMS = ("cmp_item", "cmp_draw", "cmp_leave", "cmp_enter", "campcode_end", "campmenu_end")
# items campmenu.S relinks and puts back (item, offset, value on the disc): as vpsub's mkpatch.patch_camp
CAMP_RESTORES = ((0x8C, 0xE, 0x19), (0x13, 0xC, 0x8C), (0x19, 0xC, 0x8C), (0x13, 0, 0x8005B16C),
                 (0x19, 0, 0x8005AFA0))


def compile_camp(work: Path, base: int) -> tuple[bytes, dict[str, int]]:
    """campmenu.S linked at ``base``: (image, symbols). As vpsub's mkpatch.compile_camp."""
    from .patch import CFLAGS, check_hazards
    work.mkdir(parents=True, exist_ok=True)
    (work / "cardimg.inc").write_text(card_asm())
    (work / "campmenu.ld").write_text(f"ENTRY(cmp_item) SECTIONS {{ .text {base:#x} : SUBALIGN(4) "
                                      "{ *(.text.campmenu) } /DISCARD/ : { *(.reginfo) *(.MIPS.abiflags) *(.pdr) } }\n")
    obj, elf, binf = work / "campmenu.o", work / "campmenu.elf", work / "campmenu.bin"
    subprocess.run(["clang", *CFLAGS, "-I", str(work), "-c", str(HERE / "campmenu.S"), "-o", str(obj)], check=True)
    subprocess.run(["ld.lld", "-T", str(work / "campmenu.ld"), str(obj), "-o", str(elf)], check=True)
    subprocess.run(["llvm-objcopy", "-O", "binary", "--only-section=.text", str(elf), str(binf)], check=True)
    syms = {}
    for line in subprocess.run(["llvm-nm", str(elf)], check=True, capture_output=True, text=True).stdout.split("\n"):
        f = line.split()
        if len(f) == 3:
            syms[f[2]] = int(f[0], 16)
    img, n = binf.read_bytes(), syms["campmenu_end"] - base
    if syms["cmp_item"] != base or len(img) < n:
        raise OptionError(f"campmenu: cmp_item {syms['cmp_item']:#x}, expected {base:#x}")
    img = img[:n]
    check_hazards(img, base, syms["campcode_end"])
    for k, want in (("item_row", camp_item_row(base)), ("item_zero", bytes(32))):
        o = syms[k] - base
        if img[o:o + 32] != want:
            raise OptionError(f"campmenu: {k} differs from options.py")
    return img, syms


def check_camp_engine(engine_slot: bytes) -> None:
    """The camp engine (slot 2174) has item CAMP_ITEM free and the links campmenu.S restores."""
    from ..archive import slz
    eng = slz.decompress(engine_slot)
    o = CAMP_ITEMS + 0x20 * CAMP_ITEM - OVL_BASE
    if eng[o:o + 32] != bytes(32):
        raise OptionError(f"camp engine: item {CAMP_ITEM:#x} is not free")
    for i, off, want in CAMP_RESTORES:
        o = CAMP_ITEMS + 0x20 * i - OVL_BASE + off
        got = struct.unpack_from("<I" if off == 0 else "<H", eng, o)[0]
        if got != want:
            raise OptionError(f"camp engine: item {i:#x}+{off:#x} = {got:#x}, campmenu.S restores {want:#x}")


def _camp_parts(slot: bytes) -> list[bytes]:
    from ..archive import slz
    from ..assets.voice import parse_pack
    parts = parse_pack(slot)
    if not parts or len(parts) != 3:
        raise OptionError(f"slot {CAMP_SLOT}: expected a 3-item pack")
    blobs = [slot[p.offset:p.offset + p.size] for p in parts]
    if slz.blocks(blobs[0]) != [0] or slz.header(blobs[0])[0] != 1:
        raise OptionError(f"slot {CAMP_SLOT}: item 0 is not one SLZ type 1 block")
    return blobs


def camp_module(module: bytes) -> bytes:
    base, code, syms = committed_camp()
    if menu_base(module, CAMP_BASE) != base:
        raise OptionError(f"slot {CAMP_SLOT}: page code ends at {menu_base(module, CAMP_BASE):#x}, the committed "
                          f"image is linked at {base:#x}")
    try:
        return patch_camp_module(module, code, syms)
    except ValueError as e:
        raise OptionError(f"slot {CAMP_SLOT}: {e}") from e


def camp_slot(slot: bytes, engine_slot: bytes) -> bytes:
    """Slot 2184 (3-item pack; item 0 = the Configure page code, SLZ type 1) with the Subtitles row; item 0
    padded to 4 bytes (the next items stay word aligned, as on the disc)."""
    from ..archive import slz
    from ..assets.voice import build_pack
    check_camp_engine(engine_slot)
    blobs = _camp_parts(slot)
    new = camp_module(slz.decompress(blobs[0]))
    comp = slz.compress(new, 1)
    if slz.decompress(comp) != new:
        raise OptionError(f"slot {CAMP_SLOT}: SLZ round trip failed")
    comp += bytes(-len(comp) % 4)
    return build_pack(slot, [comp, *blobs[1:]])


def verify_camp_slot(before: bytes, out_data: bytes) -> None:
    """``out_data`` is ``before`` with the Subtitles row in item 0 and items 1, 2 unchanged."""
    from ..archive import slz
    b, a = _camp_parts(before), _camp_parts(out_data)
    if a[1:] != b[1:] or slz.decompress(a[0]) != camp_module(slz.decompress(b[0])):
        raise OptionError(f"slot {CAMP_SLOT}: unexpected content")
