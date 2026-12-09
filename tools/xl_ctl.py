#!/usr/bin/env python3
"""xl_ctl.py [--hidden] [--stopped] -- ATARI800 ARGS... - atari800 with a control socket (make mcp).

For tools/xl_mcp.py, the MCP server for an AI agent. Runs atari800 (the kit's build, patched by
tools/atari800-kit.patch) with stdin/stdout as pipes and offers build/mcp/ctl.sock (a UNIX socket,
owner-only, one client at a time):

- atari800's monitor reads its commands from stdin and answers on stdout; its prompt '> ' says it
  is ready. SIGINT enters the monitor at the end of the frame (a pause), CONT leaves it.
  A breakpoint (the monitor's breakpoint table) enters it as well.
- While the Atari runs, a request with monitor commands pauses it, runs them and continues: a
  few milliseconds of real time, no emulated time.
- Keys, console keys and joysticks: the kit's KITIN command queues them for coming frames;
  SCREENSHOT saves the last frame.

Requests and answers are one line of JSON each:
  {"op": "status"}                      state running|stopped, the register line when stopped
  {"op": "cmds", "cmds": ["M 2000", ...]}   monitor commands; answer "out": a list
  {"op": "resume", "cmd": "CONT", "wait": s}   CONT, G, O, R: running again or stopped again?
  {"op": "pause"} / {"op": "wait_stop", "timeout": ms}
  {"op": "input", "entries": ["KITIN ...", ...]}   queue input, run until it has been used
  {"op": "restart", "stopped": true}    atari800 again (FujiNet-PC restarted first, see the kit's
                                        CLAUDE.md), stopped at power-on before the program loads
  {"op": "quit"}
When the client goes, the breakpoint table is cleared and a stopped Atari runs on.
"""
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(KIT, "build", "mcp")
SOCK = os.path.join(DIR, "ctl.sock")
LEAVE = ("CONT", "G", "O", "R", "COLDSTART", "WARMSTART", "QUIT", "EXIT")


class Atari:
    def __init__(self, cmd, hidden):
        self.cmd, self.hidden = cmd, hidden
        self.cv = threading.Condition()
        self.p = None

    def start(self, stopped):
        env = dict(os.environ)
        # the kit's patch: atari800 enters the monitor before its first frame. Always: then its
        # SIGINT handler is in place for sure (stdout is buffered: no start-up line to wait for)
        env["ATARI800_KIT_STOPPED"] = "1"
        if self.hidden:
            env.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
        self.out = ""                       # stdout since the last command
        self.stopped = False
        self.where = ""                     # the register line of the last stop
        self.resumed = 0.0                  # when the last CONT/G/O/R was sent
        self.log = open(os.path.join(DIR, "atari800.log"), "a")
        self.p = subprocess.Popen(self.cmd, cwd=KIT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=self.log, env=env)
        threading.Thread(target=self.reader, args=(self.p,), daemon=True).start()
        if not self.wait(lambda: self.stopped, 30):
            raise RuntimeError("atari800 did not start (build/mcp/atari800.log)")
        if not stopped:
            self.cont()

    def reader(self, p):
        while True:
            d = os.read(p.stdout.fileno(), 4096)
            with self.cv:
                if not d:
                    self.cv.notify_all()
                    return
                t = d.decode("latin1")
                self.log.write(t)
                self.log.flush()
                self.out += t
                if self.out.endswith("> "):
                    self.stopped = True
                    lines = [l for l in self.out.splitlines() if "PC=" in l and "A=" in l]
                    if lines:
                        self.where = lines[-1].lstrip("> ").strip()
                self.cv.notify_all()

    def alive(self):
        return self.p is not None and self.p.poll() is None

    def wait(self, cond, timeout):
        end = time.time() + timeout
        with self.cv:
            while not cond():
                left = end - time.time()
                if left <= 0 or not self.alive():
                    return cond()
                self.cv.wait(min(left, 0.2))
            return True

    def send(self, line):
        self.p.stdin.write((line + "\n").encode("latin1"))
        self.p.stdin.flush()

    def command(self, line, timeout=10):
        """one monitor command that stays in the monitor; its answer"""
        with self.cv:
            self.out = ""
            self.stopped = False
        self.send(line)
        self.wait(lambda: self.stopped, timeout)
        with self.cv:
            text = self.out
        return text[:-2] if text.endswith("> ") else text

    def pause(self, timeout=5):
        if self.stopped:
            return True
        # a SIGINT right behind a CONT, while atari800 is still leaving the monitor, can get lost:
        # not within 50 ms of the last command that resumed it, and once more after a second
        time.sleep(max(0, self.resumed + 0.05 - time.time()))
        with self.cv:
            self.out = ""
        self.p.send_signal(signal.SIGINT)
        if self.wait(lambda: self.stopped, 1):
            return True
        self.p.send_signal(signal.SIGINT)
        return self.wait(lambda: self.stopped, timeout)

    def cont(self):
        with self.cv:
            self.out = ""
            self.stopped = False
        self.send("CONT")
        self.resumed = time.time()

    def cmds(self, lines):
        """monitor commands, running or stopped; the Atari is left as it was"""
        for l in lines:
            if l.split()[0].upper() in LEAVE if l.split() else False:
                raise ValueError(f"{l!r} leaves the monitor: use resume")
        was_running = not self.stopped
        if was_running and not self.pause():
            raise RuntimeError("atari800 did not stop")
        out = [self.command(l) for l in lines]
        if was_running:
            self.cont()
        return out

    def resume(self, cmd, wait):
        if not self.stopped:
            raise RuntimeError("the Atari is running")
        with self.cv:
            self.out = ""
            self.stopped = False
            self.where = ""
        self.send(cmd)
        self.resumed = time.time()
        self.wait(lambda: self.stopped, wait)
        return self.state()

    def state(self):
        s = {"ok": True, "state": "stopped" if self.stopped else "running"}
        if self.stopped:
            s["where"] = self.where
        return s

    def pending(self):
        out = self.cmds(["KITPENDING"])[0]
        try:
            return int(out.split(":")[-1].split()[0])
        except (ValueError, IndexError):
            return 0

    def input(self, entries, timeout=60):
        """queue KITIN entries and let the Atari run until it has used them"""
        stopped = self.stopped
        out = self.cmds(entries)
        bad = [o for o in out if "queued" not in o]
        if bad:
            raise RuntimeError(bad[0].strip())
        if stopped:
            self.cont()
        frames = self.pending()
        time.sleep(frames / 50 * 0.9)
        end = time.time() + timeout
        while time.time() < end and self.alive():
            if self.stopped:                # a breakpoint on the way
                break
            if self.pending() == 0:
                break
            time.sleep(0.05)
        return self.state()

    def quit(self):
        if not self.alive():
            return
        if self.pause(2):
            self.send("QUIT")
        try:
            self.p.wait(5)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()

    def restart(self, stopped):
        self.quit()
        cmd = os.environ.get("FUJINET_RESTART")
        if cmd:                             # a new atari800 needs a new FujiNet-PC (CLAUDE.md)
            subprocess.run(cmd, shell=True, cwd=KIT)
        self.start(stopped)
        return self.state()

    def cleanup(self):
        if not self.alive():
            return
        self.cmds(["B C"])
        if self.stopped:
            self.cont()


def handle(a, req):
    op = req.get("op")
    if op == "status":
        return a.state()
    if op == "cmds":
        out = a.cmds(req["cmds"])
        s = a.state()
        s["out"] = out
        return s
    if op == "resume":
        return a.resume(req.get("cmd", "CONT"), req.get("wait", 0.3))
    if op == "pause":
        a.pause()
        return a.state()
    if op == "wait_stop":
        a.wait(lambda: a.stopped, req.get("timeout", 5000) / 1000)
        return a.state()
    if op == "input":
        return a.input(req["entries"], req.get("timeout", 60))
    if op == "restart":
        return a.restart(req.get("stopped", True))
    if op == "quit":
        a.quit()
        return {"ok": True}
    return {"ok": False, "error": f"unknown op {op!r}"}


def main():
    args = sys.argv[1:]
    if "--" not in args:
        sys.exit(__doc__)
    i = args.index("--")
    opts, cmd = args[:i], args[i + 1:]
    os.makedirs(DIR, exist_ok=True)
    if os.path.exists(SOCK):
        os.unlink(SOCK)
    srv = socket.socket(socket.AF_UNIX)
    old = os.umask(0o177)
    srv.bind(SOCK)
    os.umask(old)
    os.chmod(SOCK, 0o600)
    srv.listen(1)
    srv.settimeout(0.5)
    a = Atari(cmd, "--hidden" in opts)
    a.start("--stopped" in opts)
    print(f"atari800 runs (pid {a.p.pid}){' - stopped at power-on' if a.stopped else ''}; "
          f"control socket {SOCK}", flush=True)
    try:
        while a.alive():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            f = conn.makefile("rw", encoding="latin1")
            try:
                for line in f:
                    try:
                        ans = handle(a, json.loads(line))
                    except Exception as e:      # a bad request must not end the session
                        ans = {"ok": False, "error": f"{type(e).__name__}: {e}"}
                    f.write(json.dumps(ans) + "\n")
                    f.flush()
                    if not a.alive():
                        break
            except (OSError, ValueError):
                pass
            conn.close()
            try:
                a.cleanup()
            except Exception:
                pass
    except KeyboardInterrupt:
        a.quit()
    finally:
        srv.close()
        if os.path.exists(SOCK):
            os.unlink(SOCK)
    print("atari800 has ended", flush=True)


if __name__ == "__main__":
    main()
