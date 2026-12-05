/* Voice Collection subtitles (model, data format and patches: vcsub.py; TECHNICAL "Voice Collection subtitles").
 *
 * Linked right after the title overlay (slot 1). The overlay's clip player func_80045DCC, a task that runs every
 * frame while the Preview Sound Menu is up, comes here at three places:
 *   its entry                      -> vc_entry -> vc_frame(): draw the page due
 *   jal func_80035D5C (play)       -> vc_play(): look the clip's sample id up in vc_sids[]
 *   jal func_8001A174 (stop)       -> vc_stop(): the line goes with the voice
 * The page's lines (battle font by default: ROWS rows plus outline, one VRAM byte = two screen px per font px, as the screen
 * is 512 wide here) are rasterised into lines[] and written through the GP0 port to the VRAM band TEX_X, TEX_Y
 * (free in the Voice Collection); the sprites go into the title's own ordering table of this frame (entry 75,
 * drawn after everything else), in one of two node lists (one per frame buffer, as the game's packets). The
 * text lies over the portrait grid: a darkening box (subtractive) goes behind it; each line is drawn twice,
 * its shape subtracted to black and then its colour added, so text, outline and box fade together.
 * Everything written lies in .data / .bss, a page apart from the code (PSP: see bsub.c on state next to code). */

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef short s16;

#define VCOUNT     (*(volatile u32 *)0x8002D094)
#define SUBS_ON    (*(volatile u8 *)0x800236C2)          /* the Subtitles option (options.py); 0 = OFF */
#define GP0        (*(volatile u32 *)0x1F801810)
#define GPUSTAT    (*(volatile u32 *)0x1F801814)
#define D2_CHCR    (*(volatile u32 *)0x1F8010A8)
#define se_play    ((int (*)(const u8 *, int, int, int))0x80035D5C)
#define snd_stop   ((int (*)(void *, int))0x8001A174)
#define FB         (*(volatile u32 *)0x8005E3D0)         /* frame buffer being built: 0 / 1 */
#define OT_ENTRY   ((u32 *)(0x8005E168 + FB * 0x134 + 75 * 4))

#include "vcdata.h"

#define BROWS   (ROWS + 2)
#define ROW_B   LINE_PX                                  /* bytes per bitmap row */
#define REFRESH 32                                       /* frames between re-sends of the bitmaps */
#define NODES   (5 + MAX_LINES * 2 * 2 * 7)

struct state {
    const u8 *e;                /* the entry shown (vc_data) */
    u32 t0;                     /* VCOUNT at the play call */
    u16 end;
    s16 shown;                  /* page in the bitmaps */
    u8 active, nl, age, no28;   /* no28: GPUSTAT bit 28 never came up while sending: not waited for */
    u16 x0[MAX_LINES], x1[MAX_LINES];   /* each line's extent in screen px */
};
static struct state st __attribute__((section(".data"))) = { 0 };
static u32 lines[MAX_LINES][BROWS * ROW_B / 4];
static u32 list[2][NODES];

static inline u32 rd16(const u8 *p) { return p[0] | p[1] << 8; }

static void ink(u8 *b, u32 v)
{
    *b = v;
    if (!b[-1]) b[-1] = 0x11;
    if (!b[1]) b[1] = 0x11;
    if (!b[-ROW_B]) b[-ROW_B] = 0x11;
    if (!b[ROW_B]) b[ROW_B] = 0x11;
}

/* line k of the page: n bytes at g (the first pre in the name's colour) centred into lines[k] */
static void raster(u32 k, const u8 *g, u32 n, u32 pre)
{
    u32 *w = lines[k];
    u8 *b = (u8 *)w;
    u32 i, j, x, wd = 0;

    for (i = 0; i < BROWS * ROW_B / 4; i++)
        w[i] = 0;
    for (i = 0; i < n; i++)
        wd += g[i] == GAP ? 1 : gwidth[g[i]];
    x = (LINE_PX - wd) / 2;
    st.x0[k] = 2 * x;
    st.x1[k] = 2 * (x + wd + 2);
    for (i = 0; i < n; i++) {
        if (g[i] == GAP) {
            x++;
            continue;
        }
        for (j = 0; j < ROWS; j++) {
            u32 r = grows[g[i] * ROWS + j];
            u8 *p = b + (1 + j) * ROW_B + 1 + x;
            for (; r; r = (r << 1) & 0xFFFF, p++)
                if (r & 0x8000)
                    ink(p, i < pre ? 0x33 : 0x22);
        }
        x += gwidth[g[i]];
    }
}

