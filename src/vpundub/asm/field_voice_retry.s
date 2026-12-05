# Field engine (archive slot 2292, decompressed to 0x8002f824): replacement for the
# dialogue window's voice start block 0x8004d7fc-0x8004d877 (31 words) in the window task
# func_8004bf6c.
#
# Original: the block marks the voice as started (window +0x338: clear 0x4000000 "start
# pending", set 0x8000000 "playing"; D_8007f20d[k] |= 2), then calls func_8003e204 (driver
# play, mode 2 stream) and stores its result as the channel in D_8007f20c[k]. The driver
# returns -1 when it cannot start a stream (no free SPU voice: free ring +0x44 == +0x48;
# or flags +0x10dc / +0x10df set). The byte 0xff is then kept as channel 255, and the
# "voice done" test at 0x8004d8ac (func_8001a100(drv, 255)) reads past the 8 channel
# records, finds a non-zero word, and the window waits forever (Loki, ch. 8 undub
# replay: "Ha ha ha! Such power! Wonderful!" started while every SPU voice was taken by
# the battle-end sounds; the same code and driver on the US disc).
#
# New: call the driver first; on -1 change nothing (0x4000000 stays set, so the block
# runs again next frame and the line starts once a voice is free); otherwise store the
# channel and set the flags as before. $18 ($s2) holds k * 8 across the call (it is
# only restored after 0x8004d90c).
# Assemble: llvm-mc -triple=mipsel -mcpu=mips1 -filetype=obj field_voice_retry.s
.set noreorder
.set noat
.set nomacro
.org 0                          # 0x8004d7fc
    lui   $2, 0x8008
    lbu   $2, -0x27a($2)        # k = D_8007fd86
    addiu $5, $zero, 0x7f40     # volume / pan
    sll   $18, $2, 3
    lui   $1, 0x8008
    addu  $1, $1, $18
    lw    $4, -0xdf8($1)        # clip = D_8007f208[k]
    addiu $6, $zero, 2          # mode 2
    jal   0x8003e204
    addu  $7, $zero, $zero
    addiu $3, $zero, -1
    beq   $2, $3, 0xe0          # busy -> 0x8004d90c, retry next frame
    lui   $1, 0x8008
    addu  $1, $1, $18
    sb    $2, -0xdf4($1)        # D_8007f20c[k] = channel
    lbu   $3, -0xdf3($1)
    nop
    ori   $3, $3, 2
    sb    $3, -0xdf3($1)        # D_8007f20d[k] |= 2
    lw    $2, 0x338($17)
    lui   $3, 0xfbff
    ori   $3, $3, 0xffff
    and   $2, $2, $3            # clear 0x4000000
    lui   $3, 0x0800
    or    $2, $2, $3            # set 0x8000000
    j     0x8004d90c
    sw    $2, 0x338($17)
    nop
    nop
    nop
    nop
