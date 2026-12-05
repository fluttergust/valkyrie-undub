/* Battle subtitles (branch battle-subs; model and data format: bsub.py, TECHNICAL "Battle subtitles").
 *
 * Lives in code that never runs (layout.py, below). Three calls in the battle engine (slot 1490) come here:
 *   0x80052CF4, 0x800530A4  jal 0x8004C870 (start a sequence-pack voice clip)  -> play()
 *   0x8004C838              jal 0x8004C5E0 (start a standalone clip of an actor) -> play_actor()
 * and every frame flip is caught at VSync's head (vsync_hook, at the end) -> frame().
 * play() looks the clip's sample id up in the text record that the build put into the pack's (or clip slot's)
 * sector padding and copies the entry out (the pack is freed after the attack). frame() then draws the page due on the buffer
 * about to be shown: the page is rasterised row by row (ink, then the outline around it, plus one halo row above
 * and below) and copied through the GP0 port into the VRAM band y 240..251 (free in every battle; one bitmap per voice; CLUTs at
 * y 252..253), re-sent every 16 frames, and the sprites go in a short list of our own via DrawOTag, queued
 * before the game's PutDrawEnv/DrawOTag. Fades as the vision text does (overlay.c): per piece a B-F sprite
 * with the all-white CLUT, then a B+F sprite with the colour CLUT, both modulated by m (0..0x80), so
 * bg = max(bg - m/128 * 248, 0) + m/128 * colour. Every node is at most 5 words (see overlay.c on BizHawk's GPU FIFO). */

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef short s16;

struct rect { s16 x, y, w, h; };

#define VCOUNT     (*(volatile u32 *)0x8002D094)
/* in-game Subtitles option (options.py): byte 2 of the EXE's options block; 0 = OFF. An EXE without the block
   holds code there (0xBD), so the subtitles show. */
#define SUBS_ON  (*(volatile u8 *)0x800236C2)
#define DrawOTag   ((void (*)(const u32 *))0x800213A0)
#define DrawSync   ((int (*)(int))0x80020DAC)
#define VSync      ((int (*)(int))0x8001FDA0)
#define GP0        (*(volatile u32 *)0x1F801810)
#define GPUSTAT    (*(volatile u32 *)0x1F801814)
#define D2_CHCR    (*(volatile u32 *)0x1F8010A8)
#define play_clip  ((int (*)(const u8 *, int, int, int))0x8004C870)
#define play_drv   ((int (*)(const u8 *, int, int, int))0x8004C5E0)

#include "bsubdata.h"           /* NGLYPH, gwidth[], grows[][ROWS], names[], clut[], NNAMES, SCAN_BYTES, layout */

/* Layout (layout.py): every function and variable is its own section, packed into code that never runs - dead
 * functions of the battle engine (there while the engine is loaded) and of the EXE (always there; RES: must be
 * there). Nothing in the kernel area (the PSP's PS1 emulator overwrites it), no boot stub, no overlay patched. */
#define PART     __attribute__((noinline, minsize))    /* once per line or frame: small before fast */
#define COLD     __attribute__((noinline))             /* the rasteriser: fast before small */
#define WARM     PART
#define RES      __attribute__((noinline, section(".exe.text")))
#define RESDATA  __attribute__((section(".exe.rodata")))
/* frame() waits in VSync: it must not lie in the engine, which the game may replace meanwhile (results screen) */
#define FRAME    __attribute__((noinline, minsize, section(".exe.frame")))
int vsync0(int);                /* VSync without the hook */
#undef VSync
#define VSync    vsync0
#define ROW_B    (LINE_W)       /* bytes per bitmap row: both lines side by side at 4 bpp */
#define TEX_Y    240
#define CLUT_X   256
#define CLUT_Y   252
#define BROWS    (ROWS + 2)     /* bitmap rows: halo, ROWS glyph rows, halo */
#define E1_SUB(page) (0xE1000440u | (page))   /* blend 2: B-F */
#define E1_ADD(page) (0xE1000420u | (page))   /* blend 1: B+F */


