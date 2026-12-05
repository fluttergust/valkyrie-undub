# Battle engine (archive slot 1490, decompressed to 0x8002f824): replacement for case 2 of
# the battle-end task func_8006bd44, 0x8006c0dc-0x8006c193 (46 words).
#
# Original: case 1 starts a music fade-out (func_8001a7e0(drv, 0x3c)) and sets a 0x3e frame
# counter; case 2 counts it down, waits until the driver has no voice / upload pending
# (func_80018f70), then decompresses the victory music (func_800122c0) straight over the
# sequence buffer 0x801fb000 that the battle music is still playing from. Nothing stops
# the battle music: the code relies on the fade (run by the sequencer's root counter 2
# interrupt) reaching volume 0, which stops the sequencer, within those 62 game frames. It
# does so with 3-4 frames to spare; when the fade is late (the build's L2+R2 turbo, or
# a PSP's timing) a channel still playing reads the new data's order list, jumps outside
# the buffer and the interrupt handler interprets zero-delay commands forever (game hangs
# just before the last enemy's death animation; TECHNICAL.md, "Battle-end music race").
#
# New: the same wait and busy test, then stop the sequencer the way func_8001a5f8 (start
# music) does before it changes the buffer: DisableEvent(drv+0x20); drv+0x3254 = 0;
# func_80018394 (all channels off, +0x40 bit 0 cleared); SpuSetKey(0, drv+0x3254);
# EnableEvent. When the fade has already ended this changes nothing. The victory music
# sets the volume again when it starts. $16/$18 ($s0/$s2) are free here (restored at
# 0x8006c24c). DisableEvent / EnableEvent are BIOS stubs that do not read $4 in their
# first instruction, so $4 is loaded in the call's delay slot.
# Assemble: llvm-mc -triple=mipsel -mcpu=mips1 -filetype=obj battle_music_stop.s
.set noreorder
.set noat
.set nomacro
.org 0                          # 0x8006c0dc
    lw    $2, 0x10($17)         # counter
    lui   $3, 0x8008
    blez  $2, 0x10              # 0 -> 0x8006c0f8 (it never goes below 0); offsets are from the delay slot
    addiu $2, $2, -1
    sw    $2, 0x10($17)
    bnez  $2, 0x158             # -> 0x8006c24c (frame end)
    nop
    lw    $16, -0x3c20($3)      # drv = D_8007c3e0
    jal   0x80018f70            # voice / stream / upload pending?
    addu  $4, $16, $zero
    bnez  $2, 0x144             # busy -> 0x8006c24c, again next frame
    addu  $5, $zero, $zero
    jal   0x8001a8c8            # (original) tempo reset
    sw    $zero, 0x3254($16)
    jal   0x80024b70            # DisableEvent(drv+0x20)
    lw    $4, 0x20($16)
    jal   0x80018394            # stop every music channel
    addu  $4, $16, $zero
    lw    $5, 0x3254($16)
    jal   0x8001d720            # SpuSetKey(0, voices keyed off)
    addu  $4, $zero, $zero
    jal   0x80024b60            # EnableEvent(drv+0x20)
    lw    $4, 0x20($16)
    lui   $4, 0x8008
    lw    $4, -0x3c1c($4)       # D_8007c3e4
    jal   0x80012220            # r = sequence buffer
    addiu $5, $zero, 1
    addu  $4, $16, $zero
    addu  $16, $2, $zero
    lui   $3, 0x8008
    lw    $18, 0x17a4($3)       # q = D_800817a4
    addiu $3, $zero, 0x19
    sb    $3, 6($17)            # next case 0x19
    lw    $5, 0($18)
    addu  $6, $zero, $zero
    addu  $7, $zero, $zero
    jal   0x80019060            # upload the victory sound bank
    addu  $5, $18, $5
    addu  $6, $16, $zero
    addu  $7, $zero, $zero
    lui   $4, 0x8008
    lw    $4, -0x3c28($4)       # D_8007c3d8
    jal   0x800122c0            # decompress the victory music into r
    addiu $5, $18, 4
    j     0x8006c24c
    nop
