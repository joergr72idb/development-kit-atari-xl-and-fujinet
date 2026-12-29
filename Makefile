# Development kit for Atari XL + FujiNet: cc65 (C + ca65 assembler), FastBasic, fujinet-lib,
# atari800 with NetSIO and FujiNet-PC. All tools live in opt/
# (built by tools/setup-macos.sh or tools/setup-linux.sh).
#
#   make              build the samples into build/
#   SHOT_MS=ms        how long make shot runs, in milliseconds (the unit every kit understands)
#   make check        is the kit ready? tools, ROMs, system programs: ok / MISSING + the fix
#   make run          FujiNet-PC + atari800 with build/hello-c.xex (other program: make run XEX=path)
#   PROGRAM=path      the same as XEX=path, for run, shot and mcp - the name every kit understands
#                     a disk image (.atr .xfd .atx) boots from atari800's own drive 1, without the FujiNet; make shot
#                     and make mcp boot a copy, so nothing they do can write to the original
#   make run JOY=1    the same with joystick 0 on the cursor keys, fire = Space
#   make stop         stop this kit's FujiNet-PC
#   make ports        can make shot start? fails when another program holds its ports (FujiNet-PC's
#                     web port, NetSIO: another atari800, also make mcp's or make run's)
#   make new DIR=../my-game   a new C project from template/: my-game/core/ (the program, shared by the
#                     kits) + my-game/platforms/atari-xl/ (this machine's layer + Makefile); NAME=name for the
#                     program (default: the folder's name). Another kit's make new adds its machine.
#   make disk         XEX as a bootable disk image: IMAGE=path (default: beside the program, .atr); MyPicoDos
#                     loads the program by itself (AtariSIO's dir2atr); an .atr as PROGRAM is copied
#   make shot         headless run (no window) of XEX for FRAMES frames (default 600 = 12 s PAL), keys and
#                     joystick from KEYS (tools/keyscript.py), last frame -> build/shot.png, text
#                     screen -> build/shot.txt (tools/xltext.py), e.g.
#                     make shot KEYS='wait 300; type HELLO; key RETURN; joy up+fire 20'
#   make run NETSIO_PORT=9996 WEB_PORT=8002   other ports, e.g. next to another FujiNet-PC + atari800
#   make mcp [XEX=..]  FujiNet-PC + atari800 for an AI agent (tools/xl_mcp.py, .mcp.json): keys, joystick,
#                     screen, memory, breakpoints. MCP_HIDDEN=1: no window, MCP_STOPPED=1: stopped at power-on
#
# Before starting, tools/check-ports refuses to run when the ports are in use: another atari800 on
# NETSIO_PORT (our FujiNet-PC would join it), another FujiNet-PC set to NETSIO_PORT (it would join
# our atari800 - two FujiNets on one bus, nothing boots) or another program on WEB_PORT.
#
# Other projects use the kit with  DEV ?= ../development-kit-atari-xl-and-fujinet  (see README).

DEV       := $(CURDIR)
CL65      := $(DEV)/opt/cc65/bin/cl65
FASTBASIC := $(DEV)/opt/fastbasic/fastbasic
FNLIB     := $(DEV)/opt/fujinet-lib
FNLIBA    := $(wildcard $(FNLIB)/fujinet-atari-*.lib)
ATARI800  := $(DEV)/opt/atari800/bin/atari800
FUJINET   := $(DEV)/opt/fujinet-pc
# GNU sed (Linux) and BSD sed (macOS) differ in -i
SED_I     := $(if $(filter Darwin,$(shell uname -s)),sed -i '',sed -i)
export CC65_HOME := $(DEV)/opt/cc65/share/cc65

# -t atari, not atarixl: fujinet-lib calls the OS SIO vector, which atarixl switches out
CFLAGS    := -t atari -O -I $(FNLIB) -g
XEX       ?= build/hello-c.xex
# PROGRAM=file: the program for run/shot/mcp under the name all kits share (XEX= still works and wins)
PROGRAM   ?=
ifneq ($(PROGRAM),)
ifeq ($(origin XEX),file)
XEX       := $(PROGRAM)
endif
endif

.PHONY: all run fujinet stop ports clean shot mcp check disk new versions

all: build/hello-c.xex build/hello-asm.xex build/hello-fb.xex build/demo.xex

build/hello-c.xex: samples/hello.c | build
	$(CL65) $(CFLAGS) -m build/hello-c.map -Ln build/hello-c.lbl -o $@ $< $(FNLIBA)

build/demo.xex: samples/demo.c samples/demo.s samples/demo.cfg | build
	$(CL65) $(CFLAGS) -C samples/demo.cfg -m build/demo.map -Ln build/demo.lbl -o $@ samples/demo.c samples/demo.s $(FNLIBA)

