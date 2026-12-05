/* Camp menu Configure page: the same "Subtitles" row (ON/OFF) as the title Configuration screen (optmenu.S).
 *
 * src/vpsub/options.py links it at the end of the Configure page's code (archive slot 2184 item 0, loaded at
 * 0x80059EE0 into the camp engine's page buffer, which holds pages up to 35700 B: slot 2179) and patches the page:
 *   - the camp engine's item table (32-byte items at 0x8004C584 + 0x20 i, shared by every page) has no free row,
 *     so cmp_enter (the page's init) writes the row into item 0x57 (all zero, linked from nowhere), links Voice
 *     Vol (0x8C) down and the top bar (Default 0x13, Original 0x19) up to it and sends Default/Original's confirm
 *     to cmp_default / cmp_original; cmp_leave (the page's leave) puts all of that back.
 *   - cmp_item (the row's per-frame handler): Left/Right toggles, with the menu sound (as Face display,
 *     func_8005AE48); Down scrolls back to the top bar, as Voice Vol's handler did (its Down is disabled).
 *   - cmp_draw wraps the page's value draw (func_8005AC04) and adds the label (green, as the title screen's
 *     Subtitles label) and the value (as Face display's ON/OFF); the hint box comes
 *     from Face display's help case (the help switch entry for item 0x57 is patched to it).
 *   - cmp_leave also writes the card options file (bu00:BASLUSP01156VPOPT, as optmenu.S) when the value is not
 *     the one the page was entered with.
 * The flag is the third byte of the options block at 0x800236C0 (options.py). R3000: no loaded register is used
 * by the next instruction (load delay; mkpatch checks). */
    .set noreorder
    .set noat
    .section .text.campmenu,"ax",@progbits

    .set ROW, 0x154              /* item y (Voice Vol is at 0x144) */
    .set LBL_X, 0x20
    .set VAL_X, 0x90
    .set LBL_PAL, 3              /* label: (0,112,32), the title screen's Subtitles label (optmenu.S palette 3) */
    .set OPT_VOICE, 0x800236C1
    .set OPT_SUBS, 0x800236C2

    .set ITEM, 0x57              /* the borrowed item */
    .set IT_ROW, 0x8004C584 + 0x57 * 0x20
    .set IT_VOL, 0x8004C584 + 0x8C * 0x20    /* Voice Vol */
    .set IT_DEF, 0x8004C584 + 0x13 * 0x20    /* Default */
    .set IT_ORG, 0x8004C584 + 0x19 * 0x20    /* Original */
    .set CANCEL, 0x8005BA94      /* the page's cancel (every Configure row) */

    /* camp engine (slot 2174) and the Configure page (slot 2184) */
    .set func_8001409C, 0x8001409C   /* EXE: pad vibration on/off (the leave function's call) */
    .set func_8002F974, 0x8002F974   /* allocate a task */
    .set func_80033758, 0x80033758   /* play a menu sound */
    .set func_8003B294, 0x8003B294   /* draw an ASCII string (= ovl0001 func_8003E764) */
    .set func_8005AC04, 0x8005AC04   /* Configure: draw the values */
    .set func_8005AFA0, 0x8005AFA0   /* Configure: Original, confirm */
    .set func_8005B16C, 0x8005B16C   /* Configure: Default, confirm */
    .set func_8005B588, 0x8005B588   /* Configure: scroll task */
    .set D_8005025A, 0x8005025A      /* pad: pressed this frame */
    .set D_8005025C, 0x8005025C      /* pad: pressed or auto-repeat */
    .set D_8004C1B8, 0x8004C1B8      /* menu busy flags (2 = cursor moving, 0x10000000 = scrolling) */
    .set D_8004C1AC, 0x8004C1AC      /* game state pointer; +0x31A decide button */
    .set F_WRITE, 2
    .set IMG_LEN, 0x180

/* ---------------------------------------------------------------- input */
    .globl cmp_item
