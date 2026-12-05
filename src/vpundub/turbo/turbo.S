# Held-button turbo (TECHNICAL "Native turbo"): entered from PsyQ VSync's wait path, 0x8001FE1C
# (`blez a0, 0x8001FE3C; nop` replaced by `j turbo; nop`), with a0 >= 0 and != 1 (the wait asked for: 0 = the next
# vblank, n > 1 = n vblanks since VSync last returned) and s1 = scanlines since VSync last returned (root
# counter 1: the frame's work so far).
#
# While L2 and R2 are both held (pad 1 buffer 0x8002B6C8: status 0, id 0x4n digital pad or 0x7n DualShock in
# analog mode, buttons high byte bits 0 / 1 both clear), the wait is cut to a third: a normal frame would last max(n, ceil(work / 263)) fields;
# wait until 3 x (scanlines since the last return) reaches that, then go to VSync's own bookkeeping tail
# (0x8001FEC4: this vblank and scanline become "the last ones"). Otherwise: the two replaced instructions.
#
# No variables, no multiply (HI / LO untouched), t0-t9 only, MIPS I with its load delays. Lives in a dead function
# of the boot executable (always loaded; nothing in the BIOS kernel area, which the PSP's PS1 emulator uses).
.set noreorder
.set noat
.text
.globl turbo
turbo:
    lui   $t0, 0x8003
    lbu   $t1, -0x4938($t0)         # 0x8002B6C8: status, 0 = data valid
    lbu   $t2, -0x4937($t0)         # id
    lbu   $t3, -0x4935($t0)         # buttons, high byte (0 = pressed): bit 0 L2, bit 1 R2
    bnez  $t1, normal
    srl   $t2, $t2, 4
    xori  $t5, $t2, 7
    beqz  $t5, 0f                   # DualShock, analog mode
    andi  $t3, $t3, 3
    xori  $t5, $t2, 4
    bnez  $t5, normal               # nor a digital pad: another device, its bytes mean something else
    nop
0:  bnez  $t3, normal               # L2 and R2 not both held
    move  $t1, $a0
    # No turbo while a voice line plays (2026-11-29): the sound driver (0x800964B4, in the boot executable's
    # data) has 8 tracks at +0x112C (0x800975E0, stride 0x34: +0 on, +4 a bank sound id or, for a clip played
    # from a file, the clip's address) and its busy flags +0x10DC..+0x10DF (0x80097590: clip upload in flight,
    # stream starting / running). A track that is on with an address (negative word) is a voice clip.
    lui   $t6, 0x8009
    lw    $t5, 0x7590($t6)
    addiu $t7, $t6, 0x75E0
    bnez  $t5, normal
    addiu $t8, $t6, 0x7780          # past track 7
7:  lw    $t5, 0($t7)
    lw    $t9, 4($t7)
    beqz  $t5, 8f
    addiu $t7, $t7, 0x34
    bltz  $t9, normal
    nop
8:  bne   $t7, $t8, 7b
    nop
    bgtz  $t1, 1f                   # n = max(a0, 1)
    move  $t4, $zero
    li    $t1, 1
1:  addiu $t1, $t1, -1              # t4 = n fields, in scanlines
    bgtz  $t1, 1b
    addiu $t4, $t4, LINES
    move  $t2, $zero
2:  sltu  $t5, $t2, $s1             # t2 = the work rounded up to whole fields
    beqz  $t5, 3f
    nop
    b     2b
    addiu $t2, $t2, LINES
3:  sltu  $t5, $t2, $t4
    beqz  $t5, 4f
    lw    $t7, -0x40A0($t0)         # D_8002BF60: -> root counter 1
    move  $t2, $t4                  # t2 = the normal frame time, scanlines
4:  lw    $t8, -0x409C($t0)         # D_8002BF64: the counter when VSync last returned
5:  lw    $t9, 0($t7)
    nop
    subu  $t9, $t9, $t8
    andi  $t9, $t9, 0xFFFF
    sll   $t5, $t9, 1
    addu  $t9, $t9, $t5             # x 3: the cap
    sltu  $t5, $t9, $t2
    bnez  $t5, 5b
    nop
    j     0x8001FEC4
    nop
normal:
    bgtz  $a0, 6f
    nop
    j     0x8001FE3C                # a0 == 0: the replaced blez's target
    nop
6:  j     0x8001FE24                # a0 > 1: its fall-through
    nop
