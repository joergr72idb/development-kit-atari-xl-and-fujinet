"""What the program has written into ANTIC, GTIA, POKEY and PIA, with its meaning (xl_mcp.py's tool "chips").

Most of these registers can only be written: reading their address gives something else ($D010 is GRAFP3 to write and
TRIG0 to read). atari800's monitor knows the values; here they get their addresses, the OS's copy ("shadow") and words.
Bits, shadows: Das ATARI Profibuch (ABBUC edition) PDF p.17, 39-46, 51, 55, 69-86; pitch: ATARI 600XL/800XL INTERN
(ABBUC edition) p.158 and 163."""
import re

CPU = 1773447                               # PAL


def bits(v, names, none="-"):
    """names: [(mask, text)]"""
    return ", ".join(t for m, t in names if v & m) or none


def dmactl(v, r):
    if not v & 0x23:
        return "no picture: display list and playfield off"
    return ", ".join(["display list on" if v & 0x20 else "display list off",
                      ("no playfield", "narrow playfield (32 characters)", "normal playfield (40 characters)",
                       "wide playfield (48 characters)")[v & 3]]
                     + (["players"] if v & 8 else []) + (["missiles"] if v & 4 else [])
                     + ([("one" if v & 0x10 else "two") + "-line resolution"] if v & 12 else []))


def chactl(v, r):
    return bits(v, [(1, "inverse characters are blank"), (2, "inverse characters are inverse"), (4, "upside down")],
                "inverse characters look normal")


def prior(v, r):
    order = [t for m, t in ((1, "players in front of the playfield"), (2, "players 0-1, playfield, players 2-3"),
                            (4, "playfield in front of the players"),
                            (8, "playfield 0-1, players, playfield 2-3")) if v & m]
    more = [("", "GTIA mode 1: 16 brightnesses", "GTIA mode 2: 9 colours", "GTIA mode 3: 16 colours")[v >> 6]]
    more += ["overlapping players mix their colours"] if v & 0x20 else []
    more += ["missiles are a fifth player"] if v & 0x10 else []
    return ", ".join((order or ["no order chosen"]) + [m for m in more if m])


def sizep(v, r):
    return ("normal width", "double width", "normal width", "four times as wide")[v & 3]


def sizem(v, r):
    return ", ".join(f"{i}: {('1x', '2x', '1x', '4x')[v >> 2 * i & 3]}" for i in range(4))


def pixels(v, r):
    return f"{v:08b}".replace("0", ".").replace("1", "#")


def colour(v, r):
    return ("grey" if v < 16 else f"colour {v >> 4}") + f", brightness {v & 14} of 14"


def vdelay(v, r):
    return bits(v, [(0x10 << i, f"player {i}") for i in range(4)] + [(1 << i, f"missile {i}") for i in range(4)],
                "") + " one line lower" if v else "no delay"


def gractl(v, r):
    return bits(v, [(2, "players on"), (1, "missiles on"), (4, "fire buttons are latched")], "players and missiles off")


def hpos(v, r):
    return "outside the picture" if v < 0x20 or v > 0xDF else "from the left, in colour clocks"


def nmien(v, r):
    return bits(v, [(0x80, "display list interrupt"), (0x40, "vertical blank interrupt")], "all off")


IRQS = [(0x80, "BREAK key"), (0x40, "other keys"), (0x20, "serial input ready"), (0x10, "serial output needed"),
        (8, "serial output finished"), (4, "timer 4"), (2, "timer 2"), (1, "timer 1")]


def audctl(v, r):
    return bits(v, [(0x40, "channel 1 at 1.77 MHz"), (0x20, "channel 3 at 1.77 MHz"), (0x10, "channels 1+2 are one with 16 bits"),
                    (8, "channels 3+4 are one with 16 bits"), (4, "high-pass 1 by 2"), (2, "high-pass 3 by 4"),
                    (1, "15 kHz clock"), (0x80, "short noise")], "four channels, 64 kHz clock")


def audf(n):
    def pitch(v, r):
        ctl, first = r["AUDCTL"], n in (1, 3)
        joined, fast = ctl & (0x10 if n < 3 else 8), ctl & (0x40 if n < 3 else 0x20)
        if joined and first:
            return f"low byte for channel {n + 1}"
        div = v * 256 + r[f"AUDF{n - 1}"] if joined else v
        if fast and (first or joined):
            hz = CPU / 2 / (div + (7 if joined else 4))
        else:
            hz = CPU / (114 if ctl & 1 else 28) / 2 / (div + 1)
        return f"{hz:.0f} Hz as a pure tone (PAL)"
    return pitch


def audc(v, r):
    if not v & 15:
        return "silent"
    if v & 0x10:
        return f"the volume itself is the sound: {v & 15}"
    d = v >> 5
    kind = "pure tone" if d & 5 == 5 else "buzz (4 bits)" if d == 6 else "noise (17 bits)" if d == 4 else \
        "buzz (5 bits)" if d & 5 == 1 else "noise (5 and 17 bits)" if d == 0 else "buzz (5 and 4 bits)"
    return f"{kind}, volume {v & 15} of 15"


def skctl(v, r):
    return ", ".join((["keyboard on"] if v & 2 else ["keyboard off"]) + (["debounce"] if v & 1 else [])
                     + (["fast paddles"] if v & 4 else []) + (["two-tone"] if v & 8 else [])
                     + ([f"serial mode {v >> 4 & 7}"] if v & 0x70 else []) + (["serial break"] if v & 0x80 else []))


def skstat(v, r):
    return bits(v ^ 0xFF, [(4, "a key is held down"), (8, "SHIFT is down"), (2, "serial input busy"), (0x80, "serial frame error"),
                           (0x40, "keyboard overrun"), (0x20, "serial overrun")], "nothing special")