cmp_item:
    addiu $sp, $sp, -24
    sw    $ra, 16($sp)
    lui   $t0, %hi(D_8004C1B8)
    lw    $t0, %lo(D_8004C1B8)($t0)
    lui   $t1, 0x1000
    ori   $t1, $t1, 2
    and   $t0, $t0, $t1
    bnez  $t0, 9f                /* cursor moving or page scrolling */
    lui   $t4, %hi(D_8005025A)
    lhu   $t4, %lo(D_8005025A)($t4)
    lui   $t6, %hi(OPT_SUBS)
    andi  $t5, $t4, 0xA000       /* Left or Right pressed: toggle */
    beqz  $t5, 2f
    nop
    lbu   $t7, %lo(OPT_SUBS)($t6)
    addiu $a0, $zero, 1
    xori  $t7, $t7, 1
    sb    $t7, %lo(OPT_SUBS)($t6)
    addu  $a1, $zero, $zero
    jal   func_80033758
    addiu $a2, $zero, 0x7F40
    b     9f
    nop
2:  lui   $t4, %hi(D_8005025C)
    lhu   $t4, %lo(D_8005025C)($t4)
    nop
    andi  $t6, $t4, 0x4000
    beqz  $t6, 9f
    nop
    /* Down to the top bar: scroll back up, as Voice Vol's handler did */
    jal   func_8002F974
    nop
    lui   $v1, %hi(func_8005B588)
    addiu $v1, $v1, %lo(func_8005B588)
    sw    $v1, 0($v0)
    addiu $a0, $zero, -0xB8
    sh    $a0, 0x10($v0)
    lui   $a1, 0x1000
    ori   $a1, $a1, 0x2040
    lui   $v1, %hi(D_8004C1B8)
    lw    $v1, %lo(D_8004C1B8)($v1)
    nop
    or    $v1, $v1, $a1
    lui   $at, %hi(D_8004C1B8)
    sw    $v1, %lo(D_8004C1B8)($at)
9:  lw    $ra, 16($sp)
    addiu $sp, $sp, 24
    jr    $ra
    nop

/* ---------------------------------------------------------------- draw */
    .globl cmp_draw
cmp_draw:
    addiu $sp, $sp, -32
    sw    $ra, 24($sp)
    jal   func_8005AC04
    sw    $s0, 20($sp)
    addiu $a0, $zero, LBL_X
    addiu $a1, $zero, ROW + 1
    lui   $a2, %hi(s_subs)
    addiu $a2, $a2, %lo(s_subs)
    jal   cmp_text
    addiu $a3, $zero, LBL_PAL
    lui   $s0, %hi(OPT_SUBS)
    lbu   $v0, %lo(OPT_SUBS)($s0)
    lui   $a2, %hi(s_off)
    beqz  $v0, 1f
    addiu $a2, $a2, %lo(s_off)
    lui   $a2, %hi(s_on)
    addiu $a2, $a2, %lo(s_on)
1:  addiu $a0, $zero, VAL_X
    addiu $a1, $zero, ROW + 1
    jal   cmp_text
    addu  $a3, $zero, $zero
    lw    $ra, 24($sp)
    lw    $s0, 20($sp)
    jr    $ra
    addiu $sp, $sp, 32

/* cmp_text(a0 = x, a1 = y, a2 = string, a3 = palette): one left-aligned string in window 6 (the rows, so it
   scrolls with the page). */
cmp_text:
    addiu $sp, $sp, -48
    sw    $ra, 40($sp)
    addiu $v0, $zero, 6
    sw    $zero, 0x10($sp)
    sb    $v0, 0x11($sp)         /* window 6 */
    sw    $zero, 0x14($sp)       /* text id (unused) */
    sw    $zero, 0x18($sp)       /* colour 0, as the page's values */
    sh    $a0, 0x1C($sp)
    sh    $a1, 0x1E($sp)
    sw    $zero, 0x20($sp)       /* w, h */
    addiu $a0, $sp, 0x10
    addu  $a1, $a2, $zero
    addu  $a2, $a3, $zero
    jal   func_8003B294
    addu  $a3, $zero, $zero      /* left aligned */
    lw    $ra, 40($sp)
    addiu $sp, $sp, 48
    jr    $ra
    nop

/* ---------------------------------------------------------------- Default / Original */
    .globl cmp_default