/* Two voices, so that a line from another character spoken while one is still up gets its own place instead of
 * replacing it: voice 0 on screen rows 0-1, voice 1 directly below voice 0's lines (row 1, or 2 while voice 0
 * shows two lines; it moves down if voice 0 turns to a two-line page, never up during its line). A new line goes to the voice already
 * showing that speaker (sample id high byte), else to a free one, else replaces the one started first. Each voice
 * has its own bitmap in the VRAM band: voice 0 at px 0..575 (x 0..143), voice 1 at px 576..1151 (x 144..287). */
#define NV 2
struct voice {
    u8 e[ENTRY_MAX];          /* the entry */
    const u8 *cur[3];         /* page shown: name, line 0, line 1 glyphs */
    u8 ncur[3];
    u16 xcur[3];
    u32 t0;
    u16 end;
    s16 shown;
    u8 active, two, age, mod, spk, row;
    u8 done, wait;            /* bitmap rows of the new page in VRAM; frames it waited for time to rasterise */
};
/* the row being rasterised: on upload()'s stack (room in the dead code is short) */
#define ROWARG   u8 *row,
#define ROWPASS  row,
#define NQ 2
/* Everything the runtime writes, in RAM that is data: free (and zero) through every battle and results screen
 * (STATE, layout.py; TECHNICAL "High RAM through every battle"). Not in the dead-code regions: on the PSP, D10
 * kept it there, next to the code, and hung at the first battle frame. frame() clears it when it is not ours or
 * was left behind by an earlier battle (reset()). */
struct state {
    u32 magic, last;                    /* SMAGIC; VCOUNT at the last frame() */
    struct voice v[NV];                 /* (tools/lua/subshots.lua reads these: STATE + 8) */
    u32 list[2 + 4 * 14], list1[4 * 14];
    const u8 *qclip[NQ];
    const u32 *qp[NQ];
    u32 qt[NQ];
    int budget;
    u32 *link;
    u32 no28;                           /* GPUSTAT bit 28 never came up while sending (copy()): not waited for */
    u32 drawn, nbusy;                   /* list handed to DrawOTag in the last frame(); frames found busy */
};
_Static_assert(STATE + sizeof(struct state) <= STATE_END, "state: no room");
#define ST     ((struct state *)STATE)
#define SMAGIC 0x56507374u
#define STALE  300                      /* vsyncs without a frame(): another battle */
#define V      (ST->v)
#define list   (ST->list)
#define list1  (ST->list1)
#define qclip  (ST->qclip)
#define qp     (ST->qp)
#define qt     (ST->qt)
#define budget (ST->budget)
#define link   (ST->link)
#define no28   (ST->no28)
#define drawn  (ST->drawn)
#define nbusy  (ST->nbusy)

static inline u32 rd16(const u8 *p) { return p[0] | p[1] << 8; }

/* the entry for sample id sid in record p (if it is one) copied to out (left alone otherwise) */
WARM static int lookup(const u32 *p, u32 sid, u8 *out)
{
    const u8 *e = (const u8 *)p;
    u32 n;

    if (p[0] != MAGIC0 || p[1] != MAGIC1)
        return 0;
    n = rd16(e + 8);
    for (e += 12; n; n--, e += rd16(e + 4)) {
        if (rd16(e) == sid) {
            u32 len = rd16(e + 4), i;
            if (len > ENTRY_MAX)
                return 0;
            for (i = 0; i < len; i++)
                out[i] = e[i];
            return 1;
        }
    }
    return 0;
}

/* clips waiting for their entry. The entry is in the first record at or after the clip (its pack's padding),
 * every pack holds its own, the build grows a slot that has no room). The record scan reads up to SCAN_BYTES of RAM (up to about 200 hsyncs), so the
 * play hook only queues the clip and frame() scans SCAN_WORDS words per hsync of the time budget. A standalone
 * clip can start while its slot's last sectors (with the record) are still being read (slot 1630: played 14
 * frames after its load began), so a scan that finds nothing starts again, for up to RETRY vsyncs; the pages are
 * timed from the play call */
#define RETRY 60
#define SCAN_SHIFT 6            /* SCAN_WORDS = 64 per hsync (about a third of the measured rate) */

/* the voice for a line of speaker spk: the one showing spk, else a free one, else the one started first */
PART static struct voice *pick(u32 spk)
{
    u32 i;
    for (i = 0; i < NV; i++)
        if (V[i].active && V[i].spk == spk)
            return &V[i];
    for (i = 0; i < NV; i++)
        if (!V[i].active)
            return &V[i];
    return VCOUNT - V[0].t0 >= VCOUNT - V[1].t0 ? &V[0] : &V[1];
}

/* whether sample id sid has an entry anywhere (bsub.sid_map): every other clip (hit cries, untranslated lines)
 * skips the record scan, which reads up to SCAN_BYTES of RAM and would repeat for RETRY frames */
static int known(u32 sid)
{
    const u8 *m = sidbits - 4 * SID_NHI, *h = sidhead;
    u32 b = (sid >> 8) - SID_HI0, lo = sid & 255;

    if (b >= SID_NHI)
        return 0;
    h += b * 4;
    return lo >> 3 < h[2] && m[rd16(h) + (lo >> 3)] >> (lo & 7) & 1;
}


/* The game's scripted battle message window (boss talk: Loki, Surt, Lezard, the tutorial battles) runs from an
 * overlay (slot 1988 item 0) loaded at 0x80099800 when the window opens and overwritten soon after it closes,
 * and it prints the voiced lines itself. While its code is there, no subtitle is drawn, and a line that starts
 * then gets none (TECHNICAL "Game message window"). Four words of it, the same on both discs. Only with
 * BOX_FILTER (mkbsub --box-filter, off by default since 2026-11-23): without it boxed() is 0 and the code folds
 * away, as before option B. */
#define BOXOVL ((const volatile u32 *)0x80099800)
static inline int boxed(void)
{
#ifndef BOX_FILTER
    return 0;
#endif
    return BOXOVL[0] == 0x3c048008u && BOXOVL[1] == 0x8c84c40cu && BOXOVL[5] == 0x24020007u && BOXOVL[7] == 0xac22b350u;
}

/* a clip with an entry somewhere started: queued for scan() (a full queue drops its older clip) */
WARM static void start(const u8 *clip, u32 t)
{
    u32 i;

    if (!SUBS_ON || boxed() || !known(rd16(clip + 0x12)))   /* Subtitles OFF in the title menu, or a game box */
        return;
    i = !qclip[0] ? 0 : !qclip[1] ? 1 : qt[0] > qt[1];
    qclip[i] = clip;
    qp[i] = (const u32 *)((u32)clip & ~3u);
    qt[i] = t;
}

#ifdef TRACE_PLAYS
/* debug builds only (mkbsub --define TRACE_PLAYS; tools/lua/queuelog.lua reads it): every clip a play hook sees,
 * before any filter, in a ring of 8 words at STATE_END - 0x80 after a count word: clip address | path (1 play,
 * 2 play_actor; clips are word-aligned) */
#define TR ((volatile u32 *)(STATE_END - 0x80))
static void trace(const u8 *clip, u32 path)
{
    u32 n = TR[0];
    TR[1 + (n & 7)] = (u32)clip | path;
    TR[0] = n + 1;
}
#else
#define trace(clip, path)
#endif

/* a voice starts showing sample id sid's entry from record p (0: none found), spoken by spk from time t0 on;
 * 0 if there is no entry */
PART static int begin(const u32 *p, u32 sid, u32 spk, u32 t0)
{
    struct voice *v = pick(spk);
    const u8 *pg = v->e + 6;
    u32 k;
    int ok = p && lookup(p, sid, v->e);

    if (!ok)
        return 0;
    v->end = 0;
    for (k = v->e[3]; k; k--) {
        u32 e = rd16(pg + 2);
        if (e > v->end)
            v->end = e;
        pg += 6 + pg[4] + pg[5 + pg[4]];
    }
    v->t0 = t0;
    v->shown = -1;
    v->spk = spk;
    v->row = 0;
    v->active = 1;
    return 1;
}

/* queued clip i: scan on within the time budget; once its entry is found, a voice shows it */
PART static void scan(u32 i)
{
    const u8 *clip = qclip[i];
    const u32 *p = qp[i], *lim = (const u32 *)((u32)clip + SCAN_BYTES), *stop;
    u32 sid = rd16(clip + 0x12);

    if (VCOUNT - qt[i] > RETRY) {
        qclip[i] = 0;
        return;
    }
    if (budget <= 0)
        return;
    if (lim > (const u32 *)0x801FFF00)
        lim = (const u32 *)0x801FFF00;
    stop = p + ((u32)budget << SCAN_SHIFT);
    if (stop > lim)
        stop = lim;
    for (; p < stop; p++)
        if (p[0] == MAGIC0 && p[1] == MAGIC1)
            break;
    budget -= (int)((p - qp[i]) >> SCAN_SHIFT) + 1;
    qp[i] = p;
    if (p == stop && p < lim)
        return;                                           /* more next frame */
    if (!begin(p < lim ? p : 0, sid, clip[0x13], qt[i])) { /* sample id high byte: the speaker */
        qp[i] = (const u32 *)((u32)clip & ~3u);           /* not there (yet): again from the clip */
        return;
    }
    qclip[i] = 0;
}

PART int play(const u8 *clip, int vol, int pan, int mode)
{
    int r = play_clip(clip, vol, pan, mode);
    trace(clip, 1);
    if (r != -1)
        start(clip, VCOUNT);
    return r;
}

/* a standalone clip from an actor's clip table (boss lines), 0x8004C720 -> 0x8004C5E0 */
PART int play_actor(const u8 *clip, int vp, int a2, int a3)
{
    int r = play_drv(clip, vp, a2, a3);
    trace(clip, 2);
    if (r != -1)
        start(clip, VCOUNT);
    return r;
}

static u32 width(const u8 *g, u32 n)
{
    u32 w = 0;
    for (; n; n--, g++)
        w += *g == GAP ? 1 : gwidth[*g];
    return w;
}

/* glyph g's row j, column 0 in the top bits: GBITS bits per column, 2-bit coverage levels, or 1 bit (the snapped
 * fonts: every pixel set is level 3; the rows are stored as u16) */
COLD                            /* one copy: the table is in chunks there */
u32 grow(u32 g, int j) { return (u32)j < ROWS ? (u32)GROWS(g)[j] << (GBITS == 1 ? 16 : 0) : 0; }
#define GINK (GBITS == 1 ? 0xFFFFFFFFu : 0xAAAAAAAAu)   /* the bits of level 2..3 pixels */

/* glyph row j of a run into row[]: each pixel's level -> CLUT index base + level */
COLD static void put(ROWARG const u8 *g, u32 n, u32 x, u32 base, int j)
{
    for (; n; n--, g++) {
        u32 q, w, r, v;
        if (*g == GAP) {
            x++;
            continue;
        }
        w = gwidth[*g];
        r = grow(*g, j);
        for (q = 0; q < w; q++, r <<= GBITS)
            if ((v = r >> (32 - GBITS)) != 0) {
                v = (GBITS == 1 ? 3 : v) + base;
                row[(x + q) >> 1] |= (x + q) & 1 ? v << 4 : v;
            }
        x += w;
    }
}

COLD static void dot(ROWARG u32 p)
{
    u8 *b = &row[p >> 1];
    if (p >= 2 * LINE_W)                                  /* also x - 1 at 0 (wraps) */
        return;
    if (p & 1) {
        if (!(*b & 0xF0))
            *b |= OUTLINE << 4;
    } else if (!(*b & 15))
        *b |= OUTLINE;
}

/* the outline in glyph row j: clear pixels next to (left, right, above, below) a level 2..3 pixel */
__attribute__((noinline)) static void mark(ROWARG const u8 *g, u32 n, u32 x, int j)
{
    for (; n; n--, g++) {
        u32 q, w, b, v;
        if (*g == GAP) {
            x++;
            continue;
        }
        w = gwidth[*g];
        v = (grow(*g, j - 1) | grow(*g, j + 1)) & GINK;
        b = grow(*g, j) & GINK;
        for (q = 0; q < w; q++, v <<= GBITS, b <<= GBITS) {
            if (v & 0x80000000u)
                dot(ROWPASS x + q);
            if (b & 0x80000000u) {
                dot(ROWPASS x + q - 1);
                dot(ROWPASS x + q + 1);
            }
        }
        x += w;
    }
}

/* the page's layout: name and line 0 centred together in the left LINE_W px, line 1 in the right ones */
PART static void place(struct voice *v, const u8 *l0, u32 n0, const u8 *l1, u32 n1)
{
    const u8 *nm = names;
    u32 i, spk = v->e[2], nn = 0;

    if (spk < NNAMES) {
        for (i = 0; i < spk; i++)
            nm += 1 + nm[0];
        nn = *nm++;
    }
    v->cur[0] = nm, v->ncur[0] = nn, v->cur[1] = l0, v->ncur[1] = n0, v->cur[2] = l1, v->ncur[2] = n1;
    v->xcur[0] = (LINE_W - width(nm, nn) - width(l0, n0)) / 2;
    v->xcur[1] = v->xcur[0] + width(nm, nn);
    v->xcur[2] = LINE_W + (LINE_W - width(l1, n1)) / 2;
}

/* CPU -> VRAM copy through the GP0 port (no libgpu queue use besides DrawOTag): the caller
 * has interrupts off and the GPU idle; the GPU takes image data as fast as the CPU writes it. Each word waits
 * for "ready to receive" (GPUSTAT bit 28) where the GPU reports it; no wait is endless: the PSP's emulator hung
 * here at the first line (D13-D15, 2026-11-24: frame() and start() alone run, the first upload does not), and
 * libgpu itself bounds its "ready for a command" wait and writes such words without asking. */
#define WAIT_CMD 0x20000        /* tries for "ready for a command" / "DMA done" (about 30 ms on the console) */
#define WAIT_MASKED 256         /* tries with interrupts off (send() has waited with them on) */
#define WAIT_DATA 64            /* tries for bit 28 on a word; if it never comes, it is not asked for again */
__attribute__((unused)) static void copy(u32 x, u32 y, u32 w, u32 h, const u32 *src)
{
    u32 n = w * h / 2, t;

    for (t = WAIT_MASKED; t && !(GPUSTAT & 0x04000000); t--)
        ;
    GP0 = 0xA0000000u;
    GP0 = y << 16 | x;
    GP0 = h << 16 | w;
    for (; n; n--) {
        if (!no28) {
            for (t = WAIT_DATA; t && !(GPUSTAT & 0x10000000); t--)
                ;
            if (!t)
                no28 = 1;
        }
        GP0 = *src++;
    }
}

/* copy() with interrupts masked only for the transfer itself (no libgpu transfer can start in between; a long
 * masked stretch made the Great Magic's CD stream lose sectors and re-seek), after any GPU DMA has finished.
 * The wait for that is done with interrupts on (D16 waited masked, up to WAIT_CMD tries a row: the PSP sometimes
 * hung in a Great Magic); masked, it is only checked again, a few times over. */
static void send(u32 x, u32 y, u32 w, u32 h, const u32 *src)
{
    u32 sr, t;

    u32 k;

    __asm__ volatile("mfc0 %0, $12\n\tnop" : "=r"(sr));      /* load delay */
    for (k = 4; k; k--) {
        for (t = WAIT_CMD; t && ((D2_CHCR & 0x01000000) || !(GPUSTAT & 0x04000000)); t--)
            ;
        __asm__ volatile("mtc0 %0, $12\n\tnop\n\tnop" : : "r"(sr & ~1u));
        if (!(D2_CHCR & 0x01000000) || k == 1)
            break;
        __asm__ volatile("mtc0 %0, $12\n\tnop\n\tnop" : : "r"(sr));
    }
    copy(x, y, w, h, src);
    __asm__ volatile("mtc0 %0, $12" : : "r"(sr));
}

/* rasterise bitmap rows j0..j1-1 of voice k's page into VRAM (each row sent on its own; about ROW_COST hsyncs a
 * row, so voice() spreads them over frames by the time budget) */
COLD static void upload(u32 k, u32 j0, u32 j1)
{
    const struct voice *v = &V[k];
    u32 j, i;
    u32 rowbuf[ROW_B / 4];
    u8 *row = (u8 *)rowbuf;

    send(CLUT_X, CLUT_Y, 16, 2, (const u32 *)clut);
    for (j = j0; j < j1; j++) {
        for (i = 0; i < ROW_B / 4; i++)
            ((u32 *)row)[i] = 0;
        for (i = 0; i < 3; i++)                                   /* name: 4..6, text: 1..3 */
            put(ROWPASS v->cur[i], v->ncur[i], v->xcur[i], i ? 0 : 3, (int)j - 1);
        for (i = 0; i < 3; i++)
            mark(ROWPASS v->cur[i], v->ncur[i], v->xcur[i], (int)j - 1);
        send(k * LINE_W / 2, TEX_Y + j, LINE_W / 2, 1, (const u32 *)row);
    }
}


static u32 *node(u32 *p, u32 n)
{
    *p = n << 24 | 0xFFFFFFu;
    if (link)
        *link = (*link & 0xFF000000u) | ((u32)p & 0xFFFFFFu);
    link = p;
    return p + 1;
}

/* pieces of each voice's two lines: (band px start, width, texture page); each stays inside one 256 px page */
static const u16 piece[NV][4][3] = {
    { { 0, 256, 0 }, { 256, 32, 1 }, { 288, 224, 1 }, { 512, 64, 2 } },
    { { 576, 192, 2 }, { 768, 96, 3 }, { 864, 160, 3 }, { 1024, 128, 4 } },
};

PART static u32 *sprite(u32 *p, u32 vk, u32 k, u32 c)
{
    u32 px = piece[vk][k][0], q = px - vk * 2 * LINE_W, line = q >= LINE_W;
    u32 x = X0 + q - line * LINE_W, y = TOP - 1 + (line + V[vk].row) * PITCH;
    p = node(p, 4);
    *p++ = 0x66000000u | V[vk].mod * 0x010101u;           /* textured sprite, semi-transparent, modulated */
    *p++ = (y & 0xFFFF) << 16 | (x & 0xFFFF);
    *p++ = ((CLUT_Y + c) << 6 | CLUT_X >> 4) << 16 | TEX_Y << 8 | (px & 255);
    *p++ = BROWS << 16 | piece[vk][k][1];
    return p;
}

/* the sprites of voice vk appended at p */
PART static u32 *build(u32 *p, u32 vk)
{
    u32 k, n = V[vk].two ? 4 : 2;

    for (k = 0; k < n; k++) {
        p = node(p, 1);
        *p++ = E1_SUB(piece[vk][k][2]);
        p = sprite(p, vk, k, 0);                          /* mask: subtract m * white */
        p = node(p, 1);
        *p++ = E1_ADD(piece[vk][k][2]);
        p = sprite(p, vk, k, 1);                          /* colours: add m * colour */
    }
    return p;
}

/* the time budget: rasterising a row costs about ROW_COST hsyncs (one 263-line field per vblank). frame() sets
 * budget to the hsyncs left before the vblank that the game's VSync waits for, less MARGIN; a row is only
 * rasterised if it fits, so the runtime never makes the game miss that vblank (a lost frame). A page that waited
 * WAIT_MAX frames for time gets one row anyway */
#ifndef ROW_COST
#define ROW_COST 22
#endif
#define FIELD 263
#define MARGIN 24
#define WAIT_MAX 30
static int rows_fit(void)
{
    return budget > 0 ? budget / ROW_COST : 0;
}

/* voice vk's page bitmap: a new page rasterised as far as time allows, a complete one refreshed (one row every
 * REFRESH frames, when it fits); whether the page is complete */
PART static int raster(struct voice *v, u32 vk)
{
    u32 k;

    if (v->done < BROWS) {
        k = rows_fit();
        if (!k && ++v->wait > WAIT_MAX)
            k = 1;
        if (k) {
            k = v->done + k < BROWS ? v->done + k : BROWS;
            upload(vk, v->done, k);
            budget -= (int)(k - v->done) * ROW_COST;
            v->done = k;
        }
        return v->done >= BROWS;
    }
#if REFRESH
    if (!(v->age % REFRESH) && rows_fit()) {
        upload(vk, v->age / REFRESH % BROWS, v->age / REFRESH % BROWS + 1);
        budget -= ROW_COST;
    }
#endif
    return 1;
}

/* voice k at time VCOUNT: its page's sprites appended at p (a new page rasterised as time allows and shown once
 * complete, then one row every REFRESH frames, when it fits, in case the band was drawn over; 0: never) */
PART static u32 *voice(u32 *p, u32 vk)
{
    struct voice *v = &V[vk];
    u32 t = VCOUNT - v->t0, k, s, e, n0, n1;
    const u8 *pg = v->e + 6, *hit = 0;
    s16 idx = -1;

    for (k = 0; k < v->e[3]; k++) {
        s = rd16(pg);
        e = rd16(pg + 2);
        if (s <= t && t < e) {
            hit = pg;
            idx = k;
            break;
        }
        pg += 6 + pg[4] + pg[5 + pg[4]];
    }
    if (!hit) {
        if (t >= v->end)
            v->active = 0;
        return p;
    }
    if (idx != v->shown) {
        n0 = hit[4];
        n1 = hit[5 + n0];
        place(v, hit + 5, n0, hit + 6 + n0, n1);
        v->two = n1 != 0;
        v->shown = idx;
        v->age = 0;
        v->done = 0;
        v->wait = 0;
    }
    s = rd16(hit);
    e = rd16(hit + 2);
    n0 = (t - s) * FADE_IN;
    n1 = (e - t) * (idx + 1 < v->e[3] ? FADE_SWAP : FADE_OUT);
    v->mod = n0 < n1 ? (n0 < 0x80 ? n0 : 0x80) : (n1 < 0x80 ? n1 : 0x80);
    if (!raster(v, vk))
        return p;
    v->age = v->age == 255 ? 1 : v->age + 1;              /* 0 only for a new page */
    return build(p, vk);
}


/* the state is not ours (other data, or never set up), or an earlier battle's: all zero */
COLD static void reset(void)
{
    u32 *p = (u32 *)ST, n = sizeof(struct state) / 4;

    if (ST->magic == SMAGIC && VCOUNT - ST->last <= STALE)
        return;
    for (; n; n--)
        *p++ = 0;
    ST->magic = SMAGIC;
}

FRAME int frame(int a)
{
    u32 *p, k, h = VSync(1);                             /* hsyncs since the game's last VSync */

    reset();
    ST->last = VCOUNT;
    /* libgpu still has drawing queued or running: a list of ours from an earlier frame may be part of it, and
     * the GPU's DMA walks it while it runs. Rewriting it now can leave that walk on a broken link, which never
     * ends (PSP: 1 in 5 Fire Storm finishers hung at the white flash with D16/D17/D19, none without DrawOTag,
     * D18). So in such a frame nothing of ours is written: the list is handed over again as it is. */
    if (DrawSync(1)) {
        nbusy++;
        if (drawn)
            DrawOTag(list);
        return VSync(a);
    }
    p = list;

    budget = FIELD - MARGIN - (int)(h % FIELD);

    for (k = 0; k < NQ; k++)
        if (qclip[k])
            scan(k);
    link = 0;
    p = node(p, 1);
    *p++ = 0x01000000u;                                   /* flush the texture cache */
    k = V[0].active && V[0].two ? 2 : 1;                 /* voice 1 goes right below voice 0's lines */
    if (V[1].row < k)
        V[1].row = k;
    if (!boxed())                                         /* the game's message window is up: draw nothing */
        for (k = 0; k < NV; k++)
            if (V[k].active) {
                u32 *q = k ? list1 : p;                   /* voice 1's nodes: in the second part */
                u32 *e = voice(q, k);
                if (!k || e != q)
                    p = e;
            }
    drawn = link != list;
    if (drawn)
        DrawOTag(list);
    return VSync(a);
}

/* VSync's first two instructions (replaced by `j vsync_hook; nop`), then on into VSync */
__asm__(".section .exe.stub,\"ax\",@progbits\n\t.globl vsync0\n\t.set push\n\t.set noreorder\n\t.set noat\n"
        "vsync0:\n\tlui $2, 0x8003\n\tlw $2, -0x40A4($2)\n\tj vsync_body\n\tnop\n\t.set pop\n\t.text\n");

static const u32 *const sent[] RESDATA = { SENTS };

/* every VSync call lands here (ra: the caller's). A frame flip of the battle (FLIP: the engine's, a Great
 * Magic's, slot 1491's, a results screen's) with the engine's part of the runtime in place (its sentinels; a
 * module loaded over the engine, or an engine still being read, fails that) gets frame(); anything else VSync. */
RES int vsync_hook(int a)
{
    u32 ra = (u32)__builtin_return_address(0), i;

    if (!FLIP(ra))
        return vsync0(a);
    for (i = 0; i < sizeof sent / sizeof *sent; i++)
        if (*sent[i] != SENT_MAGIC + i)
            return vsync0(a);
    return frame(a);
}