/* CPU -> VRAM through the GP0 port, as bsub.c's copy()/send() (the way proven on the PSP): after any GPU DMA has
 * ended, interrupts masked for the one transfer; no wait is endless. src is word-aligned. */
#define WAIT_CMD  0x20000
#define WAIT_DATA 64
static void put(u32 x, u32 y, u32 w, u32 h, const u32 *src)
{
    u32 sr, t, k, n = w * h / 2;

    __asm__ volatile("mfc0 %0, $12\n\tnop" : "=r"(sr));
    for (k = 4; k; k--) {
        for (t = WAIT_CMD; t && ((D2_CHCR & 0x01000000) || !(GPUSTAT & 0x04000000)); t--)
            ;
        __asm__ volatile("mtc0 %0, $12\n\tnop\n\tnop" : : "r"(sr & ~1u));
        if (!(D2_CHCR & 0x01000000) || k == 1)
            break;
        __asm__ volatile("mtc0 %0, $12\n\tnop\n\tnop" : : "r"(sr));
    }
    GP0 = 0xA0000000u;
    GP0 = y << 16 | x;
    GP0 = h << 16 | w;
    for (; n; n--) {
        if (!st.no28) {
            for (t = WAIT_DATA; t && !(GPUSTAT & 0x10000000); t--)
                ;
            if (!t)
                st.no28 = 1;
        }
        GP0 = *src++;
    }
    __asm__ volatile("mtc0 %0, $12" : : "r"(sr));
}

static void send(void)
{
    u32 k, j;

    put(CLUT_X, CLUT_Y, 16, 1, clut);
    put(CLUT2_X, CLUT2_Y, 16, 1, clut2);
    for (k = 0; k < st.nl; k++)
        for (j = 0; j < BROWS; j++)                      /* a row at a time: short masked stretches */
            put(TEX_X, TEX_Y + k * BROWS + j, ROW_B / 2, 1, lines[k] + j * (ROW_B / 4));
}

void vc_frame(void)
{
    u32 t, k, s = 0, e = 0, m, n, *p, *first, *last = 0, *ot;
    const u8 *pg, *hit = 0;
    int idx = -1;

    if (!st.active)
        return;
    t = VCOUNT - st.t0;
    pg = st.e + 2;
    for (k = 0; k < st.e[0]; k++) {
        s = rd16(pg);
        e = rd16(pg + 2);
        if (s <= t && t < e) {
            hit = pg;
            idx = k;
            break;
        }
        n = pg[4];
        for (pg += 5; n; n--)
            pg += 1 + pg[0];
    }
    if (!hit) {
        if (t >= st.end)
            st.active = 0;
        return;
    }
    if (idx != st.shown) {
        st.nl = hit[4];
        pg = hit + 5;
        for (k = 0; k < st.nl; k++) {
            raster(k, pg + 1, pg[0], k ? 0 : st.e[1]);
            pg += 1 + pg[0];
        }
        st.shown = idx;
        st.age = 0;
    }
    if (!(st.age++ % REFRESH))
        send();
    n = (t - s) * FADE_IN;
    m = (e - t) * (idx + 1 < st.e[0] ? FADE_SWAP : FADE_OUT);
    if (n < m)
        m = n;
    if (m > 0x80)
        m = 0x80;

    p = first = list[FB & 1];
    {                        /* the box: 0.75 m subtracted from the background (blend mode 2) */
        u32 a = 512, b = 0, y = BOTTOM - 2 - (st.nl - 1) * PITCH;
        for (k = 0; k < st.nl; k++) {
            if (st.x0[k] < a)
                a = st.x0[k];
            if (st.x1[k] > b)
                b = st.x1[k];
        }
        p[0] = 0x04000000u | ((u32)(p + 5) & 0xFFFFFFu);
        p[1] = 0xE1000240u | (TEX_X / 64);
        p[2] = 0x62000000u | (m * 3 / 4) * 0x010101u;
        p[3] = y << 16 | (a - 6);
        p[4] = ((st.nl - 1) * PITCH + BROWS + 2) << 16 | (b - a + 12);
        last = p;
        p += 5;
    }
    for (k = 0; k < st.nl; k++) {
        u32 y = BOTTOM - 1 - (st.nl - 1 - k) * PITCH, q;
        for (q = 0; q < 4; q++) {    /* the line's parts in texture pages 640, 704; each part twice (z, below) */
            u32 z = q & 1, a = (q >> 1) * 256, b = a + 256;
            if (st.x0[k] > a)
                a = st.x0[k];
            if (st.x1[k] < b)
                b = st.x1[k];
            if (a >= b)
                continue;
            p[0] = 0x01000000u | ((u32)(p + 2) & 0xFFFFFFu);     /* node: texture page */
            /* z 0: glyph and outline, white in clut2, subtracted (mode 2: B - F): black at full m;
             * z 1: the text's colour added (mode 1: B + F; the outline is black there). Both fade with m. */
            p[1] = (z ? 0xE1000220u : 0xE1000240u) | (TEX_X / 64 + (q >> 1));
            p[2] = 0x04000000u | ((u32)(p + 7) & 0xFFFFFFu);     /* node: the sprite; next: the next part */
            p[3] = 0x66000000u | m * 0x010101u;          /* textured sprite, modulated, blended */
            p[4] = y << 16 | a;
            p[5] = (z ? (CLUT_Y << 6 | CLUT_X >> 4) : (CLUT2_Y << 6 | CLUT2_X >> 4)) << 16 | (TEX_Y + k * BROWS) << 8 | (a & 255);
            p[6] = BROWS << 16 | (b - a);
            last = p + 2;
            p += 7;
        }
    }
    if (!last)
        return;
    ot = OT_ENTRY;
    *last = (*last & 0xFF000000u) | (*ot & 0xFFFFFFu);
    *ot = (*ot & 0xFF000000u) | ((u32)first & 0xFFFFFFu);
}

int vc_play(const u8 *clip, int vol, int a2, int a3)
{
    int r = se_play(clip, vol, a2, a3);
    u32 sid = rd16(clip + 0x12), lo = 0, hi = NENT, n;
    const u8 *pg;

    st.active = 0;
    if (r == -1 || !SUBS_ON)
        return r;
    while (lo < hi) {
        u32 mid = (lo + hi) / 2;
        if (vc_sids[mid] < sid)
            lo = mid + 1;
        else
            hi = mid;
    }
    if (lo >= NENT || vc_sids[lo] != sid)
        return r;
    st.e = vc_data + vc_offs[lo];
    st.end = 0;
    pg = st.e + 2;
    for (lo = st.e[0]; lo; lo--) {
        if (rd16(pg + 2) > st.end)
            st.end = rd16(pg + 2);
        n = pg[4];
        for (pg += 5; n; n--)
            pg += 1 + pg[0];
    }
    st.t0 = VCOUNT;
    st.shown = -1;
    st.active = 1;
    return r;
}

int vc_stop(void *drv, int h)
{
    st.active = 0;
    return snd_stop(drv, h);
}

/* func_80045DCC's entry: draw, then its first two instructions and on */
__asm__(".section .text.entry,\"ax\",@progbits\n\t.globl vc_entry\n\t.set push\n\t.set noreorder\n\t.set noat\n"
        "vc_entry:\n"
        "\taddiu $sp, $sp, -24\n\tsw $ra, 20($sp)\n\tjal vc_frame\n\tsw $a0, 16($sp)\n"
        "\tlw $a0, 16($sp)\n\tlw $ra, 20($sp)\n\taddiu $sp, $sp, 24\n"
        "\taddiu $sp, $sp, -0x28\n\tj 0x80045DD4\n\tsw $s0, 0x20($sp)\n"
        "\t.set pop\n\t.text\n");