cmp_default:
    lui   $t0, %hi(OPT_SUBS)
    addiu $t1, $zero, 1
    j     func_8005B16C
    sb    $t1, %lo(OPT_SUBS)($t0)

/* Original restores the value the page was entered with, under func_8005AFA0's own condition (the decide button
   gs+0x31A in the new presses), tested first because func_8005AFA0 restores gs+0x31A itself. */
    .globl cmp_original
cmp_original:
    lui   $t2, %hi(D_8004C1AC)
    lw    $t2, %lo(D_8004C1AC)($t2)
    lui   $v1, %hi(D_8005025A)
    lhu   $v1, %lo(D_8005025A)($v1)
    lhu   $v0, 0x31A($t2)
    nop
    and   $v0, $v0, $v1
    beqz  $v0, 1f
    lui   $t0, %hi(cmp_orig)
    lbu   $t1, %lo(cmp_orig)($t0)
    lui   $t3, %hi(OPT_SUBS)
    sb    $t1, %lo(OPT_SUBS)($t3)
1:  j     func_8005AFA0
    nop

/* ---------------------------------------------------------------- enter / leave */
/* Replaces the init function's call of func_8002F974 (no arguments; its result goes back to the caller). */
    .globl cmp_enter
cmp_enter:
    move  $t9, $ra
    lui   $t8, %hi(item_row)
    jal   cmp_swap
    addiu $t8, $t8, %lo(item_row)
    move  $ra, $t9
    addiu $t1, $zero, ITEM
    lui   $t0, %hi(IT_VOL + 0xE)
    sh    $t1, %lo(IT_VOL + 0xE)($t0)        /* Voice Vol: down -> the row */
    lui   $t0, %hi(IT_DEF + 0xC)
    sh    $t1, %lo(IT_DEF + 0xC)($t0)        /* Default: up -> the row */
    lui   $t0, %hi(IT_ORG + 0xC)
    sh    $t1, %lo(IT_ORG + 0xC)($t0)        /* Original: up -> the row */
    lui   $t2, %hi(cmp_default)
    addiu $t2, $t2, %lo(cmp_default)
    lui   $t0, %hi(IT_DEF)
    sw    $t2, %lo(IT_DEF)($t0)
    lui   $t2, %hi(cmp_original)
    addiu $t2, $t2, %lo(cmp_original)
    lui   $t0, %hi(IT_ORG)
    sw    $t2, %lo(IT_ORG)($t0)
    lui   $t0, %hi(OPT_SUBS)
    lbu   $t1, %lo(OPT_SUBS)($t0)
    lui   $t2, %hi(cmp_orig)
    j     func_8002F974
    sb    $t1, %lo(cmp_orig)($t2)

/* Replaces the leave function's call of func_8001409C(a0, a1, a2), kept. */
    .globl cmp_leave
cmp_leave:
    addiu $sp, $sp, -40
    sw    $ra, 32($sp)
    sw    $a0, 16($sp)
    sw    $a1, 20($sp)
    jal   cmp_card_save
    sw    $a2, 24($sp)
    lui   $t8, %hi(item_zero)
    jal   cmp_swap
    addiu $t8, $t8, %lo(item_zero)
    addiu $t1, $zero, 0x19
    lui   $t0, %hi(IT_VOL + 0xE)
    sh    $t1, %lo(IT_VOL + 0xE)($t0)        /* the game's links and confirms again */
    addiu $t1, $zero, 0x8C
    lui   $t0, %hi(IT_DEF + 0xC)
    sh    $t1, %lo(IT_DEF + 0xC)($t0)
    lui   $t0, %hi(IT_ORG + 0xC)
    sh    $t1, %lo(IT_ORG + 0xC)($t0)
    lui   $t2, %hi(func_8005B16C)
    addiu $t2, $t2, %lo(func_8005B16C)
    lui   $t0, %hi(IT_DEF)
    sw    $t2, %lo(IT_DEF)($t0)
    lui   $t2, %hi(func_8005AFA0)
    addiu $t2, $t2, %lo(func_8005AFA0)
    lui   $t0, %hi(IT_ORG)
    sw    $t2, %lo(IT_ORG)($t0)
    lw    $a0, 16($sp)
    lw    $a1, 20($sp)
    lw    $a2, 24($sp)
    lw    $ra, 32($sp)
    j     func_8001409C
    addiu $sp, $sp, 40

/* cmp_swap(t8 = 32-byte item): copies it to item 0x57. Uses t0..t3, t8 only. */
cmp_swap:
    lui   $t0, %hi(IT_ROW)
    addiu $t0, $t0, %lo(IT_ROW)
    addiu $t1, $t0, 0x20
1:  lw    $t2, 0($t8)
    addiu $t8, $t8, 4
    addiu $t0, $t0, 4
    bne   $t0, $t1, 1b
    sw    $t2, -4($t0)
    jr    $ra
    nop

/* ---------------------------------------------------------------- card */
/* Writes the card file (creating it, 1 block, if missing) when Subtitles is not the value the page was entered
   with. Errors (no card, unformatted, full) are silent. */
cmp_card_save:
    addiu $sp, $sp, -32
    sw    $ra, 24($sp)
    lui   $t0, %hi(OPT_VOICE)
    lbu   $t8, %lo(OPT_VOICE)($t0)
    lbu   $t9, %lo(OPT_SUBS)($t0)
    lui   $t1, %hi(cmp_orig)
    lbu   $t1, %lo(cmp_orig)($t1)
    nop
    beq   $t9, $t1, 9f           /* unchanged */
    lui   $t2, %hi(img_data)
    addiu $t2, $t2, %lo(img_data)
    sb    $t8, 9($t2)
    sb    $t9, 10($t2)
    lui   $a0, %hi(s_file)
    addiu $a0, $a0, %lo(s_file)
    jal   b_open
    addiu $a1, $zero, F_WRITE
    bgez  $v0, 2f
    sw    $v0, 16($sp)
    lui   $a0, %hi(s_file)       /* missing: create it (FCREAT | 1 block), then reopen */
    addiu $a0, $a0, %lo(s_file)
    lui   $a1, 1
    jal   b_open
    ori   $a1, $a1, 0x0200
    bltz  $v0, 9f                /* no card or card full */
    nop
    jal   b_close
    addu  $a0, $v0, $zero
    lui   $a0, %hi(s_file)
    addiu $a0, $a0, %lo(s_file)
    jal   b_open
    addiu $a1, $zero, F_WRITE
    bltz  $v0, 9f
    sw    $v0, 16($sp)
2:  lw    $a0, 16($sp)
    lui   $a1, %hi(card_img)
    addiu $a1, $a1, %lo(card_img)
    jal   b_write
    addiu $a2, $zero, IMG_LEN
    lw    $a0, 16($sp)
    jal   b_close
    nop
9:  lw    $ra, 24($sp)
    addiu $sp, $sp, 32
    jr    $ra
    nop

/* BIOS B0 calls (the camp engine has no stubs for these) */
b_open:
    addiu $t2, $zero, 0xB0
    jr    $t2
    addiu $t1, $zero, 0x32
b_write:
    addiu $t2, $zero, 0xB0
    jr    $t2
    addiu $t1, $zero, 0x35
b_close:
    addiu $t2, $zero, 0xB0
    jr    $t2
    addiu $t1, $zero, 0x36
    .globl campcode_end
campcode_end:

/* ---------------------------------------------------------------- data */
    .globl item_row, item_zero
item_row:                        /* item 0x57 while the page is open (options.camp_item_row) */
    .word 0, CANCEL, cmp_item        /* confirm, cancel, handler */
    .short 0x8C, 0x19, 0, 0           /* up Voice Vol, down Original, left, right */
    .short 28, ROW, 80, 16            /* x, y, w, h */
    .word 6                          /* window: the rows */
item_zero:                       /* item 0x57 as on the disc */
    .space 32
cmp_orig:   .byte 0, 0, 0, 0     /* Subtitles when the page was entered */
s_subs:     .asciz "Subtitles"
s_on:       .asciz "ON"
s_off:      .asciz "OFF"
s_file:     .asciz "bu00:BASLUSP01156VPOPT"
    .balign 4
card_img:                        /* header frame + icon (options.card_image()) */
    .include "cardimg.inc"
    .globl campmenu_end
campmenu_end:
