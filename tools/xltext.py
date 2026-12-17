#!/usr/bin/env python3
"""The Atari's text screen as plain text, from a memory dump of the kit's atari800 (make shot).

    xltext.py DUMP OUT.txt

DUMP: 64 KB as the CPU sees it, then ANTIC's DLIST (lo, hi), CHBASE, CHACTL, DMACTL - written by
the kit's atari800 when the playback ends and ATARI800_KIT_MEMDUMP names a file
(tools/atari800-kit.patch). The display list is followed like ANTIC does: every text mode line
(ANTIC modes 2-7: GRAPHICS 0, 1, 2 and the 4-colour text modes) becomes one line of OUT, in screen
order; blank lines and bitmap lines are left out. So a program with its own display list or its
own screen memory is read too.

The characters are read by their code, not their look: a program with its own font gives the
characters of the standard font at those codes. Like the C64 kit's shot.txt: plain ASCII, inverse
characters as normal ones, graphics characters as '#', no spaces at the line ends.
"""
import sys

TEXT_MODES = {  # ANTIC mode: (bytes per line at normal width, characters have an inverse bit)
    2: (40, True), 3: (40, True), 4: (40, False), 5: (40, False), 6: (20, False), 7: (20, False)}
BITMAP_BYTES = {8: 10, 9: 10, 10: 20, 11: 20, 12: 20, 13: 40, 14: 40, 15: 40}
WIDTH = {1: 0.8, 2: 1.0, 3: 1.2}    # DMACTL bits 0-1: narrow, normal, wide playfield


def atascii(code):
    """An ANTIC character code (0-127) as plain ASCII; '#' for graphics characters."""
    c = code + 32 if code < 64 else code - 64 if code < 96 else code   # internal -> ATASCII
    if 32 <= c <= 122 and c != 96:                                       # 96 = diamond
        return chr(c)
    if c == 124:
        return "|"
    return "#"


def lines_of(mem, dlist, dmactl):
    width = WIDTH.get(dmactl & 3)
    if width is None or not dmactl & 0x20:      # playfield or display list DMA off: no screen
        return []
    out, pc, scan, seen = [], dlist, 0, 0
    while seen < 240:                           # at most a frame's worth of instructions
        ins = mem[pc]
        mode = ins & 15
        nxt = (pc & 0xFC00) | ((pc + 1) & 0x3FF)          # the DL counter wraps at 1 KB
        if mode == 0:                           # blank lines
            pc, seen = nxt, seen + 1
            continue
        if mode == 1:                           # jump; JVB (bit 6) ends the frame
            if ins & 0x40:
                break
            pc = mem[nxt] | mem[(nxt + 1) & 0xFFFF] << 8
            seen += 1
            continue
        if ins & 0x40:                          # LMS: a new screen memory address
            scan = mem[nxt] | mem[(nxt + 1) & 0xFFFF] << 8
            nxt = (pc & 0xFC00) | ((pc + 3) & 0x3FF)
        hscroll = ins & 0x10
        if mode in TEXT_MODES:
            base, inverse = TEXT_MODES[mode]
            n = int(base * width)
            fetch = int(base * WIDTH[min(3, (dmactl & 3) + 1)]) if hscroll and dmactl & 3 < 3 else n
            line = ""
            for i in range(n):
                c = mem[(scan & 0xF000) | ((scan + i) & 0xFFF)]    # the scan counter wraps at 4 KB
                line += atascii(c & 0x7F if inverse else c & 0x3F)
            out.append(line.rstrip())
            scan = (scan & 0xF000) | ((scan + fetch) & 0xFFF)
        else:
            base = BITMAP_BYTES[mode]
            n = int(base * WIDTH[min(3, (dmactl & 3) + 1)]) if hscroll and dmactl & 3 < 3 else int(base * width)
            scan = (scan & 0xF000) | ((scan + n) & 0xFFF)
        pc, seen = nxt, seen + 1
    return out


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: xltext.py DUMP OUT.txt")
    data = open(sys.argv[1], "rb").read()
    if len(data) != 0x10000 + 5:
        sys.exit(f"xltext: {sys.argv[1]}: {len(data)} bytes, expected {0x10000 + 5}")
    mem = data[:0x10000]
    dlist = data[0x10000] | data[0x10001] << 8
    dmactl = data[0x10004]
    lines = lines_of(mem, dlist, dmactl)
    if not lines:                               # ANTIC's own pointer gave nothing: the OS shadow
        lines = lines_of(mem, mem[0x230] | mem[0x231] << 8, mem[0x22F])
    with open(sys.argv[2], "w") as f:
        f.write("".join(l + "\n" for l in lines))


if __name__ == "__main__":
    main()
