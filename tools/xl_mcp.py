#!/usr/bin/env python3
"""xl_mcp.py - an MCP server (stdio, Python standard library only) for the Atari XL in atari800.

An AI agent (Claude Code: the kit's .mcp.json) drives the emulated Atari and debugs a program in
it: screen text (read from the Atari's memory through its display list) and screenshots, keys,
console keys and joysticks, registers, memory, disassembly, breakpoints (PC, memory reads and
writes, registers), stepping, labels from ca65/cc65. It talks to tools/xl_ctl.py (make mcp),
which runs atari800 with its monitor on pipes; make mcp has to be running first.

Addresses: $2000, 0x2000, 2000h, #8192 (decimal), or a label (main = cc65's _main, after
load_labels or start_program).
"""
import base64
import gzip
import json
import os
import re
import shutil
import socket
import sys
import time
import zlib

import xl_chips

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(KIT, "build", "mcp")
SOCK = os.path.join(DIR, "ctl.sock")
PROTO = "2025-06-18"

# characters -> atari800 key codes (AKEY, src/atari800/src/akey.h); Shift is in the code (0x40)
CHARS = {' ': 0x21, '!': 0x5f, '"': 0x5e, '#': 0x5a, '$': 0x58, '%': 0x5d, '&': 0x5b, "'": 0x73,
         '(': 0x70, ')': 0x72, '*': 0x07, '+': 0x06, ',': 0x20, '-': 0x0e, '.': 0x22, '/': 0x26,
         '0': 0x32, '1': 0x1f, '2': 0x1e, '3': 0x1a, '4': 0x18, '5': 0x1d, '6': 0x1b, '7': 0x33,
         '8': 0x35, '9': 0x30, ':': 0x42, ';': 0x02, '<': 0x36, '=': 0x0f, '>': 0x37, '?': 0x66,
         '@': 0x75, 'A': 0x7f, 'B': 0x55, 'C': 0x52, 'D': 0x7a, 'E': 0x6a, 'F': 0x78, 'G': 0x7d,
         'H': 0x79, 'I': 0x4d, 'J': 0x41, 'K': 0x45, 'L': 0x40, 'M': 0x65, 'N': 0x63, 'O': 0x48,
         'P': 0x4a, 'Q': 0x6f, 'R': 0x68, 'S': 0x7e, 'T': 0x6d, 'U': 0x4b, 'V': 0x50, 'W': 0x6e,
         'X': 0x56, 'Y': 0x6b, 'Z': 0x57, '[': 0x60, '\\': 0x46, ']': 0x62, '^': 0x47, '_': 0x4e,
         'a': 0x3f, 'b': 0x15, 'c': 0x12, 'd': 0x3a, 'e': 0x2a, 'f': 0x38, 'g': 0x3d, 'h': 0x39,
         'i': 0x0d, 'j': 0x01, 'k': 0x05, 'l': 0x00, 'm': 0x25, 'n': 0x23, 'o': 0x08, 'p': 0x0a,
         'q': 0x2f, 'r': 0x28, 's': 0x3e, 't': 0x2d, 'u': 0x0b, 'v': 0x10, 'w': 0x2e, 'x': 0x16,
         'y': 0x2b, 'z': 0x17, '|': 0x4f, '\n': 0x0c, '\t': 0x2c}
NAMED = {"return": 0x0c, "enter": 0x0c, "space": 0x21, "esc": 0x1c, "escape": 0x1c, "tab": 0x2c,
         "backspace": 0x34, "delete": 0x34, "help": 0x11, "up": 0x8e, "down": 0x8f, "left": 0x86,
         "right": 0x87, "clear": 0x76, "insert": 0xb7, "deletechar": 0xb4, "caps": 0x3c,
         "capslock": 0x3c, "atari": 0x27, "inverse": 0x27, "break": -5,
         "f1": 0x03, "f2": 0x04, "f3": 0x13, "f4": 0x14}
CONSOL = {"start": 6, "select": 5, "option": 3}
STICK = {"up": 1, "down": 2, "left": 4, "right": 8}
NONE = "FFFF 7 FF FF 1 1"           # KITIN: no key, no console key, sticks centred, no fire


class Error(Exception):
    pass


def kitin(key=-1, consol=7, port0=0xFF, trig0=1, frames=3):
    return f"KITIN {key & 0xFFFF:X} {consol:X} {port0:X} FF {trig0:X} 1 {frames:X}"


