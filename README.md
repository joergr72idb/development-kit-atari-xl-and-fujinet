# Development Kit for Atari XL and FujiNet

> **Made with AI:** most of this project was built together with Claude, Anthropic's AI assistant:
> much of the code, the documentation and the texts. The idea, the testing and the decisions about
> what goes in are mine. If you'd rather not spend your time on AI-assisted work, that's completely
> fine - thanks for stopping by!

A self-contained toolchain for macOS and Linux for writing Atari 8-bit XL/XE programs that use the FujiNet,
and testing them in an emulator with an emulated FujiNet. Everything is built into `opt/` inside
this folder; nothing is installed system-wide except a few Homebrew or apt packages.

**Vibe coded:** this kit - the setup scripts, Makefiles, tools, samples and docs - was generated with
[Claude Code](https://claude.com/claude-code), Anthropic's AI coding assistant, from prompts; every commit
carries a `Co-Authored-By: Claude` line. The tools it builds are other people's work (see below).

| Tool | Version | What it is |
|---|---|---|
| [cc65](https://github.com/cc65/cc65) | V2.19 (git `eebf54af5`) | C compiler (`cl65`) and the **ca65** assembler |
| [fujinet-lib](https://github.com/FujiNetWIFI/fujinet-lib) | 5.1.0 | C library for the FujiNet (network, SD card, clock, …) |
| [FastBasic](https://github.com/dmsc/fastbasic) | 4.8.1 | Modern structured BASIC, cross-compiled to `.xex` |
| [atari800](https://github.com/atari800/atari800) | master 98cc2dc (after 7.2.1) | Emulator with NetSIO (needed to talk to FujiNet-PC); the master commit adds `-record-video`, used by `make shot`. With the kit's patch for `make mcp` (see below) |
| [FujiNet-PC](https://github.com/FujiNetWIFI/fujinet-firmware) | 1.6.1 | The FujiNet firmware as a Mac/Linux program |

```
cl65 / fastbasic ──► build/*.xex ──► atari800 -netsio ── UDP 9997 ──► FujiNet-PC
                                                          SD card: opt/fujinet-pc/SD
                                                          web UI:  http://127.0.0.1:8000
```

## Setup

```sh
tools/setup-macos.sh           # macOS: Homebrew packages + builds everything missing into opt/
tools/setup-linux.sh           # Linux (Debian/Ubuntu): checks the apt packages, then the same
tools/setup-linux.sh atari800  # rebuild single parts: cc65 fujinet-lib atari800 fastbasic fujinet-pc
```

Linux needs these packages first (`setup-linux.sh` lists the missing ones and stops):
`sudo apt install build-essential git autoconf automake cmake pkg-config libsdl2-dev libmbedtls-dev python3-venv libssl-dev unzip curl`

Versions are pinned at the top of both setup scripts (keep them in step). Build logs go to `build/logs/`.

## Windows (WSL2)

On Windows the kit runs inside **WSL2** (a real Linux within Windows) with the Linux setup above.
Tested in December 2026 (Windows 11 Insider): the setup ran through. Not tested yet: `make run` with
the emulator's window and sound - reports are welcome (GitHub issues).

1. In PowerShell as administrator: `wsl --install -d Ubuntu-26.04` (the kit is tested on Ubuntu
   26.04; older releases lack some packages), restart, create the Linux user.
2. In the Ubuntu window: clone the kit into the Linux home (`~/`), **not** under `/mnt/c/...` -
   that is slow and its file permissions break the build. Then follow the Linux steps above.
3. Emulator windows and sound come through WSLg (Windows 11, or Windows 10 with a current WSL:
   `wsl --update`). `make shot` needs no window.
4. Network: emulator, FujiNet-PC and internet work as on Linux. Connections *into* WSL from other
   machines on the LAN (e.g. a real computer to a server running in WSL) need mirrored networking -
   `%UserProfile%\.wslconfig`:
   ```
   [wsl2]
   networkingMode=mirrored
   ```
   then `wsl --shutdown`, and allow the port in the Windows firewall.

`tools/setup-linux.sh` recognizes WSL and prints these hints (it stops when the kit is under `/mnt/`).

## Use

```sh
make                           # builds the samples: build/hello-c.xex, hello-asm.xex, hello-fb.xex, demo.xex
make run                       # FujiNet-PC + atari800 with the C sample
make run XEX=build/hello-fb.xex
make run JOY=1                 # with joystick 0 on the cursor keys, fire = Space
make stop                      # stops this kit's FujiNet-PC
make ports                     # can make shot start? names the program that holds its ports
make shot                      # headless run, no window: build/shot.png + build/shot.txt (needs ffmpeg)
make shot XEX=my.xex FRAMES=900 KEYS='wait 300; type Hello; key RETURN; joy up+fire 20'
make mcp                       # FujiNet-PC + atari800 for an AI agent (see "Debugging with an AI agent")
make shot PROGRAM=/path/to/my.xex   # PROGRAM= = XEX=, the name all kits share
```

`PROGRAM=file` names the program for `run`, `shot` and `mcp` the same way in every kit (the Atari, C64 and CPC kits so far), for scripts and tools that drive several kits; here it is the same as `XEX=` (if both are given, `XEX=` wins). Use an absolute path when the
program is not in the kit folder (`make -C` changes into the kit first).

A disk image (`.atr`, `.xfd`, `.atx`) as `PROGRAM` boots from atari800's own drive 1, without the FujiNet (which would answer as
drive 1 too); allow about 20 seconds. `make shot` and `make mcp` boot a copy (`build/disk.atr`), so a game that saves never
writes to your original; `make run` uses the image itself.

`make check` tells whether the kit is ready: every tool, ROM and system program the targets need,
as `ok`, `MISSING` (with the command that fixes it) or `optional`. It fails (make exits non-zero) when
something required is missing, so scripts and tools can test a kit before they use it.

`make versions` lists what the kit has really built on this computer, one `name: version` line
per part: the kit's own commit, every source checkout in `src/` with its tag or commit
(`(patched)` where the kit applies a patch), versions in download names, tools from the system's
packages. The setup builds pinned versions only; paste this list into a bug report.

Tags (`v1.0`, `v1.1`, ...) mark tested sets: the kit with exactly the tool versions its setup
pins, checked with `make check` and a shot. `git checkout v1.0` gives the kit as it was tested;
the tag's message lists the versions (`git show v1.0`). `main` may be newer and not tested yet.

`SHOT_MS=ms` sets how long `make shot` runs, in milliseconds, the same way in every kit (for scripts
and tools that drive several kits). Here it becomes frames from power-on: 50 per second; the run is that long in total. Each kit keeps its own
starting point, and `KEYS` keep their own syntax and units.

`make shot` is for checking a program without watching it (scripts, AI assistants): atari800 runs
without a window for `FRAMES` frames (default 600 = 12 s PAL), presses the keys in `KEYS` at their
frames, records the screen and saves the last frame as `build/shot.png` and the text screen as plain text
as `build/shot.txt`. What reached FujiNet-PC is
in `build/logs/fujinet.log` (`grep -a 'Fuji cmd'`). It restarts this kit's FujiNet-PC first (a new
atari800 never links to one that is already running) and stops it at the end.

`build/shot.txt` comes from the memory at the end of the run (the kit's atari800 writes it, then
`tools/xltext.py` follows the display list): one line per text line (GRAPHICS 0, 1, 2 and the
4-colour text modes), in screen order, also with the program's own display list; bitmap lines are
left out. Characters are read by their code, so a program with its own font gives the standard
characters at those codes. Plain ASCII as in the other kits: inverse characters as normal ones,
graphics characters as `#`.

`KEYS` (`tools/keyscript.py`): commands separated by `;`, one after another from power-on -
`wait N` (frames; `wait Nms`: milliseconds), `type TEXT` (`\n` = RETURN), `key NAME [N]` (RETURN SPACE
ESC TAB BACKSPACE UP DOWN LEFT RIGHT HELP BREAK CAPS, a character, `CTRL-x`, `SHIFT-x`, START SELECT
OPTION), `joy DIR [N]` / `joy1 DIR [N]` (up, down, left, right, upleft, ..., with `+fire`, or `fire`);
`N` in frames or as `Nms`. `wait`, `type`, `key` and `joy` are the key script core: they mean the same
in every kit (`wait 500ms` is half a second everywhere). It becomes an atari800 input playback
file (`-playback`), so the timing counts emulated frames (50 a second), not wall-clock seconds. `ffmpeg` comes from apt or
Homebrew (`sudo apt install ffmpeg` / `brew install ffmpeg`).

Samples in `samples/`:
- `hello.c` – C with fujinet-lib: asks the FujiNet for its version and IP address.
- `hello.s` – ca65 assembler: prints a line through CIO.
- `hello.bas` – FastBasic.
- `demo.c` + `demo.s` – a small demoscene-style screen: rainbow logo, raster bars (display list
  interrupts), fine scroller (HSCROL), a 4-voice POKEY tune in the vertical blank, and the current
  temperature in Celle fetched through FujiNet (N:HTTPS + JSON). C does the network part and the
  texts, assembler everything that moves. `demo.cfg` is cc65's atari.cfg with aligned DATA and BSS
  (display list and screen memory must not cross 1 KB / 4 KB boundaries). `make run XEX=build/demo.xex`;
  `make shot` records the sound too (`build/shot.avi` has an audio track).

  ![The demo in atari800: rainbow logo with the temperature, raster bars, info panel, scroller](docs/demo.png)

  The demo was generated by an AI assistant (Claude Code) from this one prompt - no code was written by
  hand; the assistant built and checked it in the kit's headless loop (`make shot`: screenshots, frames
  from the video, the music's audio track) and fixed what it found there (the aligned linker config):

  > Can we make a proof of concept? Could you please build a small demo on the Atari XL that plays a
  > little tune and has a scrolltext? It shows the actual temperature in Celle and mentions the
  > toolchain and my repos on GitHub. It should have a layout like demos from the demoscene. Please use
  > the new loop function for developing. You can build it as a sample in the toolchain for Atari.

`opt/fastbasic/fastbasic.atr` is the FastBasic IDE for the Atari itself (boot it as a disk).

## Debugging with an AI agent (MCP)

`tools/xl_mcp.py` is an [MCP](https://modelcontextprotocol.io) server (stdio, Python standard
library only) that lets an AI agent such as Claude Code drive the emulated Atari and debug a
program in it. `make mcp` starts FujiNet-PC and atari800 (like `make run`) through
`tools/xl_ctl.py`, which holds atari800's monitor on a pipe and offers it on a control socket
(`build/mcp/ctl.sock`, owner-only).

```sh
make mcp                              # the C sample in a window
make mcp XEX=build/demo.xex           # another program
make mcp MCP_HIDDEN=1                 # no window; MCP_STOPPED=1: stopped at power-on
```

The kit's `.mcp.json` registers the server as `atari-xl` for Claude Code started in this folder
(it asks once whether to use it). `make mcp` has to be running before the agent uses the tools.

| Tools | |
|---|---|
| `screen_text`, `screenshot`, `type_text`, `press_key`, `joystick`, `run_frames`, `quit` | the Atari as a user sees it. `screen_text` reads the text lines from memory through ANTIC's display list; keys with Shift/Control, START/SELECT/OPTION, both joysticks with fire; `run_frames` counts emulated frames |
| `chips`, `set_register` | what the program has written into ANTIC, GTIA, POKEY and PIA, with its meaning (most of these registers cannot be read back); another value in a register, a flag or the program counter, while stopped |
| `registers`, `read_memory`, `write_memory`, `disassemble`, `history` | addresses as `$2000`, `0x2000`, `#8192` or a label (`main` = cc65's `_main`); the disassembly with OS names (`CH`, `DDEVIC`) and the program's labels; `history` = the last 64 instructions |
| `freeze`, `restore` | the whole Atari into a file and back (atari800's own state file), running or stopped, also in an atari800 started later; not in it: what is on the disks, and the FujiNet's connections |
| `breakpoint`, `wait_for_stop`, `continue`, `pause`, `step` | execute (`addr`), memory read/write (`watch`: `write:$2FC`) and register conditions (`A=3`); `step` into / over (a JSR as one) / out (to the RTS) |
| `start_program`, `load_labels` | restart atari800 (and FujiNet-PC) stopped at power-on, load labels, run to `main` |
| `monitor` | any other command of atari800's monitor (`DLIST`, `ANTIC`, `POKEY`, `STACK`, ...) |

Labels: ld65's label file, `cl65 ... -Ln NAME.lbl` (the kit's samples: `build/NAME.lbl`).
fujinet-lib comes without debug information, so its functions have no labels - but every FujiNet
command goes through the OS's SIOV ($E459), with the command block at $0300.

A session with the C sample (tested 2026-12-09 on Debian 13, with and without a window):

| Tool call | Answer |
|---|---|
| `start_program` labels=`build/hello-c.lbl` | stopped at `_main` ($206F) after 5 s, 251 labels |
| `breakpoint` add `$E459`, `continue` | stopped at SIOV |
| `read_memory` `$300` | `70 01 e8 40 fe 2d ... 8c 00`: FujiNet ($70), GET ADAPTER CONFIG ($E8), 140 bytes to `_ac` ($2DFE) |
| `history` | how fujinet-lib filled the command block (`STA $0300 ;DDEVIC`, ...) |
| `breakpoint` clear, `continue`, `run_frames` 50, `screen_text` | `FujiNet v1.6.1`, the host name, `IP: 127.0.0.1`, `Press a key.` |
| `type_text` `Hi! a@b.c (x+y)=1; "ok"?`, `joystick` up+left fire, `press_key` start (to a key test program) | exactly these keys, stick and console key |
| `breakpoint` watch=`write:$2FC`, `press_key` z | stopped in the OS keyboard interrupt: `STX $02FC ;CH` with the key code |

When the agent's connection ends, the breakpoints are removed and a stopped Atari runs on.

### The atari800 patch (`tools/atari800-kit.patch`)

The setup scripts apply it and build atari800 with `--enable-monitorbreakpoints` (the monitor's
breakpoint table: several breakpoints, memory watchpoints, conditions). The patch adds:

- monitor commands `KITIN` (keys, console keys, joysticks and triggers for a number of frames,
  queued; taken like `-playback` input) and `SCREENSHOT file` (the last frame as PNG) - atari800
  has no way to take input or screenshots from outside without a window;
- the monitor prompt is flushed, so a program reading it through a pipe sees it;
- `ATARI800_KIT_STOPPED` in the environment: the monitor is entered before the first frame, so
  breakpoints can be set before the program runs.

Without `KITIN` input queued and without the variable, atari800 behaves as before (`make run`,
`make shot` unchanged).

## The same demo on four machines

The kits for the Atari XL, the C64, the CPC and the Apple II each have this demo as a sample: the same
tune and the temperature in Celle, fetched live over the network - each made with its own machine's means.

| [Atari XL + FujiNet](https://github.com/joergr72idb/development-kit-atari-xl-and-fujinet) | [C64 + FujiNet](https://github.com/joergr72idb/development-kit-c64-and-fujinet) |
|:---:|:---:|
| ![The demo on the Atari XL](docs/demos/atari.png) | ![The demo on the C64](docs/demos/c64.png) |
| display list interrupts, fine scrolling with HSCROL, POKEY | letters as holes in characters with a rainbow behind them, $D016, SID |
| **[CPC + M4](https://github.com/joergr72idb/development-kit-cpc-and-m4)** | **[Apple II + FujiNet](https://github.com/joergr72idb/development-kit-apple2-and-fujinet)** |
| ![The demo on the CPC](docs/demos/cpc.png) | ![The demo on the Apple II](docs/demos/apple2.png) |
| Gate Array colours on every scan line, counted to the microsecond, AY | lo-res drawn again every frame into the hidden page, Mockingboard |

## Notes

- Compile with `-t atari`, not `-t atarixl`: fujinet-lib calls the OS SIO vector, which the
  atarixl runtime switches out (the call hangs).
- Start FujiNet-PC before the emulator (`make run` does that). Each emulated power-on reboots
  FujiNet-PC; `tools/run-fujinet` restarts it automatically.
- **Ports:** web UI `127.0.0.1:8000`, NetSIO UDP 9997 (`WEB_PORT` / `NETSIO_PORT` in the Makefile).
  The C64 kit uses 8001 and TCP 1541, so both kits run side by side. Another FujiNet-PC + atari800
  on the same ports (e.g. the [Berlin Blues BBS](https://github.com/joergr72idb/atari-fujinet-berlin-blues-bbs)'s own instance: 8000 + 9997)
  would mix with this one: its FujiNet-PC joins our atari800 or ours joins its Atari. `make run`
  therefore checks the ports first (`tools/check-ports`) and stops with the reason; then use other
  ports: `make run NETSIO_PORT=9996 WEB_PORT=8002`. Tested next to the running BBS (2026-11-15):
  the plain `make run` refused, the one with the other ports ran side by side with it, and the BBS
  went on undisturbed.
- The web UI has no login; it listens on 127.0.0.1 only, so it isn't reachable from the network.
- **ROMs:** `atari800.cfg` uses the original Atari ROMs from `rom/` (not in git, copyrighted):
  `REV02.ROM` = 800XL OS rev. 2 (default), plus 400/800 rev. A PAL/B NTSC, 1200XL rev. 10,
  600XL rev. 1, 800XE rev. 3, XEGS rev. 4 and BASIC A/B/C (CRC-32 list: `rom/OSROMS.TXT`).
  Without `rom/REV02.ROM`, `make run` and `make shot` start atari800 with its built-in AltirraOS
  (`-xl-rev altirra`) - atari800 doesn't fall back by itself, the screen just stays black. atari800 is built with
  `--disable-download`, so it never fetches ROMs from the internet on its own.

## Using the kit from other projects

```make
DEV      ?= ../development-kit-atari-xl-and-fujinet
CL65     := $(DEV)/opt/cc65/bin/cl65
FNLIB    := $(DEV)/opt/fujinet-lib
ATARI800 := $(DEV)/opt/atari800/bin/atari800
export CC65_HOME := $(DEV)/opt/cc65/share/cc65
```

The folder layout under `opt/` matches the `atari-dev` folder the [Berlin Blues BBS](https://github.com/joergr72idb/atari-fujinet-berlin-blues-bbs) expects
(`make DEV=../development-kit-atari-xl-and-fujinet`).

## A new project: `make new`

```sh
make new DIR=../my-game              # NAME=mygame for the program (default: the folder's name)
cd ../my-game/platforms/atari-xl && make run
```

writes a small C project that builds, runs and shoots at once:

- `my-game/core/` - the program (`main.c`: says hello, counts keys until RETURN) and
  `retro_platform.h`, the calls it may use: `rp_init`, `rp_clear`, `rp_print`, `rp_text`
  (text at a fixed place), `rp_clock` (a clock, `RP_HZ` counts a second), `rp_key`, `rp_wait_key`,
  `rp_stick` and `rp_fire` (joystick: port 1), `rp_exit`,
  and for games `rp_colour` (six colours), `rp_shape` (own characters) and `rp_tone` (sound).
  Here: own characters in four colours with double-width pixels, other text white, sound: POKEY.
  The rules for portable C on all the kits' compilers are in that file.
- `my-game/platforms/atari-xl/` - this machine's layer (`platform.c`, `platform.h`) and a `Makefile` with
  `make`, `make run`, `make shot`, `make disk`, `make clean` and `make program` (prints the program's path).

**The network** is there when a C file in `core/` says `#include "rp_net.h"`: `rp_net_get(host, path, answer, size)` fetches a
text from a web server; `rp_net_open`, `rp_net_send`, `rp_net_read` and `rp_net_close` are one TCP connection for a protocol
of your own. The same calls work on all nine machines; the rules are in `core/rp_net.h`. Without that line the
program stays as small as before. Here it uses fujinet-lib and FujiNet-PC, both from this kit.
Plain HTTP only. The network code is GPL-3, so a program that you pass on with it has to be GPL-3 too.

`core/` is the same in every kit with `make new`. Run `make new DIR=../my-game` in another kit (e.g.
`development-kit-c64-and-fujinet`) and `platforms/c64/` joins the project around the same core; files
already in `core/` are kept (only a `retro_platform.h` from an older kit that you did not change is
brought up to date, because the new machine needs its new calls). The project's Makefiles find the kit in `my-game/devkits/` or next to
the project folder; from anywhere else: `make DEV=/path/to/this/kit`.

The layer scrolls by hand (cc65's console goes back to the top line instead) and `rp_exit` waits
for a key: without a DOS there is nothing to go back to. The cursor keys are CTRL + the arrows.

`make` also writes ld65's label file, `platforms/atari-xl/build/NAME.lbl`: every function and global
variable of the program with its address, static ones too. The Retro Workbench's inspector reads it
(code view, watch list); for an agent on `make mcp`: `load_labels` with that file.

`build/NAME.lines` (since 2026-12-29) says which C line every address of the program belongs to: the Retro Workbench's
inspector shows the line and takes `main.c:24` as a breakpoint. `tools/clines.py` writes it at every build, from ld65's debug file;
the program itself is the same without it.

## Disk images: `make disk`

```sh
make disk PROGRAM=/path/to/game.xex                # -> /path/to/game.atr     # IMAGE=path: somewhere else
```

A bootable single-density `.atr` (90 KB, every drive reads it): MyPicoDos 4.06 in autorun mode loads the one program on it by itself, no DOS, no menu. `dir2atr` from [AtariSIO](https://github.com/HiassofT/AtariSIO) writes it (`tools/setup-linux.sh dir2atr`, part of a full setup). An `.atr` as `PROGRAM` is copied. Tested: atari800 boots `build/hello-c.atr` with its own drive and runs the program.
The Retro Workbench runs it after every good build when the project file says `"disk": true`.

## The kit for tools: `retrokit.json`

`retrokit.json` describes this kit for scripts and tools that drive several kits the same way
(format version 0.1): the machine and its screen, the languages and network library, the setup
script and its parts, the program formats and how a program is given (`PROGRAM=`), the commands
(`make check`, `make`, `make run`, `make shot`, `make mcp`, `make stop`), what a shot writes and how
long it runs (`SHOT_MS=`), the key script commands (with the core `wait Nms`, `type`, `key`, `joy`
that every kit understands), the MCP server and the ports. In a command, `{file}`, `{ms}` and
`{keys}` stand for the values a tool fills in. Every kit of the family has one in its top folder.

## The other kits

The same kind of kit - toolchain, emulator, headless `make shot` and an MCP server for AI agents - for other machines:

| Kit | Built on |
|---|---|
| [Commodore 64 and FujiNet](https://github.com/joergr72idb/development-kit-c64-and-fujinet) | cc65, fujinet-lib, VICE with FujiNet |
| [Amstrad CPC and the M4 board](https://github.com/joergr72idb/development-kit-cpc-and-m4) | SDCC, RASM, CPCSyntaxError with M4 |
| [Apple II and FujiNet](https://github.com/joergr72idb/development-kit-apple2-and-fujinet) | cc65, fujinet-lib, FujiNet Go Apple II |
| [Atari ST and STinG](https://github.com/joergr72idb/development-kit-atari-st-and-sting) | GCC (m68k-atari-mintelf), Hatari, EmuTOS |
| [IBM PC/AT and FujiNet](https://github.com/joergr72idb/development-kit-pc-and-fujinet) | Open Watcom, fujinet-lib, 86Box |
| [Sinclair QL (FujiNet planned)](https://github.com/joergr72idb/development-kit-ql-and-fujinet) | C68, GNU as, sQLux |
| [ZX Spectrum and the Spectranet](https://github.com/joergr72idb/development-kit-zx-spectrum-and-spectranet) | z88dk, Fuse |

## Built on the work of others

This kit is only glue: setup scripts that download and build other people's software at fixed
versions, plus Makefiles and settings that wire it together. Everything that does the real work
comes from these projects - used unmodified. **A warm thank you to all their maintainers and
contributors!**

- [cc65](https://github.com/cc65/cc65) - the C compiler and ca65 assembler
- [fujinet-lib](https://github.com/FujiNetWIFI/fujinet-lib) - the C library for the FujiNet
- [FastBasic](https://github.com/dmsc/fastbasic) by Daniel Serpell - the modern BASIC, cross-compiler and Atari IDE
- [atari800](https://github.com/atari800/atari800) - the emulator, with NetSIO for FujiNet-PC; it brings
  [AltirraOS](https://www.virtualdub.org/altirra.html) by Avery Lee, the free OS used when no original ROMs are present
- [AtariSIO](https://github.com/HiassofT/AtariSIO) by Matthias Reichl - its `dir2atr` and MyPicoDos make the bootable disk images of `make disk` (GPL-2)
- [FujiNet firmware](https://github.com/FujiNetWIFI/fujinet-firmware) - built here as FujiNet-PC, the FujiNet as a Mac/Linux program
- the [FujiNet project](https://fujinet.online) as a whole - the hardware this kit is about

**Underneath:** [Homebrew](https://github.com/Homebrew/brew) or Debian/Ubuntu packages, [SDL](https://github.com/libsdl-org/SDL),
[Mbed TLS](https://github.com/Mbed-TLS/mbedtls), [CMake](https://github.com/Kitware/CMake),
[pkgconf](https://github.com/pkgconf/pkgconf), [GNU Autoconf](https://www.gnu.org/software/autoconf/) and
[Automake](https://www.gnu.org/software/automake/).

## Build your own reference library

The manuals of the time - programmer's references, technical guides, ROM listings, the
datasheets of the chips - are the best source for registers, addresses, timings and ROM or
operating system calls: better than memory, and much better than an AI's guess. This repository
cannot ship them, because most are still under copyright. **Everyone has to build their own
library.** Many Atari 8-bit books and manuals are scanned on the Internet Archive
([archive.org](https://archive.org)); check the rights for each one before you download it.

Keep the PDFs next to the repositories, outside git, for example `../reference/<machine>/`, with a
text version of each (OCR, e.g. `ocrmypdf` and `pdftotext`) so that `grep` finds a register in
seconds. This repository's `CLAUDE.md` tells an AI agent to search that folder before it states a
hardware fact, and to name book and page; without the folder it says so instead of guessing.

## Licence

The kit's own files (scripts, samples, Makefile, tools): MIT, see [LICENSE](LICENSE). Each part it
builds keeps its own licence. `tools/atari800-kit.patch` changes atari800 and is under atari800's licence (GPL-2.0). fujinet-lib is GPL-3.0: keep that in mind when you give away a program linked with it.