def portb(v, r):
    return ", ".join(["OS ROM" if v & 1 else "RAM instead of the OS", "BASIC off" if v & 2 else "BASIC on"]
                     + ([] if v & 0x80 else ["self test at $5000"])
                     + ([] if v & 0x10 else [f"CPU in extra bank {v >> 2 & 3} (130XE)"])
                     + ([] if v & 0x20 else [f"ANTIC in extra bank {v >> 2 & 3} (130XE)"]))


def pactl(v, r):
    return ("cassette motor off" if v & 8 else "cassette motor on") + \
        (", PORTA is data" if v & 4 else ", PORTA sets the direction")


def pbctl(v, r):
    return ("serial command line off" if v & 8 else "serial command line on") + \
        (", PORTB is data" if v & 4 else ", PORTB sets the direction")


def page(v, r):
    return f"at ${v << 8:04X}"


# name: (address, the OS's copy, meaning). READ: the chip's answer, not what the program wrote
ANTIC = [("DMACTL", 0xD400, "SDMCTL $22F", dmactl), ("CHACTL", 0xD401, "CHACT $2F3", chactl),
         ("DLISTL", 0xD402, "SDLSTL $230", lambda v, r: "low byte"),
         ("DLISTH", 0xD403, "SDLSTH $231", lambda v, r: f"ANTIC stands at ${v << 8 | r['DLISTL']:04X} in the display list"),
         ("HSCROL", 0xD404, "", lambda v, r: f"{v & 15} colour clocks to the right"), ("VSCROL", 0xD405, "", lambda v, r: f"{v & 15} lines up"),
         ("PMBASE", 0xD407, "", lambda v, r: f"player graphics at ${v << 8 & (0xF800 if r['DMACTL'] & 16 else 0xFC00):04X}"),
         ("CHBASE", 0xD409, "CHBAS $2F4", lambda v, r: f"characters at ${v << 8:04X}" + (" (ROM)" if v == 0xE0 else " (ROM, international)" if v == 0xCC else "")),
         ("VCOUNT", 0xD40B, "", lambda v, r: f"drawing line {2 * v}"), ("NMIEN", 0xD40E, "", nmien)]
GTIA = [(f"HPOSP{i}", 0xD000 + i, "", hpos) for i in range(4)] + [(f"HPOSM{i}", 0xD004 + i, "", hpos) for i in range(4)] + \
       [(f"SIZEP{i}", 0xD008 + i, "", sizep) for i in range(4)] + [("SIZEM", 0xD00C, "", sizem)] + \
       [(f"GRAFP{i}", 0xD00D + i, "", pixels) for i in range(4)] + [("GRAFM", 0xD011, "", pixels)] + \
       [(f"COLPM{i}", 0xD012 + i, f"PCOLR{i} ${0x2C0 + i:X}", colour) for i in range(4)] + \
       [(n, 0xD016 + i, f"COLOR{i} ${0x2C4 + i:X}", colour) for i, n in enumerate(("COLPF0", "COLPF1", "COLPF2", "COLPF3", "COLBK"))] + \
       [("PRIOR", 0xD01B, "GPRIOR $26F", prior), ("VDELAY", 0xD01C, "", vdelay), ("GRACTL", 0xD01D, "", gractl)]
POKEY = [x for i in range(4) for x in ((f"AUDF{i + 1}", 0xD200 + 2 * i, "", audf(i + 1)), (f"AUDC{i + 1}", 0xD201 + 2 * i, "", audc))] + \
        [("AUDCTL", 0xD208, "", audctl), ("KBCODE", 0xD209, "", lambda v, r: "the last key's code"),
         ("IRQEN", 0xD20E, "POKMSK $10", lambda v, r: bits(v, IRQS, "all off")),
         ("IRQST", 0xD20E, "", lambda v, r: bits(v ^ 0xFF, IRQS, "none") + " waiting"),
         ("SKCTL", 0xD20F, "SSKCTL $232", skctl), ("SKSTAT", 0xD20F, "", skstat)]
PIA = [("PORTA", 0xD300, "", lambda v, r: "what the program put out to the joystick ports"), ("PORTB", 0xD301, "", portb),
       ("PACTL", 0xD302, "", pactl), ("PBCTL", 0xD303, "", pbctl)]
READ = {"VCOUNT", "KBCODE", "IRQST", "SKSTAT"}
CHIPS = [("ANTIC", "fetches the picture from memory", ANTIC), ("GTIA", "colours, players and missiles", GTIA),
         ("POKEY", "sound, keyboard, serial port", POKEY), ("PIA", "joystick ports, memory switches", PIA)]


def describe(texts):
    """texts: the monitor's answers to the commands ANTIC, GTIA, POKEY, PIA (in the order of CHIPS)"""
    out = []
    for (chip, does, regs), text in zip(CHIPS, texts):
        text = text.split("Second chip:")[0]                    # stereo: only the first POKEY
        r = {n: int(v, 16) for n, v in re.findall(r"\b([A-Z]+\d?)= ?([0-9A-F]{2})\b", text)}
        missing = [n for n, *_ in regs if n not in r]
        if missing:
            raise ValueError(f"{chip}: no {', '.join(missing)} in the monitor's answer")
        rows = []
        for n, a, shadow, means in regs:
            row = {"name": n, "address": f"${a:04X}", "value": f"${r[n]:02X}", "means": means(r[n], r)}
            if shadow:
                row["shadow"] = shadow
            if n in READ:
                row["read"] = True
            rows.append(row)
        out.append({"name": chip, "does": does, "registers": rows})
    return out
