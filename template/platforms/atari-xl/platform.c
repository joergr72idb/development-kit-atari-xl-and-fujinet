/* The Atari XL/XE's machine layer (cc65's text console): the rp_ calls of retro_platform.h.
 * ATASCII is ASCII for letters, digits and signs. */
#include <atari.h>
#include <conio.h>
#include <string.h>
#include "retro_platform.h"

/* The text mode (ANTIC 2) has one hue for the whole screen. Own characters are shown in ANTIC 4: just as
 * many characters of 8 lines from the same memory, but 4 double pixels wide, 2 bits each for black or one
 * of 3 colours, and characters + 128 have COLPF3 for COLPF2 (Das ATARI Profibuch p.105). So rp_text
 * changes the mode of a row in the display list to what it writes there. COLPF2 is the background in
 * ANTIC 2 and a colour in ANTIC 4: a display list interrupt at the end of every row sets it for the next
 * one. It has less than one line's time for that, so it takes the colour straight from a table by VCOUNT.
 * Empty rows are ANTIC 4, so that there are few changes. Row 0 is always text. */
static unsigned char fields[128];
#define FIELD(row) fields[15 + 4 * (row)]       /* VCOUNT (lines / 2) in the last line of the row above */
static unsigned char font_space[2047];  /* the font must start at a multiple of 1024 */
static unsigned char *font;
static unsigned char shaped[128];       /* 0 = ordinary, 1 = own, $81 = own with COLPF3 */
static unsigned char colour;
static unsigned char old_x;
static unsigned char dli[] = {
    0x48,                               /* PHA */
    0x8E, 0, 0,                         /* STX old_x */
    0xAE, 0x0B, 0xD4,                   /* LDX VCOUNT */
    0xBD, 0, 0,                         /* LDA fields,X: the next row's */
    0x8D, 0x0A, 0xD4,                   /* STA WSYNC: wait for the end of the line */
    0x8D, 0x18, 0xD0,                   /* STA COLPF2 */
    0xAE, 0, 0,                         /* LDX old_x */
    0x68, 0x40                          /* PLA, RTI */
};
#define VDSLST  (*(unsigned char **)0x200)
#define DLIST   (*(unsigned char **)0x230)      /* SDLSTL: the display list */
#define CHBAS   (*(unsigned char *)0x2F4)       /* the font's page */
#define NMIEN   (*(unsigned char *)0xD40E)
#define CYAN    0x9A

static void row_mode(unsigned char row, unsigned char mode)     /* 2 or 4; 3 x 8 blank lines and row 0 */
{                                                               /* with an address come first in the list */
    DLIST[row + 5] = row < 23 ? mode | 0x80 : mode;
    FIELD(row) = mode == 4 ? CYAN : 0;
}

static void empty_rows(void)
{
    unsigned char i;

    for (i = 1; i < 24; ++i)
        row_mode(i, 4);
}

static void screen_on(void)
{

    font = (unsigned char *)(((unsigned int)font_space + 1023) & 0xFC00);
    memcpy(font, (unsigned char *)0xE000, 1024);
    CHBAS = (unsigned int)font >> 8;
    *(unsigned int *)(dli + 2) = *(unsigned int *)(dli + 17) = (unsigned int)&old_x;
    *(unsigned int *)(dli + 8) = (unsigned int)fields;
    VDSLST = dli;
    empty_rows();
    DLIST[3] |= 0x80;
    OS.color0 = 0xC8;                   /* ANTIC 4: green */
    OS.color1 = 0x1E;                   /* yellow; ANTIC 2 takes only its brightness for the text */
    OS.color2 = 0;                      /* the background of row 0 */
    OS.color3 = 0x48;                   /* pink for red and magenta */
    OS.color4 = 0;                      /* the border */
    NMIEN = 0xC0;
}

static void screen_off(void)            /* everything as the OS had it */
{
    unsigned char i;

    NMIEN = 0x40;
    for (i = 1; i < 24; ++i)
        DLIST[i + 5] = 2;
    DLIST[3] &= 0x7F;
    CHBAS = 0xE0;
    OS.color0 = 0x28;
    OS.color1 = 0xCA;
    OS.color2 = 0x94;
    OS.color3 = 0x46;
}

void rp_colour(unsigned char c)         /* for rp_shape; ordinary text is always white */
{
    colour = c;
}

void rp_shape(char code, const unsigned char *bits)
{
    static const unsigned char values[6] = { 2, 3, 1, 2, 3, 3 };        /* RP_WHITE ... RP_MAGENTA */
    unsigned char *f = font + ((unsigned int)(code - 32) << 3);
    unsigned char y, m, b, v;

    v = values[colour] * 0x55;          /* the 2 bits for all 4 pixels */
    for (y = 0; y < 8; ++y) {
        b = bits[y];
        m = (b | b << 1) & 0xAA;        /* a pair is set when one of its pixels is */
        m |= m >> 1;
        f[y] = m & v;
    }
    shaped[code] = colour == RP_RED || colour == RP_MAGENTA ? 0x81 : 1;
}

/* The stick and the fire button are read in every vertical blank too (a deferred VBI, after the OS's own):
 * it remembers a new press until rp_stick or rp_fire asks, so a short tap is not lost while the program is busy.
 * The OS leaves the deferred VBI out while the serial bus is busy (Profibuch p.94). */
static volatile unsigned char stick_tap, fire_tap;
static unsigned char stick_was, fire_was = 1;
static unsigned char vbi[] = {
    0xAD, 0x00, 0xD3,                   /*  0 LDA PORTA */
    0x49, 0x0F,                         /*  3 EOR #15: 1 = pressed */
    0x29, 0x0F,                         /*  5 AND #15 */
    0xCD, 0, 0,                         /*  7 CMP stick_was */
    0xF0, 0x09,                         /* 10 BEQ to 21: nothing new */
    0x8D, 0, 0,                         /* 12 STA stick_was */
    0xAA,                               /* 15 TAX: let go? */
    0xF0, 0x03,                         /* 16 BEQ to 21 */
    0x8D, 0, 0,                         /* 18 STA stick_tap */
    0xAD, 0x10, 0xD0,                   /* 21 LDA TRIG0: 0 = pressed */
    0xCD, 0, 0,                         /* 24 CMP fire_was */
    0xF0, 0x0A,                         /* 27 BEQ to 39 */
    0x8D, 0, 0,                         /* 29 STA fire_was */
    0xAA,                               /* 32 TAX */
    0xD0, 0x04,                         /* 33 BNE to 39 */
    0xE8,                               /* 35 INX: 1 */
    0x8E, 0, 0,                         /* 36 STX fire_tap */
    0x4C, 0x62, 0xE4                    /* 39 JMP XITVBV */
};
#define VVBLKD  (*(void **)0x224)
#define SRTIMR  (*(unsigned char *)0x22B)
#define KRPDEL  (*(unsigned char *)0x2D9)
#define KEYREP  (*(unsigned char *)0x2DA)
#define NOCLIK  (*(unsigned char *)0x2DB)
static void *old_vbi;
static unsigned char old_delay, old_repeat, old_click;
static unsigned char vbi_lo, vbi_hi;

static void set_vbi(void *routine)      /* SETVBV, so that no VBI comes between the two bytes (Profibuch p.114) */
{
    vbi_lo = (unsigned int)routine;
    vbi_hi = (unsigned int)routine >> 8;
    __asm__("ldy %v", vbi_lo);
    __asm__("ldx %v", vbi_hi);
    __asm__("lda #7");
    __asm__("jsr $E45C");
}

static void input_on(void)
{
    *(unsigned int *)(vbi + 8) = *(unsigned int *)(vbi + 13) = (unsigned int)&stick_was;
    *(unsigned int *)(vbi + 19) = (unsigned int)&stick_tap;
    *(unsigned int *)(vbi + 25) = *(unsigned int *)(vbi + 30) = (unsigned int)&fire_was;
    *(unsigned int *)(vbi + 37) = (unsigned int)&fire_tap;
    old_vbi = VVBLKD;
    set_vbi(vbi);
    old_delay = KRPDEL;
    old_repeat = KEYREP;
    old_click = NOCLIK;
#if RP_FAST_KEYS
    KRPDEL = 5;                         /* the OS's VBI repeats a held key: after 5 frames instead of */
    KEYREP = 3;                         /* 40, then every 3 (Profibuch p.39, 144) */
#endif
    NOCLIK = 255;                       /* no key clicks */
}

static void input_off(void)
{
    set_vbi(old_vbi);
    SRTIMR = KRPDEL = old_delay;        /* a key still held must not repeat into the next question */
    KEYREP = old_repeat;
    NOCLIK = old_click;
    OS.ch = 255;
}

unsigned char rp_init(void)
{
    clrscr();
    cursor(0);
    input_on();
    screen_on();
    return RP_OK | RP_NO_NETWORK;       /* no network calls in this start; fujinet-lib adds them */
}

void rp_exit(void)
{
    /* Without a DOS there is nothing to go back to: wait for a key, so that the last screen stays
       readable, before the program ends. */
    screen_off();
    input_off();
    cputs("\r\n(A KEY ENDS THE PROGRAM)");
    cgetc();
}

void rp_clear(void)
{
    empty_rows();
    clrscr();
}

/* cc65's console does not scroll: past row 23 it goes back to row 0 (libsrc/atari/cputc.s,
   newline). The text screen is 40 x 24 bytes from SAVMSC; conio keeps the character under its
   cursor in OLDCHR at OLDADR (Das ATARI Profibuch p.24-25): put it back before moving the lines,
   read it again after. */
#define SAVMSC  (*(unsigned char **)0x58)
#define OLDCHR  (*(unsigned char *)0x5D)
#define OLDADR  (*(unsigned char **)0x5E)

