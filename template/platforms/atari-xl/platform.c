/* The Atari XL/XE's machine layer (cc65's text console): the rp_ calls of retro_platform.h.
 * ATASCII is ASCII for letters, digits and signs. */
#include <atari.h>
#include <conio.h>
#include <string.h>
#include "retro_platform.h"

unsigned char rp_init(void)
{
    clrscr();
    cursor(0);
    return RP_OK | RP_NO_NETWORK;       /* no network calls in this start; fujinet-lib adds them */
}

void rp_exit(void)
{
    /* Without a DOS there is nothing to go back to: wait for a key, so that the last screen stays
       readable, before the program ends. */
    cputs("\r\n(A KEY ENDS THE PROGRAM)");
    cgetc();
}

void rp_clear(void)
{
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
        for (; width && col < RP_COLS; --width, ++col)
            cputc(*s ? *s++ : ' ');     /* after the last cell cc65's cursor wraps, nothing scrolls */
        gotoxy(x, y);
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
   serial bus (disk, FujiNet) is busy */
unsigned char rp_stick(void)
{
    unsigned char j = ~PIA.porta;

    OS.atract = 0;                      /* the OS's screen saver counts keys only, not the stick */
    if (j & 1) return RP_KEY_UP;
    if (j & 2) return RP_KEY_DOWN;
    if (j & 4) return RP_KEY_LEFT;
    if (j & 8) return RP_KEY_RIGHT;
    return 0;
}

unsigned char rp_fire(void)
{
    return GTIA_READ.trig0 == 0;
}
