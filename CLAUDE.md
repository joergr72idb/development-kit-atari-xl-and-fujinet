# CLAUDE.md - Development kit for Atari XL and FujiNet

Toolchain only - real programs live in their own project folders and point `DEV` here (see README).

- Everything is built by `tools/setup-macos.sh` / `tools/setup-linux.sh` (keep their pinned versions in step) into `opt/` (sources `src/`, logs `build/logs/`); never install tools
  system-wide or into the home folder. FujiNet-PC's Python venv is `build/venv-fujinet` (`-V` option of its `build.sh`).
- FujiNet-PC needs mbedTLS **3** (macOS: Homebrew `mbedtls@3` via `MBEDTLS_ROOT_DIR`; Linux: the system `libmbedtls-dev` 3.6); 4.x is not what its CI uses.
- atari800 is built with `--disable-download`: otherwise a missing ROM makes it download PC Xformer ROMs into
  `rom/` next to the config and rewrite `atari800.cfg` - that happened once on 2026-11-14.
- ROM paths in `atari800.cfg` are relative (`rom/...`): start atari800 from the kit folder (the Makefile does).
- Homebrew's `atari800` has no NetSIO - always use `opt/atari800` (built from source, pinned to master 98cc2dc:
  7.2.1 has no `-record-video`, and reads `-playback` files in another format than it writes them).
- Start/stop FujiNet-PC only via `make fujinet` / `make stop` (or `tools/run-fujinet`): they match this kit's
  instance by its full path. Never `pkill -x fujinet` - that would also hit other projects' instances.
- Ports: web UI 127.0.0.1:8000, NetSIO UDP 9997 (Makefile `WEB_PORT`/`NETSIO_PORT`; `make fujinet` writes the
  [BOIP] port into fnconfig.ini). The C64 kit uses 8001 + TCP 1541 - both kits run at the same time (tested).
- `make fujinet` (and so `make run`) runs `tools/check-ports` first: it refuses when another atari800 holds
  NETSIO_PORT, another FujiNet-PC is set to it (the [BOIP] port of the config it runs with: `-c FILE`, else
  fnconfig.ini; empty = 9997; skipped with [BOIP] enabled=0, e.g. the Amiga kit's RS232 build - 2026-12-27 it
  was refused next to that one) or WEB_PORT is taken. Reason (2026-11-15): with the Blues BBS running, the kit's FujiNet-PC joined the BBS's atari800;
  with only the BBS's atari800 stopped, the BBS's run-fujinet restarted its FujiNet-PC, which joined the
  kit's atari800 (black screen). Other ports: `make run NETSIO_PORT=9996 WEB_PORT=8002` (tested 2026-11-15 next to the live BBS: refused without, side by side with them, BBS undisturbed).
- Restart atari800 only together with FujiNet-PC (`make stop`, then FujiNet-PC first): a new atari800
  never links to a FujiNet-PC that is already running (known from the BBS, hit again 2026-11-14).
- Keyboard joystick: off by default (`-no-kbdjoy0/1`, the BBS needs every key). `make run JOY=1`:
  joystick 0 = cursor keys, fire = Space (`SDL2_JOY_0_*` in atari800.cfg). Mac keyboards have no keypad.
- `opt/fujinet-pc/fnconfig.ini` has CR/LF line endings - sed patterns need `\r`.
- Each emulated power-on makes FujiNet-PC exit 75 (reboot); `tools/run-fujinet` restarts it. That is normal.
- Verify a FujiNet program without watching the screen: `grep 'Fuji cmd' build/logs/fujinet.log` shows the
  commands that reached FujiNet-PC (e.g. `GET ADAPTER CONFIG` from `samples/hello.c`).
