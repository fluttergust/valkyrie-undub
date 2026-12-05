/* Title Configuration screen: a "Subtitles" row (ON/OFF) and its memory card file.
 *
 * Ported from ../vpdecomp (src/options/menu_title.s + card.s, commits 554a9a0, 3a03aa1, 0079cae, 44fd020,
 * bd564f2), with the Voice row left out (these discs carry one voice) and Subtitles ON by default.
 * src/vpsub/options.py links it at the end of the title overlay (archive slot 1, which vptrans's undub already
 * extends by 0xC0 bytes), appends it to the module and patches the overlay to use it:
 *   - menu item 0x0C becomes the row while the screen is open, below Window bright, in the view the screen
 *     scrolls to for Window bright. Window bright links down to it, Original (0x23) and Default (0x1F) up to it;
 *     Down from it scrolls back to the top bar, as Window bright's Down did. The table has no free item: 0x0C is
 *     the hidden cursor of the Continue screen's load prompt (window 8; the cursor task at 0x80039404/0x80039988
 *     moves to it), so opt_cfg_enter writes the row into it and opt_leave puts the game's item back. (vpdecomp
 *     patches the item for good, which leaves the load prompt without a cursor.)
 *   - opt_item (the item's per-frame handler): Left/Right toggles, with the menu sound.
 *   - opt_draw wraps the screen's value draw (func_80034DC0) and adds the label, the value and the
 *     "< or > to pick" hint.
 *   - opt_default: Default also sets Subtitles ON; opt_cfg_enter / opt_original: Original restores the value
 *     the screen was entered with.
 *   - opt_leave (the screen's leave function) writes the card file when the value changed.
 *   - opt_boot (the overlay entry) reads the card file.
 * The flag is the third byte of the 4-byte options block at 0x800236C0 in the EXE's dead libgpu code (magic 'O',
 * voice, subtitles, widescreen; vpdecomp TECHNICAL 4c), baked to 'O' 0 1 0 by options.py. The subtitle code
 * (overlay.c, fmvsub.S, bsub.c) draws nothing while it is 0.
 * Card file bu00:BASLUSP01156VPOPT, 384 bytes, 1 block, the same name and layout as vpdecomp's (the voice byte
 * read from the card is written back unchanged). With no card, no file or a bad file the value stays as it is.
 * R3000: no loaded register is used by the next instruction (load delay; mkpatch checks). */
    .set noreorder
    .set noat
    .section .text.optmenu,"ax",@progbits

    .set ROW, 0x10C              /* item y (Window bright is at 0xF4) */
    .set LBL_X, 0x20             /* label x (the cursor sits at the item's x, 28) */
    .set VAL_X, 0x90             /* value x, as the screen's own values */
    .set LBL_PAL, 3              /* label palette (CLUT 0x7F00 | n): the screen's teal labels */
    .set OPT_VOICE, 0x800236C1   /* options block: voice, then subtitles */
    .set OPT_SUBS, 0x800236C2

    /* game addresses (EXE, and ovl0001 while the title overlay is loaded) */
    .set func_8004D524, 0x8004D524   /* title overlay entry: first call */
    .set func_800326C0, 0x800326C0   /* allocate a task */
    .set func_80034DC0, 0x80034DC0   /* title Config: draw the values */
    .set func_800356CC, 0x800356CC   /* title Config: scroll task */
    .set func_80035CF8, 0x80035CF8   /* play a menu sound */
    .set func_8003E764, 0x8003E764   /* draw an ASCII string */
    .set func_800352B0, 0x800352B0   /* title Config: Default item, confirm */
    .set func_80035A60, 0x80035A60   /* title Config: entry (snapshot for Original) */
    .set func_8003515C, 0x8003515C   /* title Config: Original item, confirm */
    .set func_80047070, 0x80047070   /* draw a text object (a0 = object, a1 = 0, a2 = 2) */
    .set D_8005460A, 0x8005460A      /* pad: pressed this frame */
    .set D_8005460C, 0x8005460C      /* pad: pressed or auto-repeat */
    .set D_8005E420, 0x8005E420      /* menu busy flags (2 = cursor moving, 0x40000 = scrolling) */
    .set D_8005E3E8, 0x8005E3E8      /* draw context pointer; +0x31A decide button */
    .set D_8005D6DC, 0x8005D6DC      /* current item index */
    .set D_8005E6C0, 0x8005E6C0      /* Config hint text object: "< or > to pick" */
    .set ITEM_0C, 0x8005FA08         /* menu item 0x0C (32 bytes at 0x8005F888 + 0x20 i) */
    .set B_OPEN, 0x80050BE4          /* BIOS B0:32 open(name, mode) (ovl0001 stub) */
    .set B_LSEEK, 0x80050BF4         /* BIOS B0:33 lseek(fd, off, whence) */
    .set B_READ, 0x80050C04          /* BIOS B0:34 read(fd, buf, n) */
    .set B_CLOSE, 0x80050C14         /* BIOS B0:36 close(fd) */
    .set B_WRITE, 0x80024BD0         /* BIOS B0:35 write(fd, buf, n) (EXE, libapi) */
    .set F_READ, 1
    .set F_WRITE, 2
    .set DATA, 0x100                 /* data frame offset in the file */
    .set IMG_LEN, 0x180
    .set VERSION, 1
    .set VALID, 0x8000               /* card_state: known */

/* ---------------------------------------------------------------- input */
    .globl opt_item
opt_item:
    addiu $sp, $sp, -24
    sw    $ra, 16($sp)
    lui   $t0, %hi(D_8005E420)
    lw    $t0, %lo(D_8005E420)($t0)
    lui   $t1, 4
    ori   $t1, $t1, 2
    and   $t0, $t0, $t1
    bnez  $t0, 9f                /* cursor moving or screen scrolling */
    lui   $t4, %hi(D_8005460A)
    lhu   $t4, %lo(D_8005460A)($t4)
    lui   $t6, %hi(OPT_SUBS)
    andi  $t5, $t4, 0xA000       /* Left or Right pressed: toggle */
    beqz  $t5, 2f
    nop
    lbu   $t7, %lo(OPT_SUBS)($t6)
    addiu $a0, $zero, 1
    xori  $t7, $t7, 1
    sb    $t7, %lo(OPT_SUBS)($t6)
    addu  $a1, $zero, $zero
    jal   func_80035CF8
    addiu $a2, $zero, 0x7F40
    b     9f
    nop
2:  lui   $t4, %hi(D_8005460C)
    lhu   $t4, %lo(D_8005460C)($t4)
    nop
    andi  $t6, $t4, 0x4000
    beqz  $t6, 9f
    nop
    /* Down to the top bar (Original): scroll back up, as Window bright's handler did */
    jal   func_800326C0
    nop
    lui   $v1, %hi(func_800356CC)
    addiu $v1, $v1, %lo(func_800356CC)
    sw    $v1, 0($v0)
    addiu $a0, $zero, -0xB8
    sh    $a0, 0x10($v0)
    lui   $a1, 4
    ori   $a1, $a1, 0x2040
    lui   $v1, %hi(D_8005E420)
    lw    $v1, %lo(D_8005E420)($v1)
    nop
    or    $v1, $v1, $a1
    lui   $at, %hi(D_8005E420)
    sw    $v1, %lo(D_8005E420)($at)
9:  lw    $ra, 16($sp)
    addiu $sp, $sp, 24
    jr    $ra
    nop

/* ---------------------------------------------------------------- draw */
    .globl opt_draw
opt_draw:
    addiu $sp, $sp, -32
    sw    $ra, 24($sp)
    jal   func_80034DC0
    sw    $s0, 20($sp)
    addiu $a0, $zero, LBL_X
    addiu $a1, $zero, ROW + 1
    lui   $a2, %hi(s_subs)
    addiu $a2, $a2, %lo(s_subs)
    jal   opt_text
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
    jal   opt_text
    addu  $a3, $zero, $zero
    /* hint box (top right): "< or > to pick", as the game's draw (func_80035954) does for Text speed; its
       own table only covers items 0x18..0x28 */
    lui   $v0, %hi(D_8005D6DC)
    lw    $v0, %lo(D_8005D6DC)($v0)
    addiu $t0, $zero, 0x0C
    bne   $v0, $t0, 1f
    lui   $a0, %hi(D_8005E6C0)
    addiu $a0, $a0, %lo(D_8005E6C0)
    addu  $a1, $zero, $zero
    jal   func_80047070
    addiu $a2, $zero, 2
1:  lw    $ra, 24($sp)
    lw    $s0, 20($sp)
    jr    $ra
    addiu $sp, $sp, 32

/* opt_text(a0 = x, a1 = y, a2 = string, a3 = palette): one left-aligned string in the Configuration window
   (text object window 6, so it scrolls with the screen). */
opt_text:
    addiu $sp, $sp, -48
    sw    $ra, 40($sp)
    addiu $v0, $zero, 6
    sw    $zero, 0x10($sp)
    sb    $v0, 0x11($sp)         /* window 6 */
    sw    $zero, 0x14($sp)       /* text id (unused) */
    sw    $zero, 0x18($sp)       /* colour 0, as the screen's values */
    sh    $a0, 0x1C($sp)
    sh    $a1, 0x1E($sp)
    sw    $zero, 0x20($sp)       /* w, h */
    addiu $a0, $sp, 0x10
    addu  $a1, $a2, $zero
    addu  $a2, $a3, $zero
    jal   func_8003E764
    addu  $a3, $zero, $zero      /* left aligned */
    lw    $ra, 40($sp)
    addiu $sp, $sp, 48
    jr    $ra
    nop

/* ---------------------------------------------------------------- Default / Original */
/* Default (item 0x1F) confirm: Subtitles ON, then the game's own reset. */
    .globl opt_default
opt_default:
    lui   $t0, %hi(OPT_SUBS)
    addiu $t1, $zero, 1
    j     func_800352B0
    sb    $t1, %lo(OPT_SUBS)($t0)

/* The screen's entry (func_80035A60) snapshots the settings for Original; opt_cfg_enter also keeps Subtitles,
   and opt_original (the Original item's confirm) puts it back under func_8003515C's own condition (the decide
   button gs+0x31A in the new presses), tested first because func_8003515C restores gs+0x31A itself. */
    .globl opt_cfg_enter
opt_cfg_enter:
    lui   $t8, %hi(item_row)     /* item 0x0C = the Subtitles row (a0..a3 kept for func_80035A60) */
    addiu $t8, $t8, %lo(item_row)
    move  $t9, $ra
    jal   opt_swap
    nop
    move  $ra, $t9
    lui   $t0, %hi(OPT_SUBS)
    lbu   $t1, %lo(OPT_SUBS)($t0)
    lui   $t2, %hi(opt_orig)
    j     func_80035A60
    sb    $t1, %lo(opt_orig)($t2)

    .globl opt_original
opt_original:
    lui   $t2, %hi(D_8005E3E8)
    lw    $t2, %lo(D_8005E3E8)($t2)
    lui   $v1, %hi(D_8005460A)
    lhu   $v1, %lo(D_8005460A)($v1)
    lhu   $v0, 0x31A($t2)
    nop
    and   $v0, $v0, $v1
    beqz  $v0, 1f
    lui   $t0, %hi(opt_orig)
    lbu   $t1, %lo(opt_orig)($t0)
    lui   $t3, %hi(OPT_SUBS)
    sb    $t1, %lo(OPT_SUBS)($t3)
1:  j     func_8003515C
    nop

/* ---------------------------------------------------------------- leave */
/* Replaces the first call (jal func_800326C0, no arguments) of the leave function func_80035A0C. */
    .globl opt_leave
opt_leave:
    addiu $sp, $sp, -24
    sw    $ra, 16($sp)
    jal   opt_card_save
    nop
    lui   $t8, %hi(item_game)    /* item 0x0C = the game's again (the load prompt's cursor) */
    jal   opt_swap
    addiu $t8, $t8, %lo(item_game)
    lw    $ra, 16($sp)
    addiu $sp, $sp, 24
    j     func_800326C0
    nop

/* opt_swap(t8 = 32-byte item): copies it to item 0x0C. Uses t0..t3, t8 only. */
opt_swap:
    lui   $t0, %hi(ITEM_0C)
    addiu $t0, $t0, %lo(ITEM_0C)
    addiu $t1, $t0, 0x20
1:  lw    $t2, 0($t8)
    addiu $t8, $t8, 4
    addiu $t0, $t0, 4
    bne   $t0, $t1, 1b
    sw    $t2, -4($t0)
    jr    $ra
    nop

/* ---------------------------------------------------------------- card: boot read */
/* Wraps the overlay entry's first call: reads the file once per title visit. Without a valid file, card_state
   takes the current value, so leaving the screen unchanged writes nothing. */
    .globl opt_boot
opt_boot:
    addiu $sp, $sp, -168         /* 0x10..0x8F: 128-byte read buffer */
    sw    $ra, 160($sp)
    jal   func_8004D524          /* the call this replaces (a0 = the entry's argument) */
    sw    $s0, 156($sp)
    lui   $a0, %hi(s_file)
    addiu $a0, $a0, %lo(s_file)
    jal   B_OPEN
    addiu $a1, $zero, F_READ
    bltz  $v0, 8f
    addu  $s0, $v0, $zero        /* fd */
    addu  $a0, $s0, $zero
    addiu $a1, $zero, DATA
    jal   B_LSEEK
    addu  $a2, $zero, $zero
    addu  $a0, $s0, $zero
    addiu $a1, $sp, 0x10
    jal   B_READ
    addiu $a2, $zero, 128
    addu  $a0, $s0, $zero
    jal   B_CLOSE
    sw    $v0, 152($sp)          /* bytes read */
    lw    $t0, 152($sp)
    addiu $t1, $zero, 128
    bne   $t0, $t1, 8f
    /* check "VPOPTION", version and 0/1 values */
    lui   $t2, %hi(img_data)
    addiu $t2, $t2, %lo(img_data)
    lw    $t3, 0x10($sp)
    lw    $t4, 0($t2)
    lw    $t5, 0x14($sp)
    lw    $t6, 4($t2)
    bne   $t3, $t4, 8f
    nop
    bne   $t5, $t6, 8f
    lbu   $t7, 0x18($sp)         /* version */
    addiu $t1, $zero, VERSION
    bne   $t7, $t1, 8f
    lbu   $t8, 0x19($sp)         /* voice (kept for the file) */
    lbu   $t9, 0x1A($sp)         /* subtitles */
    nop
    or    $t1, $t8, $t9
    sltiu $t1, $t1, 2
    beqz  $t1, 8f
    lui   $t0, %hi(OPT_VOICE)
    sb    $t8, %lo(OPT_VOICE)($t0)
    b     7f
    sb    $t9, %lo(OPT_SUBS)($t0)
8:  lui   $t0, %hi(OPT_VOICE)    /* no valid file: the current values */
    lbu   $t8, %lo(OPT_VOICE)($t0)
    lbu   $t9, %lo(OPT_SUBS)($t0)
7:  lui   $t1, %hi(card_state)   /* voice | subs << 8 | VALID */
    sll   $t2, $t9, 8
    or    $t2, $t2, $t8
    ori   $t2, $t2, VALID
    sw    $t2, %lo(card_state)($t1)
    lw    $ra, 160($sp)
    lw    $s0, 156($sp)
    jr    $ra
    addiu $sp, $sp, 168