build/hello-asm.xex: samples/hello.s | build
	$(CL65) -t atari -C atari-asm.cfg -Ln build/hello-asm.lbl -o $@ $<

build/hello-fb.xex: samples/hello.bas | build
	$(FASTBASIC) -o $@ $<

build:
	mkdir -p build/logs

# Ports - chosen so the Atari and the C64 kit can run side by side on one machine:
#   Atari kit: web UI 127.0.0.1:8000, NetSIO UDP 9997 | C64 kit: web UI 127.0.0.1:8001, NetIEC TCP 1541
WEB_PORT  ?= 8000
NETSIO_PORT ?= 9997

# FujiNet-PC: NetSIO (UDP) on NETSIO_PORT, web UI http://127.0.0.1:$(WEB_PORT) (local only), SD card = opt/fujinet-pc/SD
# The [BOIP] port in fnconfig.ini is set from NETSIO_PORT on every start.
fujinet: | build
	@tools/check-ports $(WEB_PORT) $(NETSIO_PORT) $(FUJINET)
	@$(SED_I) '/^\[BOIP\]/,/^\[/ s/^port=[0-9]*/port=$(NETSIO_PORT)/' $(FUJINET)/fnconfig.ini
	@pgrep -f "$(FUJINET)/[f]ujinet" >/dev/null || \
	  ( nohup $(DEV)/tools/run-fujinet -u http://127.0.0.1:$(WEB_PORT) >> $(DEV)/build/logs/fujinet.log 2>&1 & sleep 2 )

# Keyboard joystick: off by default (programs that read keys, like the BBS sysop console, need
# every key). JOY=1: joystick 0 = cursor keys, fire = Space (atari800.cfg SDL2_JOY_0_*).
JOY       ?= 0
KBDJOY    := $(if $(filter 1,$(JOY)),-kbdjoy0 -no-kbdjoy1,-no-kbdjoy0 -no-kbdjoy1)
# atari800.cfg pins the XL OS to rev. 2 (rom/REV02.ROM, not in git). Without that file atari800 does
# not fall back by itself (it doesn't check that a configured ROM exists): use the built-in AltirraOS.
XLREV     := $(if $(wildcard $(DEV)/rom/REV02.ROM),,-xl-rev altirra)

# a program is loaded with the FujiNet on the SIO bus; a disk image boots from atari800's own drive 1 instead
# (the FujiNet would answer as drive 1 too). Tests get a copy of it: a game that saves writes to its disk
DISK      := $(filter %.atr %.ATR %.xfd %.XFD %.atx %.ATX,$(XEX))
DISKCOPY  := $(if $(DISK),build/disk$(suffix $(DISK)))
LOAD       = $(if $(DISK),$(DISK),-netsio $(NETSIO_PORT) -run $(XEX))
LOADCOPY   = $(if $(DISK),$(DISKCOPY),$(LOAD))
COPYDISK   = $(if $(DISK),cp '$(DISK)' '$(DISKCOPY)' && chmod u+w '$(DISKCOPY)',:)

run: $(XEX) fujinet
	$(ATARI800) -config atari800.cfg $(KBDJOY) -xl $(XLREV) $(LOAD)

# headless: no window or sound, input from a playback file (atari800 quits at its end), the screen
# recorded as video and its last frame saved. A new atari800 never links to a FujiNet-PC that is
# already running, so this kit's FujiNet-PC is restarted first (check-ports: not while an atari800
# of `make run` uses NETSIO_PORT) and stopped afterwards; its log stays in build/logs/fujinet.log.
FRAMES    ?= 600
# SHOT_MS=ms: how long make shot runs, in milliseconds - the unit all kits share; here
# 50 frames per second, counted from power-on (the whole run) (FRAMES= still works and wins)
SHOT_MS ?=
ifneq ($(SHOT_MS),)
ifneq ($(shell printf '%s' '$(SHOT_MS)' | grep -x '[0-9][0-9]*'),$(SHOT_MS))
$(error SHOT_MS=$(SHOT_MS): a number of milliseconds, e.g. SHOT_MS=5000)
endif
ifeq ($(origin FRAMES),file)
FRAMES := $(shell echo $$(( ($(SHOT_MS) * 50 + 500) / 1000 )))
endif
endif
KEYS      ?=
shot: $(XEX) | build
	@command -v ffmpeg >/dev/null || { echo "make shot needs ffmpeg: sudo apt install ffmpeg (macOS: brew install ffmpeg)"; exit 1; }
	@tools/check-ports $(WEB_PORT) $(NETSIO_PORT) $(FUJINET)
	python3 -I tools/keyscript.py $(FRAMES) '$(KEYS)' > build/shot.playback
	@$(MAKE) -s stop
	@$(MAKE) -s fujinet
	rm -f build/shot.avi build/shot.png build/shot.txt build/shot.mem
	@$(COPYDISK)
	ATARI800_KIT_MEMDUMP=build/shot.mem SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy $(ATARI800) -config atari800.cfg -no-kbdjoy0 -no-kbdjoy1 -xl $(XLREV) \
	  -playback build/shot.playback -record-video -vname build/shot.avi \
	  $(LOADCOPY) > build/logs/shot.log 2>&1 < /dev/null || true
	@$(MAKE) -s stop
	ffmpeg -loglevel error -sseof -0.2 -i build/shot.avi -update 1 -frames:v 1 -y build/shot.png
	@if [ -f build/shot.mem ]; then python3 -I tools/xltext.py build/shot.mem build/shot.txt && rm -f build/shot.mem; \
	  else echo "no build/shot.txt: this atari800 has no memory dump (tools/setup-linux.sh atari800 again)"; fi
	@echo "screenshot: build/shot.png, text screen: build/shot.txt"

# atari800 with its monitor on pipes, through tools/xl_ctl.py (control socket build/mcp/ctl.sock) for
# tools/xl_mcp.py. Its start_program restarts atari800 - and FujiNet-PC first (FUJINET_RESTART).
MCP_HIDDEN  ?=
MCP_STOPPED ?=
mcp: $(XEX) fujinet | build
	@$(COPYDISK)
	FUJINET_RESTART='$(MAKE) -s stop && $(MAKE) -s fujinet NETSIO_PORT=$(NETSIO_PORT) WEB_PORT=$(WEB_PORT)' \
	python3 tools/xl_ctl.py $(if $(MCP_HIDDEN),--hidden) $(if $(MCP_STOPPED),--stopped) -- \
	  $(ATARI800) -config atari800.cfg $(KBDJOY) -xl $(XLREV) $(LOADCOPY)

# only this kit's instance (matched by its path), never other projects' FujiNet-PC
# ([f]ujinet: the regex still matches the process, but not the recipe shell, whose command line holds the pattern)
# make ports: what make shot checks before it starts (tools/check-ports)
ports:
	@tools/check-ports $(WEB_PORT) $(NETSIO_PORT) $(FUJINET)

stop:
	@pkill -f "$(DEV)/tools/[r]un-fujinet" || true
	@pkill -f "$(FUJINET)/[f]ujinet" || true
	@n=0; while pgrep -f "$(FUJINET)/[f]ujinet" >/dev/null && [ $$n -lt 50 ]; do sleep 0.1; n=$$((n+1)); done

# make check: is the kit ready? Every tool, ROM and system program the targets need: ok, MISSING
# (with the command that fixes it) or optional; it fails (make exits non-zero) when something required is missing
# make versions: what this kit has built on this computer, one "name: version" line per part
# (git checkouts in src/, versions in download names, tools from apt/brew) - for bug reports
versions:
	@tools/versions.sh 'fujinet-lib=head -5 opt/fujinet-lib/Changelog.md'

check:
	@ok=1; \
	need() { if [ -n "$$1" ] && [ -e "$$1" ]; then printf 'ok        %s\n' "$$2"; else printf 'MISSING   %s - %s\n' "$$2" "$$3"; ok=0; fi; }; \
	cmd()  { if command -v "$$1" >/dev/null 2>&1; then printf 'ok        %s\n' "$$1"; else printf 'MISSING   %s - %s\n' "$$1" "$$2"; ok=0; fi; }; \
	may()  { if [ -e "$$1" ]; then printf 'ok        %s\n' "$$2"; else printf 'optional  %s - %s\n' "$$2" "$$3"; fi; }; \
	may '$(DIR2ATR)' 'dir2atr (make disk)' 'not there: tools/setup-linux.sh dir2atr (macOS: tools/setup-macos.sh dir2atr)'; \
	need '$(CL65)' 'cc65' 'tools/setup-linux.sh cc65 (macOS: tools/setup-macos.sh cc65)'; \
	need '$(firstword $(FNLIBA))' 'fujinet-lib' 'tools/setup-linux.sh fujinet-lib (macOS: tools/setup-macos.sh fujinet-lib)'; \
	need '$(ATARI800)' 'atari800' 'tools/setup-linux.sh atari800 (macOS: tools/setup-macos.sh atari800)'; \
	need '$(FASTBASIC)' 'FastBasic' 'tools/setup-linux.sh fastbasic (macOS: tools/setup-macos.sh fastbasic)'; \
	need '$(FUJINET)/fujinet' 'FujiNet-PC' 'tools/setup-linux.sh fujinet-pc (macOS: tools/setup-macos.sh fujinet-pc)'; \
	cmd 'python3' 'sudo apt install python3 (macOS: brew install python3)'; \
	cmd 'ffmpeg' 'sudo apt install ffmpeg (macOS: brew install ffmpeg), for make shot'; \
	may '$(DEV)/rom/REV02.ROM' 'XL OS rev. 2 (rom/REV02.ROM)' 'not there: atari800 uses its built-in AltirraOS'; \
	if [ $$ok = 1 ]; then echo "the kit is ready"; else echo "the kit is NOT ready: see MISSING above"; exit 1; fi

clean:
	rm -f build/*.xex build/*.map build/*.lbl build/*.o build/shot.*

# make new: core/ only where a file is missing (a second kit keeps the project's own program);
# DIR and NAME only from the command line (WSL sets NAME in the environment: the computer's
# name; the QL kit has a DIR of its own)
NEW_MACHINE := atari-xl
NEW_NAME     = $(shell printf %s '$(if $(filter command line,$(origin NAME)),$(NAME),$(notdir $(abspath $(DIR))))' | tr A-Z a-z | tr -cd a-z0-9)
new:
	@[ '$(origin DIR)' = 'command line' ] || { echo 'usage: make new DIR=../my-game [NAME=mygame]'; exit 2; }
	@[ ! -e '$(DIR)/platforms/$(NEW_MACHINE)' ] || { echo '$(DIR)/platforms/$(NEW_MACHINE) exists already'; exit 1; }
	@n='$(NEW_NAME)'; n=$${n:-hello}; t='$(DIR)/platforms/$(NEW_MACHINE)'; \
	mkdir -p '$(DIR)/core' "$$t" || exit 1; \
	sh template/update-core.sh '$(DIR)/core' || exit 1; \
	for f in template/core/*; do \
	    if cmp -s "$$f" '$(DIR)/core/'$${f##*/}; then :; \
	    elif [ -e '$(DIR)/core/'$${f##*/} ]; then echo "$(DIR)/core/$${f##*/} is there already: kept"; \
	    else cp "$$f" '$(DIR)/core/' || exit 1; fi; done; \
	for f in template/platforms/$(NEW_MACHINE)/* template/platforms/$(NEW_MACHINE)/.gitignore; do \
	    sed "s/@NAME@/$$n/g" "$$f" > "$$t/$${f##*/}" || exit 1; done; \
	echo "$$t: $$n for the $(NEW_MACHINE) - next: cd $$t && make run"; \
	case '$(abspath $(DIR))' in '$(abspath ..)'/*) ;; *) \
	    echo "(the project is not next to this kit: build there with make DEV=$(CURDIR))";; esac

# make disk: the program alone on a bootable single-density disk (90 KB, every drive reads it):
# MyPicoDos 4.06 in autorun mode loads the one file on the disk by itself - no DOS, no menu.
# dir2atr comes from AtariSIO (GPL-2, tools/setup-linux.sh dir2atr). Name on the disk: 8.3, capitals.
DIR2ATR   := $(DEV)/opt/atarisio/dir2atr
IMAGE     ?= $(basename $(XEX)).atr
ATRNAME   := $(shell n='$(basename $(notdir $(XEX)))'; printf '%.8s' "$$n" | tr a-z A-Z | tr -cd 'A-Z0-9_')
disk:
	@[ -f '$(XEX)' ] || { echo "make disk: $(XEX) does not exist (PROGRAM=file)"; exit 2; }
	@mkdir -p '$(dir $(IMAGE))'
	@if [ '$(suffix $(XEX))' = .atr ]; then [ '$(abspath $(XEX))' = '$(abspath $(IMAGE))' ] || cp '$(XEX)' '$(IMAGE)'; else \
	  [ -x '$(DIR2ATR)' ] || { echo "make disk needs dir2atr: tools/setup-linux.sh dir2atr (macOS: setup-macos.sh)"; exit 2; }; \
	  rm -rf build/disk '$(IMAGE)' && mkdir -p build/disk && cp '$(XEX)' 'build/disk/$(ATRNAME).XEX' && \
	  '$(DIR2ATR)' -S -a -b MyPicoDos406 '$(IMAGE)' build/disk >/dev/null 2>build/logs/disk.log && rm -rf build/disk \
	  || { cat build/logs/disk.log; exit 1; }; fi
	@echo "disk image: $(IMAGE)"