static void scroll_up(void)
{
    unsigned char *s = SAVMSC;

    *OLDADR = OLDCHR;
    memmove(s, s + 40, 23 * 40);
    memset(s + 23 * 40, 0, 40);         /* screen code 0 = space */
    OLDCHR = *OLDADR;
}

static void next_line(void)
{
    if (wherey() >= 23) {
        scroll_up();
        gotoxy(0, 23);
    } else
        gotoxy(0, wherey() + 1);
}

void rp_print(const char *s)
{
    for (; *s; ++s) {
        if (wherey())
            row_mode(wherey(), 2);
        if (*s == '\n')
            next_line();
        else if (wherex() == 39 && wherey() >= 23) {
            cputc(*s);                  /* the last cell: print it, then scroll, not wrap */
            scroll_up();
            gotoxy(0, 23);
        } else
            cputc(*s);
    }
}

/* ATASCII from the keyboard -> the codes of retro_platform.h (cursor keys: CTRL + arrows) */
static unsigned char key_code(unsigned char c)
{
    switch (c) {
    case CH_CURS_UP:    return RP_KEY_UP;
    case CH_CURS_DOWN:  return RP_KEY_DOWN;
    case CH_CURS_LEFT:  return RP_KEY_LEFT;
    case CH_CURS_RIGHT: return RP_KEY_RIGHT;
    case CH_DEL:        return RP_KEY_DEL;
    case CH_ENTER:      return RP_KEY_ENTER;  /* ATASCII EOL, 155 */
    case CH_ESC:        return RP_KEY_ESC;
    }
    if (c >= 'a' && c <= 'z')
        return c - 'a' + 'A';
    return c;
}

unsigned char rp_key(void)
{
    return kbhit() ? key_code(cgetc()) : RP_KEY_NONE;
}

unsigned char rp_wait_key(void)
{
    return key_code(cgetc());           /* the Atari joystick does not type keys */
}

void rp_text(unsigned char row, unsigned char col, const char *s, unsigned char width)
{
    unsigned char x = wherex(), y = wherey();

    if (row < RP_ROWS) {
        gotoxy(col, row);
        for (; *s == ' ' && width && col < RP_COLS; --width, ++col, ++s)
            cputc(' ');
        if (*s && row)
            row_mode(row, shaped[*s] ? 4 : 2);
        for (; width && col < RP_COLS; --width, ++col)
            if (*s) {
                cputc(*s | (shaped[*s] & 0x80));
                ++s;
            } else
                cputc(' ');             /* after the last cell cc65's cursor wraps, nothing scrolls */
        gotoxy(x, y);
    }
}

/* POKEY's channel 1: 64 kHz / 2 / (AUDF + 1), so 130 Hz (C3) is about the lowest: C2 to B2 sound an octave
 * higher */
#define AUDF1   (*(unsigned char *)0xD200)
#define AUDC1   (*(unsigned char *)0xD201)
#define AUDCTL  (*(unsigned char *)0xD208)
#define SKCTL   (*(unsigned char *)0xD20F)

void rp_tone(unsigned char note)
{
    static const unsigned char dividers[12] = {        /* C3 to B3 */
        244, 231, 218, 205, 194, 183, 173, 163, 154, 145, 137, 129 };
    static unsigned char playing;
    unsigned char octave = 0;

    if (note == playing)
        return;
    playing = note;
    AUDCTL = 0;                         /* the serial bus leaves other values (Profibuch p.75) */
    SKCTL = 3;
    if (!note)
        AUDC1 = 0;
    else if (note == RP_NOISE) {
        AUDF1 = 12;
        AUDC1 = 0x88;
    } else {
        if (note < 48)
            note += 12;
        for (note -= 48; note >= 12; note -= 12)
            ++octave;
        AUDF1 = (dividers[note] >> octave) - 1;
        AUDC1 = 0xA8;                   /* a pure tone, volume 8 */
    }
}

/* the low 16 bits of RTCLOK, counted by the OS in every frame */
unsigned int rp_clock(void)
{
    unsigned char hi, lo;

    do {                                /* the interrupt may count between the two reads */
        hi = OS.rtclok[1];
        lo = OS.rtclok[2];
    } while (hi != OS.rtclok[1]);
    return ((unsigned int)hi << 8) | lo;
}

/* joystick in port 1, read from the hardware: the OS does not copy it to STICK0/STRIG0 while the
   serial bus (disk, FujiNet) is busy; or else the last tap that the VBI saw */
unsigned char rp_stick(void)
{
    unsigned char j = ~PIA.porta & 15;

    if (!j)
        j = stick_tap;
    stick_tap = 0;

    OS.atract = 0;                      /* the OS's screen saver counts keys only, not the stick */
    if (j & 1) return RP_KEY_UP;
    if (j & 2) return RP_KEY_DOWN;
    if (j & 4) return RP_KEY_LEFT;
    if (j & 8) return RP_KEY_RIGHT;
    return 0;
}

unsigned char rp_fire(void)
{
    unsigned char f = fire_tap;

    fire_tap = 0;
    return f || GTIA_READ.trig0 == 0;
}