/* ---------------------------------------------------------------- card: save */
/* Called by opt_leave: writes the file when the values differ from card_state (creating it, 1 block, if
   missing). card_state changes only after a full write; errors (no card, unformatted, full) are silent. */
    .globl opt_card_save
opt_card_save:
    addiu $sp, $sp, -32
    sw    $ra, 24($sp)
    sw    $s0, 20($sp)
    lui   $t0, %hi(OPT_VOICE)
    lbu   $t8, %lo(OPT_VOICE)($t0)
    lbu   $t9, %lo(OPT_SUBS)($t0)
    lui   $t1, %hi(card_state)
    lw    $t1, %lo(card_state)($t1)
    sll   $s0, $t9, 8
    or    $s0, $s0, $t8
    ori   $s0, $s0, VALID        /* wanted state */
    beq   $s0, $t1, 9f           /* the card already holds it */
    lui   $t2, %hi(img_data)
    addiu $t2, $t2, %lo(img_data)
    sb    $t8, 9($t2)
    sb    $t9, 10($t2)
    lui   $a0, %hi(s_file)
    addiu $a0, $a0, %lo(s_file)
    jal   B_OPEN
    addiu $a1, $zero, F_WRITE
    bgez  $v0, 2f
    sw    $v0, 16($sp)
    lui   $a0, %hi(s_file)       /* missing: create it (FCREAT | 1 block), then reopen */
    addiu $a0, $a0, %lo(s_file)
    lui   $a1, 1
    jal   B_OPEN
    ori   $a1, $a1, 0x0200
    bltz  $v0, 9f                /* no card or card full */
    nop
    jal   B_CLOSE
    addu  $a0, $v0, $zero
    lui   $a0, %hi(s_file)
    addiu $a0, $a0, %lo(s_file)
    jal   B_OPEN
    addiu $a1, $zero, F_WRITE
    bltz  $v0, 9f
    sw    $v0, 16($sp)
2:  lw    $a0, 16($sp)
    lui   $a1, %hi(card_img)
    addiu $a1, $a1, %lo(card_img)
    jal   B_WRITE
    addiu $a2, $zero, IMG_LEN
    lw    $a0, 16($sp)
    jal   B_CLOSE
    sw    $v0, 16($sp)           /* bytes written */
    lw    $t0, 16($sp)
    addiu $t1, $zero, IMG_LEN
    bne   $t0, $t1, 9f
    lui   $t2, %hi(card_state)
    sw    $s0, %lo(card_state)($t2)
9:  lw    $ra, 24($sp)
    lw    $s0, 20($sp)
    jr    $ra
    addiu $sp, $sp, 32
    .globl optcode_end
optcode_end:

/* ---------------------------------------------------------------- data */
    .globl item_row, item_game
item_row:                        /* item 0x0C in the screen: as Window bright (options.item_row) */
    .word 0, 0x80035A0C, opt_item    /* confirm, cancel (the screen's leave), handler */
    .short 0x20, 0x23, 0, 0           /* up Window bright, down Original, left, right */
    .short 28, ROW, 104, 16           /* x, y, w, h */
    .word 6                          /* window: Configuration rows */
item_game:                       /* item 0x0C as on the disc (options.ITEM_0C_GAME) */
    .word 0, 0, 0
    .short 0, 0, 0, 0
    .short 0xFFFF, 0, 0, 0            /* x -1: hidden */
    .word 8                          /* window 8: the load prompt */
opt_orig:   .byte 0, 0, 0, 0     /* Subtitles when the screen was entered */
    .globl card_state
card_state: .word 0              /* voice | subs << 8 | VALID when known */
s_subs:     .asciz "Subtitles"
s_on:       .asciz "ON"
s_off:      .asciz "OFF"
s_file:     .asciz "bu00:BASLUSP01156VPOPT"
    .balign 4
card_img:                        /* header frame + icon (options.card_image()) */
    .include "cardimg.inc"
    .globl optmenu_end
optmenu_end:
