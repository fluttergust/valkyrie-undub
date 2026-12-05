# Battle engine (archive slot 1490, decompressed to 0x8002f824): replacement for
# 0x80052dc0-0x80052e07 (18 words) of the voice file task func_80052a78, state 0x63
# (a line has ended: next line or task end).
#
# Original: index++ (+0x14); +0x20 = +0x18 = 0; if more lines and +0x40 != 1, back to
# state 3 (0x80052e30); otherwise the task ends: owner = +0xC, `if (owner) owner->+0x14 = 0`,
# then the end callback (+0x2C) and the free (0x80052e08 on, unchanged).
# The owner's +0x14 is the character's "current voice task" pointer. When the Great Magic
# chant (a voice task of the same character) ends after the turn code has already started the
# character's follow-up line (func_80032920 stores the new task there), the chant clears the
# pointer to the new task. The turn code (end-of-action check, battle.c func_80053320 caller)
# then never finds the line ready, never cuts its 999-frame tag waits short (+0x28 = 0,
# +0x40 = 1) and the turn waits until the line task has played both lines on its own (~40 s;
# Gandar's Shadow Servant with the longer JP chant; the same code is in the JP release).
#
# New: the same steps, with the owner check `owner->+0x14 == this task` before the clear.
# Room: the original reloads +0x14 right after storing it (dropped), the owner load takes its
# place, `sw $0, 0x20` moves into the delay slot of the "more lines" branch and the owner's
# +0x14 load into the delay slot of `bne` (harmless on the other path:
# $3 and $5 are dead there; $4 = 3 for 0x80052e30 is untouched). With owner == 0 the load
# reads 0x14(0) (KUSEG RAM, no exception) and the beqz skips the store.
# Assemble: llvm-mc -triple=mipsel -mcpu=mips1 -filetype=obj voice_owner_check.s
.set noreorder
.set noat
.set nomacro
.org 0                          # 0x80052dc0
    lw    $2, 0x14($17)         # line index
    lh    $3, 6($17)            # line count
    addiu $2, $2, 1
    sw    $2, 0x14($17)
    lw    $5, 0xC($17)          # owner (character object); not in the beqz delay slot: the
                                # target's first instruction uses it (R3000 load delay)
    sw    $0, 0x18($17)
    sltu  $2, $2, $3
    beqz  $2, end               # no more lines
    sw    $0, 0x20($17)
    lw    $3, 0x40($17)
    addiu $2, $0, 1
    bne   $3, $2, 0x40          # -> 0x80052e30 (state 3: next line); offsets are from the delay slot
end:
    lw    $3, 0x14($5)          # owner's current voice task
    beqz  $5, 0x10              # -> 0x80052e08 (no owner)
    nop
    bne   $3, $17, 0x8          # -> 0x80052e08: the owner already has another task
    nop
    sw    $0, 0x14($5)
                                # 0x80052e08: end callback, free (unchanged)