def atascii(c):
    """an ATASCII code as a readable character"""
    c &= 0x7F
    if 0x20 <= c < 0x7B and c != 0x60:
        return chr(c)
    return {0x7C: "|", 0x60: "◆", 0x7B: "♠", 0x7D: "↰", 0x7E: "◀", 0x7F: "▶", 0x12: "─", 0x14: "●",
            0x1B: "␛", 0x1C: "↑", 0x1D: "↓", 0x1E: "←", 0x1F: "→", 0x00: "♥"}.get(c, "·")


def internal_to_atascii(b):
    i = b & 0x7F
    return (i + 0x20) if i < 0x40 else (i - 0x40) if i < 0x60 else i


class Session:
    def __init__(self):
        self.f = None
        self.labels = {}                    # name -> address
        self.by_addr = {}                   # address -> name
        self.label_file = None
        self.bps = []                       # {"id", "conds", "what"}
        self.fresh = None                   # the PC a step, a pause or SETPC led to: its instruction has not stopped us yet
        self.next_id = 1

    # ---- xl_ctl.py ---------------------------------------------------------------------------

    def ctl(self, **req):
        for attempt in (0, 1):
            if self.f is None:
                if not os.path.exists(SOCK):
                    raise Error(f"atari800 is not running for MCP: start it with 'make mcp' in the kit ({KIT})")
                s = socket.socket(socket.AF_UNIX)
                s.connect(SOCK)
                self.f = s.makefile("rw", encoding="latin1")
            try:
                self.f.write(json.dumps(req) + "\n")
                self.f.flush()
                line = self.f.readline()
                if not line:
                    raise OSError("closed")
                ans = json.loads(line)
                if not ans.get("ok"):
                    raise Error(ans.get("error", "failed"))
                return ans
            except OSError:
                self.f = None
                if attempt or req.get("op") == "quit":
                    raise Error("the connection to xl_ctl.py is gone (atari800 ended?)")

    def mon(self, *cmds):
        return self.ctl(op="cmds", cmds=list(cmds))["out"]

    # ---- addresses and labels ------------------------------------------------------------------

    def addr(self, a):
        a = str(a).strip()
        for pat, base, cut in ((r"\$([0-9a-fA-F]{1,4})", 16, 1), (r"0[xX]([0-9a-fA-F]{1,4})", 16, 1),
                               (r"([0-9a-fA-F]{1,4})[hH]", 16, 1), (r"#(\d+)", 10, 1), (r"(\d+)", 10, 1)):
            m = re.fullmatch(pat, a)
            if m:
                return int(m.group(cut), base) & 0xFFFF
        for n in (a, "_" + a):
            if n in self.labels:
                return self.labels[n]
        raise Error(f"unknown address or label {a!r} (load_labels first?)")

    def label(self, a):
        if a in self.by_addr:
            return self.by_addr[a]
        best = None                         # name+offset only in program memory, not for
        for v, n in self.by_addr.items():   # page 0-3 (zero page, stack, OS variables)
            if 0x400 <= v <= a and a - v < 0x200 and (best is None or v > best[0]):
                best = (v, n)
        return f"{best[1]}+{a - best[0]:X}" if best else ""

    def t_load_labels(self, path):
        path = os.path.abspath(path)
        if not os.path.exists(path):
            raise Error(f"no {path}")
        labels = {}
        with open(path, errors="replace") as f:
            for line in f:
                m = re.match(r"\s*(?:al\s+)?([0-9a-fA-F]{4,6})\s+\.?([A-Za-z_@][\w@.]*)", line) or \
                    re.match(r"\s*\.?([A-Za-z_@][\w@.]*)\s*[:=]\s*\$?([0-9a-fA-F]{2,6})", line)
                if not m:
                    continue
                a, n = m.groups() if re.fullmatch(r"[0-9a-fA-F]+", m.group(1)) else m.groups()[::-1]
                if n.startswith("__"):      # the linker's own names (sizes, segment starts)
                    continue
                labels[n] = int(a, 16) & 0xFFFF
        if not labels:
            raise Error(f"no labels in {path} (ca65/ld65 -Ln format: 'al 002000 .name')")
        os.makedirs(DIR, exist_ok=True)
        lab = os.path.join(DIR, "labels.lab")
        with open(lab, "w") as f:
            for n, a in sorted(labels.items(), key=lambda x: x[1]):
                f.write(f"{a:04X} {n}\n")
        out = self.mon(f"LABELS ADD {lab}")[0].strip()
        self.labels = labels
        self.by_addr = {}
        for n, a in sorted(labels.items()):     # an address: prefer C names, then the shortest
            old = self.by_addr.get(a)
            if old is None or (n.startswith("_") and not old.startswith("_")) or \
                    (n.startswith("_") == old.startswith("_") and len(n) < len(old)):
                self.by_addr[a] = n
        self.label_file = path
        return f"{len(labels)} labels from {path} (the monitor: {out})"

    # ---- state -----------------------------------------------------------------------------------

    def report(self, st):
        out = {"state": st["state"]}
        w = st.get("where", "")
        m = re.search(r"A=(\w\w) X=(\w\w) Y=(\w\w) S=(\w\w) P=(\S+) PC=(\w{4}): (.*)", w)
        if m:
            pc = int(m.group(6), 16)
            out.update(pc=f"${pc:04X}", A=m.group(1), X=m.group(2), Y=m.group(3), S=m.group(4),
                       P=m.group(5), instruction=m.group(7).strip())
            if self.label(pc):
                out["at"] = self.label(pc)
        return out

    def t_status(self):
        out = self.report(self.ctl(op="status"))
        out["breakpoints"] = [b["what"] for b in self.bps]
        out["labels"] = self.label_file
        return json.dumps(out, indent=1)

    # ---- memory ----------------------------------------------------------------------------------

    def read(self, a, n):
        """bytes from the Atari's memory (the monitor's M lists 256 at a time)"""
        cmds = [f"M {(a + i) & 0xFFFF:04X}" for i in range(0, n, 256)]
        data = {}
        for out in self.mon(*cmds):
            for m in re.finditer(r"^([0-9A-F]{4}): ((?:[0-9A-F]{2} ){16})", out, re.M):
                base = int(m.group(1), 16)
                for i, b in enumerate(m.group(2).split()):
                    data[(base + i) & 0xFFFF] = int(b, 16)
        return bytes(data.get((a + i) & 0xFFFF, 0) for i in range(n))

    def t_read_memory(self, addr, length=64):
        a, n = self.addr(addr), max(1, min(int(length), 4096))
        bs = self.read(a, n)
        lines = []
        for i in range(0, n, 16):
            chunk = bs[i:i + 16]
            lines.append(f"{(a + i) & 0xFFFF:04X}  {' '.join(f'{b:02x}' for b in chunk):<47}  "
                         + "".join(chr(b) if 32 <= b < 127 else "." for b in chunk))
        return "\n".join(lines)

    def t_write_memory(self, addr, data):
        bs = bytes.fromhex(data.replace(" ", ""))
        if not bs:
            raise Error("no bytes")
        a = self.addr(addr)
        # in short pieces: the monitor cuts a long line off without a word
        self.mon(*(f"C {(a + i) & 0xFFFF:04X} " + " ".join(f"{b:02X}" for b in bs[i:i + 16]) for i in range(0, len(bs), 16)))
        return f"{len(bs)} bytes written at ${a:04X}"

    def t_disassemble(self, addr=None, count=16):
        count = max(1, min(int(count), 200))
        a = self.addr(addr) if addr is not None else None
        if a is None:
            m = re.search(r"PC=(\w{4})", self.ctl(op="status").get("where", ""))
            a = int(m.group(1), 16) if m else int(self.mon("SHOW")[0].split("PC=")[1][:4], 16)
        lines = []
        while len(lines) < count:
            out = self.mon(f"D {a:04X}")[0]
            got = [l for l in out.splitlines() if re.match(r"[0-9A-F]{4}: ", l)]
            if not got:
                break
            for l in got:
                n = int(l[:4], 16)
                if n in self.by_addr:
                    lines.append(f"{self.by_addr[n]}:")
                lines.append(l)
            a = (int(got[-1][:4], 16) + len(got[-1][6:15].split())) & 0xFFFF
        out, n = [], 0
        for l in lines:
            out.append(l)
            if re.match(r"[0-9A-F]{4}: ", l):
                n += 1
                if n == count:
                    break
        return "\n".join(out)

    def t_registers(self):
        out = self.mon("SHOW")[0]
        st = self.report({"state": "", "where": out.strip().splitlines()[-1] if out.strip() else ""})
        st.pop("state", None)
        return json.dumps(st, indent=1)

    # ---- the screen ------------------------------------------------------------------------------

    def t_screen_text(self):
        """the text lines of the screen, from ANTIC's display list (SDLSTL $230)"""
        zp = self.read(0x22F, 3)
        dmactl, dl = zp[0], zp[1] | zp[2] << 8
        if not dmactl & 0x20:
            return "(display list DMA is off: no screen)"
        width = {1: 32, 2: 40, 3: 48}.get(dmactl & 3, 40)
        dlb = self.read(dl, 256)
        rows, i, mem, graphics = [], 0, 0, 0
        cache = {}

        def line(addr, n):
            page = []
            for k in range(n):
                x = (addr & 0xF000) | ((addr + k) & 0x0FFF)     # ANTIC wraps at 4K
                if x not in cache:
                    base = x & ~0xFF
                    for j, b in enumerate(self.read(base, 256)):
                        cache[base + j] = b
                page.append(cache[x])
            return page

        while i < len(dlb) and len(rows) < 60:
            ins = dlb[i]
            mode = ins & 0x0F
            if mode == 1:                       # jump; JVB ends the frame
                if ins & 0x40:
                    break
                i = 0 if False else i + 3
                continue
            if ins & 0x40 and mode:             # LMS
                mem = dlb[i + 1] | dlb[i + 2] << 8
                i += 3
            else:
                i += 1
            if mode == 0:
                continue
            w = width + (8 if ins & 0x10 and width < 48 else 0)
            if mode in (2, 3, 4, 5, 6, 7):
                if graphics:
                    rows.append(f"[graphics: {graphics} lines]")
                    graphics = 0
                n = w if mode < 6 else w // 2
                bs = line(mem, n)
                mem += n
                if mode < 6:
                    rows.append("".join(atascii(internal_to_atascii(b)) for b in bs).rstrip())
                else:
                    rows.append("".join(atascii(internal_to_atascii(b & 0x3F)) for b in bs).rstrip())
            else:
                per = {8: w // 4, 9: w // 4, 10: w // 2, 11: w // 2, 12: w // 2}.get(mode, w)
                mem += per
                graphics += 1
        if graphics:
            rows.append(f"[graphics: {graphics} lines]")
        while rows and not rows[-1]:
            rows.pop()
        return "\n".join(rows) if rows else "(no text lines)"

    def t_screenshot(self, path=None):
        path = os.path.abspath(path) if path else os.path.join(DIR, "screenshot.png")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path):
            os.unlink(path)
        out = self.mon(f"SCREENSHOT {path}")[0]
        if "saved" not in out:
            raise Error(out.strip() or "no screenshot")
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        return [{"type": "image", "data": data, "mimeType": "image/png"},
                {"type": "text", "text": f"saved as {path}"}]

    # ---- input -----------------------------------------------------------------------------------

    def key_entries(self, key, frames=3):
        parts = key.split("+") if len(key) > 1 and not key.endswith("++") else [key]
        if key.endswith("++") and len(key) > 2:
            parts = key[:-2].split("+") + ["+"]
        mods, k = [p.lower() for p in parts[:-1]], parts[-1]
        consol, code = 7, -1
        if k.lower() in CONSOL and len(k) > 1:
            consol = CONSOL[k.lower()]
        elif k.lower() in NAMED and len(k) > 1:
            code = NAMED[k.lower()]
        elif k in CHARS:
            code = CHARS[k]
        else:
            raise Error(f"unknown key {k!r}")
        for m in mods:
            if m in ("ctrl", "control"):
                code |= 0x80
            elif m == "shift":
                code |= 0x40
            elif m in CONSOL:
                consol &= CONSOL[m]
            else:
                raise Error(f"unknown modifier {m!r} (ctrl, shift, start, select, option)")
        return [kitin(code, consol, frames=frames), kitin(frames=3)]

    def run_input(self, entries):
        out = []
        self.off_breakpoint()                           # stopped by one: the input lets it run on from there
        self.fresh = None
        for i in range(0, len(entries), 200):           # the queue holds 256 entries
            st = self.ctl(op="input", entries=entries[i:i + 200])
            out = st
            if st["state"] == "stopped":
                break
        return out

    def t_press_key(self, key, frames=3):
        st = self.run_input(self.key_entries(key, max(1, min(int(frames), 500))))
        return f"pressed {key}" + (" - stopped: " + json.dumps(self.report(st)) if st["state"] == "stopped" else "")

    def t_type_text(self, text):
        entries = []
        for c in text:
            entries += self.key_entries(c)
        st = self.run_input(entries)
        return f"typed {len(text)} characters" + (" - stopped: " + json.dumps(self.report(st)) if st["state"] == "stopped" else "")

    def t_joystick(self, direction="none", fire=False, frames=10, port=0):
        bits = 0
        for d in direction.lower().replace(" ", "").split("+"):
            if d in ("", "none", "centre", "center"):
                continue
            if d not in STICK:
                raise Error(f"unknown direction {d!r} (up down left right, e.g. up+left)")
            bits |= STICK[d]
        stick = 0x0F & ~bits
        port0 = (0xF0 | stick) if int(port) == 0 else ((stick << 4) | 0x0F)
        trig0 = 0 if fire and int(port) == 0 else 1
        entry = f"KITIN FFFF 7 {port0:X} FF {trig0:X} {0 if fire and int(port) == 1 else 1:X} {max(1, min(int(frames), 3000)):X}"
        st = self.run_input([entry, kitin(frames=2)])
        return f"joystick {port}: {direction}{' + fire' if fire else ''} for {frames} frames"

    def t_run_frames(self, frames=50):
        n = max(1, min(int(frames), 30000))
        st = self.run_input([f"KITIN {NONE} {min(n, 0xFFFF):X}"])
        return json.dumps(self.report(st))

    # ---- breakpoints and execution -------------------------------------------------------------

    def apply_bps(self):
        cmds = ["B C"]
        for k, b in enumerate(self.bps):
            cmds.append("B " + ("OR " if k else "") + " ".join(b["conds"]))
        out = self.mon(*cmds)
        bad = [o for o in out[1:] if "added" not in o]
        return bad

    def t_breakpoint(self, action="list", addr=None, watch=None, condition=None, index=None):
        if action == "list":
            if not self.bps:
                return "no breakpoints"
            return "\n".join(f"{b['id']}: {b['what']}  ({' '.join(b['conds'])})" for b in self.bps) + \
                "\n\nthe monitor's table:\n" + self.mon("B")[0].strip()
        if action == "clear":
            self.bps = []
            self.mon("B C")
            return "no breakpoints"
        if action == "remove":
            n = len(self.bps)
            self.bps = [b for b in self.bps if b["id"] != index]
            if len(self.bps) == n:
                raise Error(f"no breakpoint {index}")
            self.apply_bps()
            return self.t_breakpoint("list")
        if action != "add":
            raise Error("action: add, remove, clear or list")
        conds, what = [], []
        if addr is not None:
            a = self.addr(addr)
            conds.append(f"PC={a:04X}")
            what.append(f"PC=${a:04X}" + (f" ({self.label(a)})" if self.label(a) else ""))
        if watch:
            kind, _, w = watch.partition(":") if ":" in watch else ("access", "", watch)
            kind = kind.upper()
            if kind not in ("READ", "WRITE", "ACCESS"):
                raise Error("watch: read:ADDR, write:ADDR or access:ADDR")
            a = self.addr(w)
            conds.append(f"{kind}={a:04X}")
            what.append(f"{kind.lower()} ${a:04X}" + (f" ({self.label(a)})" if self.label(a) else ""))
        if condition:
            conds += condition.upper().split()
            what.append(condition)
        if not conds:
            raise Error("add needs addr, watch and/or condition")
        self.bps.append({"id": self.next_id, "conds": conds, "what": " and ".join(what)})
        self.next_id += 1
        bad = self.apply_bps()
        if bad:
            self.bps.pop()
            self.apply_bps()
            raise Error("the monitor refused it: " + bad[0].strip())
        return self.t_breakpoint("list")

    def pc(self, st):
        m = re.search(r"PC=(\w{4})", st.get("where", ""))
        return m.group(1).upper() if st["state"] == "stopped" and m else None

    def watching(self):
        """is there a breakpoint that looks at more than the PC (write:, read:, A=3)?"""
        return any(not c.startswith("PC=") for b in self.bps for c in b["conds"])

    def without_table(self, cmd):
        self.mon("B OFF")
        st = self.ctl(op="resume", cmd=cmd, wait=5)
        self.mon("B ON")
        return st

    def off_breakpoint(self, cmd="G"):
        """stopped by a breakpoint: execute that instruction with the table off, else CONT, O and R would stop
        there again at once (the monitor stops before the instruction, before the write of a write: too). Where a
        step or a pause has led to, a write: has not reported yet: it does. cmd O: a JSR there as one step (R
        would only come back from that JSR)"""
        pc = self.pc(self.ctl(op="status"))
        if not pc or not self.bps:
            return None
        if not self.at_breakpoint() and not (self.watching() and self.fresh != pc):
            return None
        return self.without_table(cmd)

    def t_wait_for_stop(self, timeout_ms=5000):
        st = self.ctl(op="wait_stop", timeout=max(0, min(int(timeout_ms), 120000)))
        return json.dumps(self.report(st), indent=1)

    def t_continue(self):
        st = self.off_breakpoint()
        self.fresh = None
        if st and st["state"] != "stopped":
            return json.dumps(self.report(st))
        return json.dumps(self.report(self.ctl(op="resume", cmd="CONT", wait=0.3)))

    def t_pause(self):
        ran = self.ctl(op="status")["state"] != "stopped"
        st = self.ctl(op="pause")
        if ran:
            self.fresh = self.pc(st)
        return json.dumps(self.report(st), indent=1)

    def at_breakpoint(self):
        pc = self.pc(self.ctl(op="status"))
        return pc is not None and any(f"PC={pc}" in b["conds"] for b in self.bps)

    def t_step(self, count=1, mode="into"):
        cmd = {"into": "G", "over": "O", "out": "R"}.get(mode)
        if cmd is None:
            raise Error("mode: into, over or out")
        st = None
        for _ in range(max(1, min(int(count), 1000))):
            if mode == "over":
                # atari800's O waits behind a branch too: a taken one never comes there. So O for a JSR only
                jsr = re.search(r"PC=\w{4}: 20 ", self.ctl(op="status").get("where", ""))
                cmd = "O" if jsr else "G"
            # one instruction, without a write: stopping before it; over: without stopping here again
            if (cmd == "G" and self.watching()) or (mode == "over" and self.at_breakpoint()):
                st = self.without_table(cmd)
                if st["state"] != "stopped":
                    break
                continue
            if cmd == "R":
                first = self.off_breakpoint("O")
                if first and first["state"] != "stopped":
                    return json.dumps(self.report(first), indent=1)
            st = self.ctl(op="resume", cmd=cmd, wait=5)
            if st["state"] != "stopped":
                break
        self.fresh = self.pc(st) if cmd == "G" else None     # over and out can end at a breakpoint on the way
        return json.dumps(self.report(st), indent=1)

    def t_set_register(self, name, value):
        n = str(name).strip().upper()
        if n not in REGISTERS:
            raise Error(f"registers: {', '.join(REGISTERS)}")
        if self.ctl(op="status")["state"] != "stopped":
            raise Error("the Atari is running: pause first, or set a breakpoint")
        v, top = self.addr(value), 0xFFFF if n == "PC" else 1 if n in FLAGS else 0xFF
        if v > top:
            raise Error(f"{n} takes ${top:X} at most")
        out = self.mon(f"SET{n} {v:X}", "SHOW")[0]              # SHOW: where it stands now
        if "nvalid" in out:
            raise Error("the monitor refused it: " + out.strip())
        if n == "PC":
            self.fresh = f"{v:04X}"
        return self.t_registers()

    def t_chips(self):
        st = self.ctl(op="status")["state"]
        return json.dumps({"state": st, "chips": xl_chips.describe(self.mon(*(c[0] for c in xl_chips.CHIPS)))}, indent=1)

    def t_history(self):
        return self.mon("H")[0].strip()

    def t_start_program(self, labels=None, break_at="main", timeout_ms=20000):
        """atari800 again (and FujiNet-PC), stopped at power-on; labels; run to break_at"""
        self.ctl(op="restart", stopped=True)
        notes = ["atari800 restarted, stopped at power-on before the program loads"]
        lf = labels or self.label_file
        if lf:
            notes.append(self.t_load_labels(lf))
        if self.bps:
            self.apply_bps()
        if break_at and break_at != "start":
            a = self.addr(break_at)
            self.bps.append({"id": 0, "conds": [f"PC={a:04X}"], "what": "start_program"})
            self.apply_bps()
            st = self.ctl(op="resume", cmd="CONT", wait=timeout_ms / 1000)
            self.bps = [b for b in self.bps if b["id"] != 0]
            self.apply_bps()
            if st["state"] != "stopped":
                notes.append(f"{break_at} was not reached within {timeout_ms} ms (the Atari runs)")
        else:
            st = self.ctl(op="status")
        out = self.report(st)
        out["notes"] = notes
        return json.dumps(out, indent=1)

    def state_file(self, path):
        if path and not os.path.isabs(path):
            raise Error("path: a full path, please")
        return path or os.path.join(KIT, "build", "mcp", "freeze.a8s")

    def t_freeze(self, path=None):
        """atari800's own state file. The monitor takes no blanks in a name: written beside it, then moved"""
        path, tmp = self.state_file(path), "build/mcp/state.tmp"
        full = os.path.join(KIT, tmp)
        if not os.path.isdir(os.path.dirname(path)):
            raise Error(f"the folder {os.path.dirname(path)} does not exist")
        if os.path.exists(full):
            os.unlink(full)
        out = self.mon(f"SAVESTATE {tmp}")[0]
        if ": OK" not in out or not os.path.exists(full):
            raise Error("atari800 could not save its state: " + out.strip()[-200:])
        shutil.move(full, path)
        return json.dumps(dict(self.report(self.ctl(op="status")), saved=path, bytes=os.path.getsize(path)))

    def t_restore(self, path=None):
        path, tmp = self.state_file(path), "build/mcp/state.tmp"
        try:                                # looked at first: a bad file would leave half a machine
            with gzip.open(path, "rb") as f:
                good = f.read(8) == b"ATARI800"
                while f.read(1 << 16):
                    pass
        except FileNotFoundError:
            raise Error(f"{path} does not exist: freeze first")
        except (OSError, EOFError, zlib.error):
            good = False
        if not good:
            raise Error(f"{path} is no whole state file of atari800")
        shutil.copyfile(path, os.path.join(KIT, tmp))
        out = self.mon(f"LOADSTATE {tmp}", "SHOW")[0]       # SHOW: where it stands now
        self.fresh = self.pc(self.ctl(op="status"))
        os.unlink(os.path.join(KIT, tmp))
        if ": OK" not in out:
            raise Error("atari800 could not read it: " + out.strip()[-200:])
        return json.dumps(dict(self.report(self.ctl(op="status")), restored=path))

    def t_monitor(self, command):
        if command.split() and command.split()[0].upper() in ("CONT", "G", "O", "R", "QUIT", "EXIT",
                                                               "COLDSTART", "WARMSTART"):
            raise Error("use continue / step / quit / start_program for that")
        if command.strip().upper().startswith("B"):
            raise Error("use the breakpoint tool: it keeps the table (entries are joined with OR)")
        return self.mon(command)[0].strip() or "(no output)"

    def t_quit(self):
        self.ctl(op="quit")
        self.f = None
        return "atari800 is closing"