- FastBasic loops: `REPEAT ... UNTIL cond` or `DO ... LOOP` (endless, leave with `EXIT`) - no `LOOP UNTIL`.
- ca65 programs: `cl65 -t atari -C atari-asm.cfg`, `.export start` - the cc65 library adds the XEX headers and RUNAD.
- Check a program headless: `make shot [XEX=] [FRAMES=] [KEYS=]`, then read `build/shot.png` (and `grep -a 'Fuji cmd'
  build/logs/fujinet.log`). KEYS -> `tools/keyscript.py` -> atari800 `-playback` file (one line per frame with keys,
  ports, triggers, then a checksum line; "adler32 does not match" in build/logs/shot.log is normal). atari800 quits at
  the file's end, `-record-video` writes build/shot.avi, ffmpeg takes the last frame. Next to the live BBS use
  `NETSIO_PORT=9996 WEB_PORT=8002`. Tested 2026-11-15: hello-c, typed text with Shift, both joysticks, fire, START, CTRL.
  Uppercase letters are typed with Shift (unshifted letters came out lowercase in cc65's cgetc).
- `samples/demo.*` (2026-11-16): `.align` in ca65 only works when the linker config allows it - with the stock
  atari.cfg ld65 warns "Segment isn't aligned properly" and ignores it; hence `samples/demo.cfg` (align on DATA/BSS).
  Verified headless: `make shot XEX=build/demo.xex FRAMES=1200`, frames at other times via
  `ffmpeg -ss T -i build/shot.avi -frames:v 1`, the music via the AVI's audio track (RMS per second).
- **MCP (2026-12-09):** tools/xl_mcp.py (stdio, stdlib only, `.mcp.json` name `atari-xl`) talks to
  tools/xl_ctl.py (`make mcp`), which runs atari800 with stdin/stdout as pipes; its monitor reads
  stdin. tools/atari800-kit.patch (applied by both setup scripts after `git checkout -- .`; built
  with `--enable-monitorbreakpoints`): monitor commands KITIN/KITPENDING/SCREENSHOT, fflush of the
  monitor prompt (without it the `> ` stayed in stdout's buffer), ATARI800_KIT_STOPPED, and (2026-12-17)
  ATARI800_KIT_MEMDUMP=file: at the end of a -playback run input.c writes 64 KB (MEMORY_SafeGetByte, no I/O side
  effects) + ANTIC DLIST lo/hi, CHBASE, CHACTL, DMACTL. `make shot` turns it into build/shot.txt with
  tools/xltext.py (follows the display list like ANTIC: DL counter wraps at 1 KB, scan counter at 4 KB -
  Profibuch p.100, De Re Atari p.18; falls back to SDLSTL $230 / SDMCTL $22F). Tested: hello-c, demo (own DL,
  GR.1/2 lines, fine-scrolled line). After changing the patch: rebuild atari800 (setup atari800).
- stdout is fully buffered on a pipe: start-up lines ("Video Mode") only arrive at the next flush -
  xl_ctl always starts atari800 with ATARI800_KIT_STOPPED (monitor before frame 1, then CONT): the
  SIGINT handler is installed only after PLATFORM_Initialise, an early SIGINT would kill atari800.
- SIGINT = pause: atari.c turns it into AKEY_UI -> monitor at the next frame. A SIGINT within
  microseconds of a CONT got lost (2026-12-09): xl_ctl waits 50 ms after a resume and sends it
  twice if needed. Every request while running = SIGINT, commands, CONT (milliseconds).
- After COLDSTART the `-run` program is gone (BINLOAD loads once; the XL lands in Self Test):
  start_program restarts atari800 and, by the rule above, FujiNet-PC first (FUJINET_RESTART from
  the Makefile) - about 5 s.
- The breakpoint table joins entries with AND unless `OR` is in between: xl_mcp.py keeps its own
  list and rewrites the table (`B C`, `B cond`, `B OR cond`...). `B` takes no labels (resolved in
  xl_mcp). Resuming on a breakpoint's address stops there again at once: B OFF, G, B ON first
  (step out: O instead of G - G into a JSR there made R return from that JSR only, 2026-12-28).
- `LABELS LOAD/ADD` takes ld65's `-Ln` file but keeps the leading `.`; xl_mcp writes build/mcp/labels.lab
  without the dot and the linker's `__` names, and uses ADD (the OS names stay).
- fujinet-lib has no debug info: no labels for its functions - break at SIOV $E459, DCB at $0300.
- `retrokit.json` (2026-12-17) describes the kit for tools that drive several kits (format 0.1, see README):
  keep it in step when targets, variables, ports, outputs, key commands or the MCP server change.
- `make new` (2026-12-22): `template/core/` is a copy of the Retro Workbench's `template/core/` (its `tools/sync-template.sh` writes it, its unit test checks it): change it there, not here. `template/platforms/*/` is this kit's own. Its Makefile links with `-g -Ln build/NAME.lbl` (2026-12-28): the workbench's inspector takes its names from there; the program itself is byte-identical with and without.
- `make new` layer, colours/own characters/sound (2026-12-28, from the example game Solder Bugs): `rp_colour`,
  `rp_shape`, `rp_tone`. Test: the workbench's `platform/test/show.c` (and `layer.c`) as core/main.c. Own characters = ANTIC 4 rows + a
  display list interrupt; a deferred VBI remembers joystick taps; `RP_FAST_KEYS` in platform.h for games.

- `make new` network (2026-12-29): `core/rp_net.h/.c/.mk`; `rp_net.mk` sets NETWORK when a core file includes rp_net.h and rewrites `build/network` when that changes. Test: the workbench's `platform/test/net.c` as core/main.c with `net_server.py`.
- `make stop` waits until FujiNet-PC is gone (2026-12-29): before, a second `make shot` right after the first saw the dying one and started none - every network call failed.
- xl_mcp.py `step` over (2026-12-29): atari800's `O` puts its stop behind a branch too, a taken one never comes there: `O` is used for a JSR only, else `G`.
  Entering the monitor (any command while it runs) makes atari800 forget an `O` that is still waiting.
- check-ports (2026-12-29): another program with `.../fujinet` among its arguments (the C64 kit's check runs such an awk) was taken for a FujiNet-PC; now the program's own name counts.
- Disk images as PROGRAM (2026-12-29): `DISK`/`LOAD`/`LOADCOPY` in the Makefile: no -netsio, atari800's own drive, shot and mcp boot
  build/disk.atr (a copy). `make -n mcp` really starts it: the recipe line contains $(MAKE).
- `chips` (2026-12-29): tools/xl_chips.py turns the monitor's ANTIC/GTIA/POKEY/PIA lists into JSON with address, shadow, meaning (Profibuch,
  XL Intern; pages in its header). Checked with a program that writes 48 registers: all 48 as written, read_memory gives none of them.
  DLISTL/H is where ANTIC stands, not what was written; colours lose bit 0. `set_register` = the monitor's SETA.. (name/value as in the Apple II and QL kits).
- `write_memory` (2026-12-29): the monitor cuts a line off at 128 characters without a word; before, only the first 40 bytes arrived. Now in pieces of 16.
- The monitor stops BEFORE an instruction that a `write:`/`read:`/condition catches, and would again at the next CONT (until v1.12 Continue never got away from there,
  2026-12-29): `off_breakpoint` runs that instruction with the table off. `self.fresh` = the PC a step, pause, SETPC or restore led to: that one has not been reported yet, so CONT may stop there.
- `freeze`/`restore` (2026-12-29): the monitor's own SAVESTATE/LOADSTATE, no patch. Measured: memory, registers, ANTIC, GTIA identical after a
  restore, also in the middle of a frame; POKEY's random numbers go on differently. The monitor takes no blanks in names: build/mcp/state.tmp.

## Reference library (local, never in git)

- Before stating registers, addresses, timings or ROM/BIOS/OS calls, search the private reference
  library first: `cd ../reference && _tools/find.sh PATTERN atari` (Atari 8-bit books; fujinet for the FujiNet manuals). Name the source with book
  and PDF page (e.g. "Programmierlexikon für den Atari ST p.90"). The text is OCR: check hex values
  and tables on the PDF page itself. If the library is missing (another computer) or has nothing,
  say so instead of guessing.
