"""Small, verified code patches to the US boot executable and two engine slots.

The undub otherwise only changes data. One driver behaviour has to change for
the Japanese voices: a voice clip whose sound object is larger than 0x7fff
bytes is streamed to SPU RAM instead of uploaded whole (32 KB per voice
channel buffer, SPU 0x38000/0x40000). When the game asks to play a *whole*
clip while a stream is running, the sound driver's play function (0x80019834,
mode 1 path at 0x80019970) stops every streaming track and returns -1 (busy);
the caller retries and the new clip then plays. With the US voices only one
clip per disc is long enough to stream, so this hardly mattered; ~157 JP clips
per disc are, and the next clip cuts them off (e.g. disc 2 slot 1630 in the
ch. 8 Hrist battle: 0.55 s of a 3.1 s line).

The patch keeps the "busy" answer but skips stopping the stream, so the next
clip waits for the stream to finish:

    80019978  beqz $2, 0x800199dc     ; not busy -> upload (unchanged)
    8001997c  addiu $19, $zero, 1     ; (unchanged delay slot)
    80019980  move $17, $zero         -> j 0x80019b3c   (function epilogue)
    80019984  move $16, $18           -> addiu $2, $zero, -1

Both US discs boot the same executable (SLUS_011.56 / SLUS_011.79 are
byte-identical), so the same patch applies to each.

Alternative (``DRIVER_OVERLAP``, from the user's ../vpdecomp, under trial
2026-11-17; ``build --driver overlap``): the mode 1 busy test checks only the
voice and upload flags (+0x10dc, +0x10de) and ignores the stream flag
(+0x10dd), so a whole clip uploads and plays next to a running stream, as both
lines did with the US voices. Nothing is stopped and nothing waits, so slot 1630
does not need resampling (``build --no-fit-clips``). On the upload path s3 is
set from the upload result (0x800199ec) and s0 at 0x80019a1c before use, so
dropping their setup is safe:

    80019970  jal 0x80018f70      -> lbu   $2, 0x10dc($18)
    80019974  move $4,$18         -> lbu   $3, 0x10de($18)
    80019978  beqz $2,0x800199dc  -> nop
    8001997c  addiu $19,$zero,1   -> or    $2, $2, $3
    80019980  move $17,$zero      -> beqz  $2, 0x800199dc
    80019984  move $16,$18        -> addiu $2, $zero, -1
    80019988  lw $2,0x112c($16)   -> j     0x80019b3c
    8001998c  nop                 -> nop

Busy is not retried everywhere, though: the battle engine (archive slot 1490,
SLZ, decompressed to 0x8002f824, the same on both discs) stores the handle and
moves its dialogue voice state machine on even when the driver returns -1, so
a line requested while a stream plays was dropped (ch. 8 Hrist battle: slot 1496
item 2 after slot 1630). ``SLOT_PATCHES`` make both play sites (0x80052cfc,
0x800530ac) leave the state unchanged on -1, so the request is repeated on the
next frame and the line plays once the stream ends. To make room for the test
(`addiu $3,$2,1; beqz $3, <frame end>`) the sign correction of the
`size / 100` division is dropped (sizes are positive).

Not voice related: the field engine (slot 2292, SLZ type 2, also decompressed to
0x8002f824) draws mirrored dialogue portraits with tiles at sheet column u = 0
clamped to 15 texels over 16 pixels (a seam, reported by the vpandroidextract
HD texture work). The patch at 0x8004e454 takes the "-1" texel from the 8bpp
page to the left instead (src/vpundub/asm/portrait_tile.s; TECHNICAL.md,
"Portrait seam").
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

from .archive import slz

EXE_NAME = {1: "SLUS_011.56", 2: "SLUS_011.79"}
LOAD_ADDR = 0x80010000
HEADER = 0x800


@dataclass(frozen=True)
class CodePatch:
    name: str
    addr: int
    old: bytes
    new: bytes

    @property
    def offset(self) -> int:
        return self.addr - LOAD_ADDR + HEADER


def _w(*words: int) -> bytes:
    return b"".join(w.to_bytes(4, "little") for w in words)


def _j(target: int) -> int:
    return 0x08000000 | ((target >> 2) & 0x03FFFFFF)


PATCHES: tuple[CodePatch, ...] = (
    CodePatch(
        "keep voice stream when a whole clip is requested",
        0x80019980,
        old=_w(0x00008821, 0x02408021),          # move $17,$zero ; move $16,$18
        new=_w(_j(0x80019B3C), 0x2402FFFF),      # j epilogue ; addiu $2,$zero,-1
    ),
)


DRIVER_WAIT = PATCHES[0]
DRIVER_OVERLAP = CodePatch(
    "play a whole clip next to a running voice stream",
    0x80019970,
    old=_w(0x0C0063DC, 0x02402021, 0x10400018, 0x24130001, 0x00008821, 0x02408021, 0x8E02112C, 0x00000000),
    new=_w(0x924210DC, 0x924310DE, 0x00000000, 0x00431025, 0x10400016, 0x2402FFFF, _j(0x80019B3C), 0x00000000),
)
DRIVERS = {"wait": (DRIVER_WAIT,), "overlap": (DRIVER_OVERLAP,)}


BATTLE_SLOT = 1490
BATTLE_BASE = 0x8002F824          # RAM address of decompressed offset 0


@dataclass(frozen=True)
class SlotPatch:
    name: str
    slot: int
    base: int
    addr: int
    old: bytes
    new: bytes

    @property
    def offset(self) -> int:
        return self.addr - self.base


def _beqz(reg: int, pc: int, target: int) -> int:
    return 0x10000000 | reg << 21 | (((target - pc - 4) >> 2) & 0xFFFF)


# Both sites: sw handle; (new) skip to frame end if handle == -1; state = 2/1;
# 0x48 = size / 100 (0x51eb851f >> 5).
SLOT_PATCHES: tuple[SlotPatch, ...] = (
    SlotPatch(
        "battle voice line: retry while the driver is busy (site 1)",
        BATTLE_SLOT, BATTLE_BASE, 0x80052CFC,
        old=_w(0xAE220018, 0x3C0451EB, 0x24020002, 0xAE220020, 0x8E030004, 0x3484851F, 0x00640018,
               0x00031FC3, 0x00004010, 0x00081143, 0x00431023, _j(0x80052E34), 0xAE220048),
        new=_w(0xAE220018, 0x24430001, _beqz(3, 0x80052D04, 0x80052E34), 0x3C0451EB, 0x8E030004,
               0x3484851F, 0x00640018, 0x24020002, 0xAE220020, 0x00004010, 0x00081143,
               _j(0x80052E34), 0xAE220048),
    ),
    SlotPatch(
        "battle voice line: retry while the driver is busy (site 2)",
        BATTLE_SLOT, BATTLE_BASE, 0x800530AC,
        old=_w(0xAE020018, 0x3C0251EB, 0x8E430044, 0x3442851F, 0x00620018, 0x24020001, 0x00031FC3,
               0xAE420020, 0x00004010, 0x00081143, 0x00431023, _j(0x800531B4), 0xAE420048),
        new=_w(0xAE020018, 0x24430001, _beqz(3, 0x800530B4, 0x800531B4), 0x3C0251EB, 0x8E430044,
               0x3442851F, 0x00620018, 0x24020001, 0xAE420020, 0x00004010, 0x00081143,
               _j(0x800531B4), 0xAE420048),
    ),
)


# Battle engine: a voice clip whose archive size (TOC sectors * 2048) is > 0x7FFF is streamed
# (driver mode 2), otherwise uploaded whole (mode 1); `addiu v0, zero, 0x7fff` at both play sites.
# Trial option (build --whole-sectors N): raise the limit so JP clips of up to N sectors stay whole.
# Not safe as is: the two voice lanes are 32 KB banks at SPU 0x38000/0x40000 and battle sound bank 0
# starts at 0x48000, so a clip over 32 KB overwrites the next bank (TECHNICAL, "Whole-clip limit trial").
WHOLE_LIMIT_SITES = (0x80052CD0, 0x80053078)
WHOLE_LIMIT_OLD = 0x24027FFF


def whole_limit_patches(sectors: int) -> tuple[SlotPatch, ...]:
    """Slot 1490 patches that make clips of up to ``sectors`` sectors play whole (15 = original)."""
    if sectors == 15:
        return ()
    if not 15 < sectors < 32:
        raise CodePatchError(f"whole-clip limit {sectors} sectors out of range 16..31")
    limit = (sectors + 1) * 2048 - 1                 # ori v0, zero, limit (15 sectors -> 0x7fff)
    return tuple(SlotPatch(f"battle voice: clips up to {sectors} sectors play whole (site {i + 1})",
                           BATTLE_SLOT, BATTLE_BASE, a, old=_w(WHOLE_LIMIT_OLD), new=_w(0x34020000 | limit))
                 for i, a in enumerate(WHOLE_LIMIT_SITES))


FIELD_SLOT = 2292
FIELD_BASE = 0x8002F824           # same load address as the battle engine

# Dialogue portrait renderer 0x8004e334 (portraits are always mirrored here: x1 = x0 - w),
# per-tile uv + packet copy block 0x8004e454-0x8004e54c. Original: u0 = u - 1, and a tile
# at sheet column u = 0 is clamped to u0 = 0 with the width cut by one, so it maps 15
# texels over 16 pixels: invisible at 1x (the same texels are sampled), a 1-texel seam
# with upscaled rendering or HD texture packs (reported on young Lucian, Platina, Odin).
# New: src/vpundub/asm/portrait_tile.s (u0 = 0x7f from the 8bpp page to the left, the
# copied packet's tpage x base - 1), then nop padding up to 0x8004e550.
_PORTRAIT_TILE_OLD = bytes.fromhex(
    "020084910400c5850600c88503008991ffff8424040081042110850021200000ffffa524211085000001"
    "42280200401421102801ffffa5240001422802004014ff008230ffff0825001a0900251043000c00c2a4"
    "211085000d00c390ff004230001a0300251043001400c2a421102801ff0042300c00c390001202002518"
    "62001c00c3a41d00c2901400c39000120200251862000300e0102400c3a43f390108407f022400008295"
    "000000000e00c2a40880093ce0f0298d2140c00020000a250000028d0400038d0800048d0c00058d0000"
    "22ad040023ad080024ad0c0025ad10000825f6ff0a15100029250000028d0400038d000022ad040023ad")
_PORTRAIT_TILE_CODE = bytes.fromhex(
    "020084910400c5850600c885030089912508000010008014ffff84241600c29400000000800143308000"
    "6338080060140f004330060060108100a32c04006010000000007f000424030000100100012425200000"
    "ffffa52421108500000142280200401421102801ffffa524000142280200401400000000ffff08252110"
    "8500211828010c00c4a00d00c9a01400c2a01500c9a01c00c4a01d00c3a02400c2a02500c3a00300e014"
    "407f022400008295000000000e00c2a40880093ce0f0298d2540c0002800ca240000028d040008250000"
    "22adfcff0a150400292504002010eeff229500000000ffff4224eeff22a5")
_PORTRAIT_TILE_NEW = _PORTRAIT_TILE_CODE.ljust(len(_PORTRAIT_TILE_OLD), b"\0")

SLOT_PATCHES += (
    SlotPatch(
        "mirrored portrait tiles at u=0: exact texel span",
        FIELD_SLOT, FIELD_BASE, 0x8004E454, old=_PORTRAIT_TILE_OLD, new=_PORTRAIT_TILE_NEW,
    ),
)


# Dialogue window task func_8004bf6c, voice start block 0x8004d7fc-0x8004d877: the original sets the
# "playing" flags, then stores the driver's answer as the channel; a -1 (no free SPU voice, or a stream
# flag set) becomes channel 255 and the "voice done" test reads past the 8 channel records and never
# ends (soft lock: Loki, ch. 8, "Ha ha ha! Such power! Wonderful!" started while the battle-end sounds
# held every SPU voice; US code and driver). New (src/vpundub/asm/field_voice_retry.s): call first, on
# -1 change nothing so the block runs again next frame. TECHNICAL.md, "Field voice start retry".
_FIELD_VOICE_OLD = bytes.fromhex(
    "ffff42342410a2000008033c25104300380322ae0880013c210824000df22290407f0524020042340880013c2108"
    "24000df222a00880023c86fd429002000624c01002000880013c2108220008f2248c81f8000c213800000880033c"
    "86fd639000000000c01803000880013c210823000cf222a04336010800000000")
_FIELD_VOICE_NEW = bytes.fromhex(
    "0880023c86fd4290407f0524c09002000880013c2108320008f2248c0200062481f8000c21380000ffff03243800"
    "43100880013c210832000cf222a00df2239000000000020063340df223a03803228efffb033cffff633424104300"
    "0008033c2510430043360108380322ae00000000000000000000000000000000")
FIELD_VOICE_PATCHES: tuple[SlotPatch, ...] = (
    SlotPatch("dialogue window voice: retry while the driver is busy", FIELD_SLOT, FIELD_BASE, 0x8004D7FC,
              old=_FIELD_VOICE_OLD, new=_FIELD_VOICE_NEW),
)
SLOT_PATCHES += FIELD_VOICE_PATCHES


# Battle-end task func_8006bd44, case 2 (0x8006c0dc-0x8006c193): the original waits a fixed 62 frames
# after starting the music fade-out, then decompresses the victory music over the sequence buffer the
# battle music still plays from; a late fade (turbo, PSP timing) leaves a channel playing, which reads
# the new data, leaves the buffer and loops forever in the sequencer interrupt (hang before the last
# enemy's death animation, US discs too). New (src/vpundub/asm/battle_music_stop.s): stop every music
# channel (as func_8001a5f8 does) before the load. TECHNICAL.md, "Battle-end music race".
_BATTLE_MUSIC_OLD = bytes.fromhex(
    "1000228e0000000002004018ffff4224100022ae1000228e0000000054004014000000000880043ce0c3848cdc63"
    "000c00000000010042384d004010000000000880043ce0c3848c326a000c212800000880043ce4c3848c8848000c"
    "01000524213000001900032421380000060023a20880033ca417638c218040000000658c0880043ce0c3848c1864"
    "000c2128650021300002213800000880053ca417a58c0880043cd8c3848cb048000c0400a52493b0010800000000")
_BATTLE_MUSIC_NEW = bytes.fromhex(
    "1000228e0880033c04004018ffff4224100022ae5600401400000000e0c3708cdc63000c21200002510040142128"
    "0000326a000c543200aedc92000c2000048ee560000c212000025432058ec875000c21200000d892000c2000048e"
    "0880043ce4c3848c8848000c0100052421200002218040000880033ca417728c19000324060023a20000458e2130"
    "0000213800001864000c2128450221300002213800000880043cd8c3848cb048000c0400452693b0010800000000")
BATTLE_MUSIC_PATCHES: tuple[SlotPatch, ...] = (
    SlotPatch("battle end: stop the battle music before the victory music overwrites it", BATTLE_SLOT,
              BATTLE_BASE, 0x8006C0DC, old=_BATTLE_MUSIC_OLD, new=_BATTLE_MUSIC_NEW),
)
SLOT_PATCHES += BATTLE_MUSIC_PATCHES


# Battle engine task 0x80056ae0 (a battle effect's two looping bank sounds 0x23/0x24, faded out over
# frames, then stopped): it keeps the driver track numbers and never checks them again. With all 8
# driver tracks busy the driver gives a new voice clip one of those tracks, and the task fades that
# voice out and stops it (first Loki fight, Arngrim's PWS after Mystina's and Aelia's attacks:
# "Final Blast!" at ~3 % for 0.9 s; the same on the US disc). New body 0x80056b78-0x80056d0b
# (src/vpundub/asm/se_handle_check.s): volume and stop calls only while the track still holds the
# task's own sound (track +0x112c != 0, +0x1130 == 0x23 / 0x24); the frame grows by 8 bytes ($19 and
# the volume are kept there). TECHNICAL.md, "Stale sound handle".
_SE_TASK_BODY_OLD = bytes.fromhex(
    "0c00439200000000050060100100022423006210ff0030322c5b01080000000023000424f2ff0524007f"
    "3036ffff10322b31010c2130000224000424f4ff0524213000022b31010c100042a201000624ff003132"
    "21382002110042a20880043ce0c3848c10004592000210241000b0af3169000c1400a0af010006240880"
    "043ce0c3848c11004592213820021000b0af3169000c1400a0af275b0108000000000880043ce0c3848c"
    "100045921400428e213800021400a0af03120200ff004630801002000002422400140200031402003169"
    "000c1000a2af0880043ce0c3848c110045921400428e213800021400a0af03120200ff00463080100200"
    "0002422400140200031402003169000c1000a2af1400428e0000000040fe42241600401c140042ae0c00"
    "429200000000010042243c5b01080c0042a20880043ce0c3848c100045925d68000c000000000880043c"
    "e0c3848c110045925d68000c000000000880023c0cc4428c040043920000000021104300301240a02400"
    "bf8f2000b28f1c00b18f1800b08f2800bd270800e00300000000")
_SE_TASK_BODY_CODE = bytes.fromhex(
    "2800b3af0c004392ff003032250060100100022434006214100013241400428e0000000003120200ff00"
    "48302c00a8af801002000002422400140200031402001000a2af1400a0af21605302000085913d001104"
    "13006b26030040102c00a68f3169000c25380002010073261200682af5ff0015000000000c0042921400"
    "498e0300401040fe29252800201d140049ae0c0042920000000001004224230000100c0042a223000424"
    "f2ff05242b31010c007f2636100042a224000424f4ff05242b31010c007f2636110042a2100013240100"
    "02242c00a2af000202241000a2afd9ff00101400a0af21605302000085911500110413006b2603004010"
    "010073265d68000c000000001200682af6ff0015000000000880023c0cc4428c04004392000000002110"
    "4300301240a02400bf8f2800b38f2000b28f1c00b18f1800b08f0800e0033000bd270880043ce0c3848c"
    "0c00a010ffffa8240049080080500800404108002140090121400a01214088003011098d2c11028d2648"
    "2b010200201100000000251000000800e00300000000")
_SE_TASK_BODY_NEW = _SE_TASK_BODY_CODE.ljust(len(_SE_TASK_BODY_OLD), b"\0")

SE_HANDLE_PATCHES: tuple[SlotPatch, ...] = (
    SlotPatch("effect sound task: frame 0x28 -> 0x30", BATTLE_SLOT, BATTLE_BASE, 0x80056AE0,
              old=_w(0x27BDFFD8), new=_w(0x27BDFFD0)),        # addiu $sp, $sp, -0x28 -> -0x30
    SlotPatch("effect sound task: touch only its own driver tracks", BATTLE_SLOT, BATTLE_BASE, 0x80056B78,
              old=_SE_TASK_BODY_OLD, new=_SE_TASK_BODY_NEW),
)
SLOT_PATCHES += SE_HANDLE_PATCHES


# Battle engine voice file task func_80052a78, task end (state 0x63, 0x80052dc0-0x80052e07): it clears
# its owner's "current voice task" pointer (character +0x14) without checking that the pointer is still
# its own. A long JP Great Magic chant that outlasts the start of the character's follow-up line clears
# the pointer to the new line, and the turn code then waits until that line has sat through both of its
# 999-frame tag waits (~40 s; Gandar's Shadow Servant; same code in the JP release). New
# (src/vpundub/asm/voice_owner_check.s): clear it only when it points to this task.
# TECHNICAL.md, "Voice task owner pointer".
_VOICE_OWNER_OLD = bytes.fromhex(
    "1400228e0600238601004224140022ae1400228e200020ae2b10430005004010180020ae4000238e01000224"
    "10006214000000000c00228e000000000200401000000000140040ac")
_VOICE_OWNER_NEW = bytes.fromhex(
    "1400228e0600238601004224140022ae0c00258e180020ae2b10430004004010200020ae4000238e01000224"
    "100062141400a38c0400a0100000000002007114000000001400a0ac")
VOICE_OWNER_PATCHES: tuple[SlotPatch, ...] = (
    SlotPatch("voice task end: clear the owner's voice task pointer only if it is this task", BATTLE_SLOT,
              BATTLE_BASE, 0x80052DC0, old=_VOICE_OWNER_OLD, new=_VOICE_OWNER_NEW),
)
SLOT_PATCHES += VOICE_OWNER_PATCHES


class CodePatchError(ValueError):
    pass


def patch_exe(exe: bytes, patches: tuple[CodePatch, ...] = PATCHES) -> bytes:
    """Apply ``patches`` to a US boot executable, checking the original bytes."""
    if exe[:8] != b"PS-X EXE":
        raise CodePatchError("not a PS-X EXE")
    out = bytearray(exe)
    for p in patches:
        cur = bytes(out[p.offset:p.offset + len(p.old)])
        if cur != p.old:
            raise CodePatchError(f"{p.name}: expected {p.old.hex()} at {p.addr:#x}, found {cur.hex()}")
        out[p.offset:p.offset + len(p.new)] = p.new
    return bytes(out)


def patch_data(data: bytes, patches) -> bytes:
    """Apply ``SlotPatch``es to decompressed slot data, checking the original bytes."""
    out = bytearray(data)
    for p in patches:
        cur = bytes(out[p.offset:p.offset + len(p.old)])
        if cur != p.old:
            raise CodePatchError(f"{p.name}: expected {p.old.hex()} at {p.addr:#x}, found {cur.hex()}")
        out[p.offset:p.offset + len(p.new)] = p.new
    return bytes(out)


def slot_patches(patches: tuple[SlotPatch, ...] = SLOT_PATCHES) -> dict[int, list[SlotPatch]]:
    per: dict[int, list[SlotPatch]] = {}
    for p in patches:
        per.setdefault(p.slot, []).append(p)
    return per


def patched_slot_data(us_entry: bytes, patches) -> bytes:
    """Decompressed contents the patched slot must have."""
    return patch_data(slz.decompress(us_entry), patches)


def apply_slot_patches(us_entry_of, new: dict[int, bytes],
                       patches: tuple[SlotPatch, ...] = SLOT_PATCHES) -> dict[int, bytes]:
    """Return ``new`` with the SLZ code slots patched (the original token stream is
    kept, see ``slz.patch_block``, so the slot does not grow)."""
    new = dict(new)
    for slot, ps in slot_patches(patches).items():
        src = us_entry_of(slot)
        if slot in new:
            raise CodePatchError(f"slot {slot} already modified")
        blob = slz.patch_block(src, patched_slot_data(src, ps))
        new[slot] = blob + b"\0" * (-len(blob) % 4)
    return new


def inject_records(base: int, old: bytes, new: bytes, gap: int = 16) -> bytes:
    """Guarded RAM patch for emulator tests, from a code slot as the reference disc and as the
    test disc decompress it (loaded at ``base``): records ``u32 address, u32 length, old bytes,
    new bytes`` for every run where they differ (runs closer than ``gap`` bytes are joined).
    A savestate made on the reference disc may already hold the slot in RAM, where a later load
    from the test disc never replaces it; the runner writes ``new`` only where RAM still holds
    exactly ``old`` (the slot is resident and unpatched). b"" when the two are the same."""
    if len(old) != len(new):
        raise CodePatchError(f"slot sizes differ: {len(old)} / {len(new)}")
    runs: list[list[int]] = []
    for i in range(len(old)):
        if old[i] != new[i]:
            if runs and i - runs[-1][1] < gap:
                runs[-1][1] = i + 1
            else:
                runs.append([i, i + 1])
    return b"".join(struct.pack("<II", base + a, b - a) + old[a:b] + new[a:b] for a, b in runs)