FLAGS = ("N", "V", "D", "I", "Z", "C")
REGISTERS = ("PC", "A", "X", "Y", "S") + FLAGS
ADDR = {"type": "string", "description": "$2000, 0x2000, 2000h, #8192 or a label (main)"}
TOOLS = [
    ("status", "State (running or stopped at ...), registers when stopped, breakpoints, labels.", {}),
    ("screen_text", "The screen's text lines, read from the Atari's memory through ANTIC's display "
     "list (text modes 0-2 and 12/13; graphics lines are summarised). Inverse video is not shown.", {}),
    ("screenshot", "A PNG of the screen (the last frame).",
     {"path": {"type": "string", "description": "where to save it"}}),
    ("type_text", "Type text (Shift for upper case and symbols; \\n = RETURN).", {"text": {"type": "string"}}, ["text"]),
    ("press_key", "Press a key: a character, a name (return space esc tab backspace delete help up "
     "down left right clear insert caps atari break), a console key (start select option) or "
     "combinations with + (ctrl+c, shift+delete, option+start).",
     {"key": {"type": "string"}, "frames": {"type": "integer", "description": "how long (3)"}}, ["key"]),
    ("joystick", "Move a joystick (direction up/down/left/right/up+left/none) and/or press fire.",
     {"direction": {"type": "string"}, "fire": {"type": "boolean"},
      "frames": {"type": "integer", "description": "how long (10)"}, "port": {"type": "integer", "description": "0 or 1"}}),
    ("run_frames", "Let the Atari run exactly N frames (50 = 1 s PAL).", {"frames": {"type": "integer"}}),
    ("registers", "A X Y S P PC and the next instruction.", {}),
    ("set_register", "Set a register or a flag (0 or 1) while stopped. With PC the program goes on somewhere else, e.g. behind "
     "an instruction to skip it once.",
     {"name": {"type": "string", "enum": list(REGISTERS)}, "value": ADDR}, ["name", "value"]),
    ("chips", "What the program has written into ANTIC, GTIA, POKEY and PIA, with its meaning (JSON). Most of these registers "
     "cannot be read back through read_memory: their addresses answer with something else.", {}),
    ("read_memory", "A hex dump.", {"addr": ADDR, "length": {"type": "integer", "description": "bytes (64)"}}, ["addr"]),
    ("write_memory", "Write bytes.", {"addr": ADDR, "data": {"type": "string", "description": "hex, e.g. 'a9 00'"}}, ["addr", "data"]),
    ("disassemble", "Disassemble from an address (default PC), with OS and program labels.",
     {"addr": ADDR, "count": {"type": "integer", "description": "instructions (16)"}}),
    ("breakpoint", "Breakpoints: add with addr (execution), watch ('read:ADDR', 'write:ADDR', "
     "'access:ADDR') and/or condition (the monitor's syntax, hex, joined by AND: 'A=3', 'X<>0', "
     "'MEM:2FC=FF', 'SETC'); remove by index; clear; list.",
     {"action": {"type": "string", "enum": ["add", "remove", "clear", "list"]}, "addr": ADDR,
      "watch": {"type": "string"}, "condition": {"type": "string"}, "index": {"type": "integer"}}, ["action"]),
    ("wait_for_stop", "Wait until a breakpoint stops the Atari.", {"timeout_ms": {"type": "integer"}}),
    ("continue", "Let the stopped Atari run on.", {}),
    ("pause", "Stop the Atari (at the end of the frame).", {}),
    ("step", "Execute instructions while stopped: into (one instruction), over (a JSR as one), "
     "out (until the RTS of this subroutine).",
     {"count": {"type": "integer"}, "mode": {"type": "string", "enum": ["into", "over", "out"]}}),
    ("history", "The last 64 executed instructions.", {}),
    ("load_labels", "Labels for disassembly, breakpoints and addresses: a ca65/ld65 label file "
     "(cl65 -Ln NAME.lbl; the kit's make writes build/NAME.lbl).", {"path": {"type": "string"}}, ["path"]),
    ("start_program", "Restart atari800 (and FujiNet-PC) with the program of make mcp, stopped at "
     "power-on; load labels; run to break_at (default main; 'start' = stay at power-on).",
     {"labels": {"type": "string"}, "break_at": {"type": "string"}, "timeout_ms": {"type": "integer"}}),
    ("freeze", "Save the whole Atari in a file: memory, registers, chips, the picture's position. It stays running or "
               "stopped as it was. Not in it: what is on the disks, and the FujiNet's connections.",
     {"path": {"type": "string", "description": "full path (default: the kit's build/mcp/freeze.a8s)"}}),
    ("restore", "Bring back what freeze saved, also in an atari800 started later. Breakpoints stay as they are now.",
     {"path": {"type": "string"}}),
    ("monitor", "Any other command of atari800's monitor (e.g. 'DLIST', 'ANTIC', 'GTIA', 'POKEY', "
     "'PIA', 'STACK', 'JUMPS', 'SSTR 2000 3FFF HELLO').", {"command": {"type": "string"}}, ["command"]),
    ("quit", "Close atari800.", {}),
]


