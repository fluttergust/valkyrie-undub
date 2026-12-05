# Battle engine (archive slot 1490, decompressed to 0x8002f824): replacement for the body
# 0x80056b78-0x80056d0b (101 words) of the task 0x80056ae0 (a battle effect's two looping
# bank sounds 0x23/0x24: case 0 starts them, case 1 fades both out each frame with
# volume = pitch offset = state+0x14 >> 8, then the last case stops them).
#
# The task keeps the driver track numbers (1-8) in state+0x10/+0x11 and never checks them
# again. When all 8 tracks are busy (e.g. Mystina's and Aelia's attacks before a PWS),
# the driver hands a newly requested voice clip one of those tracks; the task then fades
# that voice out and stops it (first Loki fight: Arngrim's "Final Blast!" at ~3 % volume,
# cut after 0.9 s; the same on the US disc). New: the fade and stop calls run only while
# the track still plays the task's own sound (driver track +0x112c != 0 and +0x1130 ==
# 0x23 / 0x24, the bank sound id func_80019b70 stores there).
#
# Entry (unchanged code before 0x80056b78): $18 task state, $17 pan 0..0x7f; frame
# grown from 0x28 to 0x30 by the prologue patch at 0x80056ae0 ($19 saved at 0x28, the
# volume kept at 0x2c across the calls). Case 0 now also goes through the check (the
# tracks were just handed out and hold the sounds, so nothing changes there).
# Driver: *0x8007c3e0, tracks at +0x112c, stride 0x34.
# Assemble: llvm-mc -triple=mipsel -mcpu=mips1 -filetype=obj se_handle_check.s
.set noreorder
.set noat
.set nomacro
.org 0
    sw    $19, 0x28($sp)
    lbu   $3, 0xc($18)        # case
    andi  $16, $17, 0xff      # pan
    beqz  $3, CASE0
    addiu $2, $zero, 1
    bne   $3, $2, LAST
    addiu $19, $zero, 0x10    # (delay slot, all paths) state offset of the first track number

# case 1: fade both sounds; volume v = state+0x14 >> 8, pitch 0x200 + 4 v
    lw    $2, 0x14($18)
    nop
    sra   $2, $2, 8
    andi  $8, $2, 0xff
    sw    $8, 0x2c($sp)       # volume
    sll   $2, $2, 2
    addiu $2, $2, 0x200
    sll   $2, $2, 16
    sra   $2, $2, 16
    sw    $2, 0x10($sp)       # pitch (stack argument; func_8001a4c4 only reads it)
    sw    $zero, 0x14($sp)
# set volume/pan/pitch of both tracks, each only if it still holds the task's sound
APPLY:
    addu  $12, $18, $19
    lbu   $5, 0($12)          # track
    bal   CHECK
    addiu $11, $19, 0x13      # its sound id: 0x23 / 0x24
    beqz  $2, APPLY_NEXT
    lw    $6, 0x2c($sp)       # volume
    jal   0x8001a4c4
    or    $7, $16, $zero      # pan
APPLY_NEXT:
    addiu $19, $19, 1
    slti  $8, $19, 0x12
    bnez  $8, APPLY
    nop
    lbu   $2, 0xc($18)
    lw    $9, 0x14($18)
    beqz  $2, NEXT_CASE       # case 0 done
    addiu $9, $9, -0x1c0      # (delay slot) case 1: next volume
    bgtz  $9, EPILOGUE
    sw    $9, 0x14($18)
NEXT_CASE:
    lbu   $2, 0xc($18)
    nop
    addiu $2, $2, 1
    b     EPILOGUE
    sb    $2, 0xc($18)

# case 0: start both sounds, then volume 1, pitch 0x200
CASE0:
    addiu $4, $zero, 0x23
    addiu $5, $zero, -0xe
    jal   0x8004c4ac
    ori   $6, $17, 0x7f00
    sb    $2, 0x10($18)
    addiu $4, $zero, 0x24
    addiu $5, $zero, -0xc
    jal   0x8004c4ac
    ori   $6, $17, 0x7f00
    sb    $2, 0x11($18)
    addiu $19, $zero, 0x10
    addiu $2, $zero, 1
    sw    $2, 0x2c($sp)
    addiu $2, $zero, 0x200
    sw    $2, 0x10($sp)
    b     APPLY
    sw    $zero, 0x14($sp)

# last case: stop both sounds, free the task
LAST:
    addu  $12, $18, $19
    lbu   $5, 0($12)
    bal   CHECK
    addiu $11, $19, 0x13
    beqz  $2, LAST_NEXT
    addiu $19, $19, 1         # (delay slot) next track number
    jal   0x8001a174          # stop track
    nop
LAST_NEXT:
    slti  $8, $19, 0x12
    bnez  $8, LAST
    nop
    lui   $2, 0x8008
    lw    $2, -0x3bf4($2)     # *0x8007c40c
    lbu   $3, 4($18)
    nop
    addu  $2, $2, $3
    sb    $zero, 0x1230($2)
EPILOGUE:
    lw    $31, 0x24($sp)
    lw    $19, 0x28($sp)
    lw    $18, 0x20($sp)
    lw    $17, 0x1c($sp)
    lw    $16, 0x18($sp)
    jr    $31
    addiu $sp, $sp, 0x30

# $4 = driver; $2 != 0 if track $5 (0: none) is playing and holds sound $11. Uses $8-$10.
CHECK:
    lui   $4, 0x8008
    lw    $4, -0x3c20($4)
    beqz  $5, CHECK_NO
    addiu $8, $5, -1
    sll   $9, $8, 4
    sll   $10, $8, 2
    sll   $8, $8, 5
    addu  $8, $8, $9
    addu  $8, $8, $10         # (track - 1) * 0x34
    addu  $8, $4, $8
    lw    $9, 0x1130($8)
    lw    $2, 0x112c($8)
    xor   $9, $9, $11
    beqz  $9, CHECK_RET
    nop
CHECK_NO:
    or    $2, $zero, $zero
CHECK_RET:
    jr    $31
    nop