def tool_list():
    out = []
    for t in TOOLS:
        schema = {"type": "object", "properties": t[2]}
        if len(t) > 3:
            schema["required"] = t[3]
        out.append({"name": t[0], "description": t[1], "inputSchema": schema})
    return out


def main():
    s = Session()
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid, method = msg.get("id"), msg.get("method")
        if mid is None:
            continue
        if method == "initialize":
            res = {"protocolVersion": msg.get("params", {}).get("protocolVersion", PROTO),
                   "capabilities": {"tools": {}},
                   "serverInfo": {"name": "atari-xl", "version": "0.1"},
                   "instructions": "Atari XL in atari800 with FujiNet-PC. Start it first: make mcp "
                                   "[XEX=...] in the kit."}
        elif method == "tools/list":
            res = {"tools": tool_list()}
        elif method == "tools/call":
            p = msg.get("params", {})
            fn = getattr(s, "t_" + p.get("name", ""), None)
            try:
                if fn is None:
                    raise Error(f"unknown tool {p.get('name')}")
                r = fn(**(p.get("arguments") or {}))
                res = {"content": r if isinstance(r, list) else [{"type": "text", "text": r}]}
            except Error as e:
                res = {"content": [{"type": "text", "text": str(e)}], "isError": True}
            except Exception as e:          # a tool must not end the server
                res = {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
        elif method == "ping":
            res = {}
        else:
            print(json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": method}}), flush=True)
            continue
        print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}), flush=True)


if __name__ == "__main__":
    main()
