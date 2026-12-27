"""Lockstep driver for the local multiplayer test hooks (see LocalMPTestDriver.cpp).

Runs the real game on an invisible display (mutter --headless) with its own
save/config folder, so it never touches the player's saves.
"""
import uuid, json, os, re, shutil, signal, subprocess, time, bisect

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
A, B, Z, START = 0x8000, 0x4000, 0x2000, 0x1000
DU, DD, DL, DR = 0x800, 0x400, 0x200, 0x100
L, R, CU, CD, CL, CR = 0x20, 0x10, 0x8, 0x4, 0x2, 0x1
MP = "gEnhancements.LocalMultiplayer."


def loads(text):
    return json.loads(re.sub(r"(?<=[\[,:])(-?)(nan|inf)(?=[\],}])", r"NaN", text))


class Crash(Exception):
    pass


class Hang(Exception):
    pass


class Game:
    def __init__(self, work, build="build-linux", players=2, cvars=None, mem="4G", timeout=60, env=None):
        self.work = os.path.abspath(work)
        self.build = os.path.join(REPO, build, "soh")
        self.timeout = timeout
        shutil.rmtree(self.work, ignore_errors=True)
        os.makedirs(self.work + "/home/Save")
        for f in ("oot.o2r", "soh.o2r"):
            src = os.path.join(self.build, f)
            if not os.path.exists(src):
                src = os.path.join(REPO, "build-linux", "soh", f)
            os.symlink(src, f"{self.work}/home/{f}")
        cfg = {"CVars": {"gSettings": {"VsyncEnabled": 0, "InternalResolution": 0.999, "OpenMenuBar": 0},
                         "gOpenWindows": {"ModalWindow": 1}},
               "ConfigVersion": 6,
               "Window": {"AudioBackend": "null", "Backend": {"Id": 1, "Name": "OpenGL"},
                          "Fullscreen": {"Enabled": False}, "Width": 960, "Height": 720,
                          "PositionX": 0, "PositionY": 0}}
        json.dump(cfg, open(self.work + "/home/shipofharkinian.json", "w"))
        for n in ("cmd", "out"):
            os.mkfifo(f"{self.work}/{n}")
        e = dict(os.environ, SHIP_HOME=self.work + "/home", SOH_MP_TEST_DIR=self.work,
                 SDL_VIDEODRIVER="wayland", SDL_AUDIODRIVER="dummy", **(env or {}))
        disp = "soh-mp-" + uuid.uuid4().hex[:12]
        self.unit = disp + ".scope"
        self.log = open(self.work + "/stdout.log", "w")
        self.proc = subprocess.Popen(
            ["systemd-run", "--user", "--scope", "-q", "--collect", "--unit", disp, "-p", f"MemoryMax={mem}", "nice", "-n", "10",
             "dbus-run-session", "--", "mutter", "--headless", "--no-x11", "--wayland-display", disp,
             "--virtual-monitor", "1280x800", "--", os.path.join(self.build, "soh.elf")],
            cwd=self.work + "/home", env=e, stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True)
        # Opening the FIFOs blocks until the game opens its side.
        import threading
        box = {}

        def op():
            box["c"] = open(self.work + "/cmd", "w")
            box["o"] = open(self.work + "/out", "r")
        t = threading.Thread(target=op, daemon=True)
        t.start()
        t.join(60)
        if t.is_alive():
            self.close()
            raise Crash("game never started:\n" + self.tail())
        self.c, self.o = box["c"], box["o"]
        self.syms = None
        self.cvar(MP + "PlayerCount", players)
        self.cvar(MP + "SplitScreen", 1)
        for k, v in (cvars or {}).items():
            self.cvar(k, v)
        self.nplayers = players
        # Setup replaces whatever is started before the title screen took over.
        for _ in range(400):
            m = self.func(loads(self.cmd("state"))["main"])
            if m not in ("Setup_Main", "Setup_InitImpl", "Setup_UpdateMain"):
                self.boot_state = m
                break
            self.step(1)
        self.start(0xBB)    # leaving the title screen reads the save folder; get that over with
        self.step(5)

    # --- plumbing
    def tail(self, n=60):
        out = ""
        for p in (self.work + "/stdout.log", self.work + "/home/logs/Ship of Harkinian.log"):
            if os.path.exists(p):
                lines = [l for l in open(p, errors="replace").read().splitlines()]
                out += f"--- {os.path.basename(p)}\n" + "\n".join(lines[-n:]) + "\n"
        return out

    def crash_summary(self):
        p = self.work + "/home/logs/Ship of Harkinian.log"
        t = open(p, errors="replace").read() if os.path.exists(p) else ""
        i = t.find("Traceback")
        return t[i:i + 2500] if i >= 0 else self.tail(25)

    def cmd(self, line):
        import select
        try:
            self.c.write(line + "\n")
            self.c.flush()
        except (BrokenPipeError, OSError):
            raise Crash(self.crash_summary())
        out = []
        while True:
            r, _, _ = select.select([self.o], [], [], self.timeout)
            if not r:
                raise Hang(f"no reply to: {line}\n{self.backtrace()}")
            s = self.o.readline()
            if s == "":
                time.sleep(0.5)
                raise Crash(self.crash_summary())
            s = s.rstrip("\n")
            if s == ".":
                break
            out.append(s)
            # readline may have buffered more than select can see
            while True:
                s = self.o.readline()
                if s == "":
                    raise Crash(self.crash_summary())
                s = s.rstrip("\n")
                if s == ".":
                    return "\n".join(out)
                out.append(s)
        return "\n".join(out)

    def backtrace(self):
        """The game's own crash handler can deadlock inside malloc, so look from outside."""
        pid = subprocess.run(["systemctl", "--user", "show", "-p", "ControlGroup", "--value", self.unit],
                             capture_output=True, text=True).stdout.strip()
        try:
            pids = open(f"/sys/fs/cgroup{pid}/cgroup.procs").read().split()
        except OSError:
            return "process is gone"
        for q in pids:
            try:
                if os.path.basename(os.readlink(f"/proc/{q}/exe")) != "soh.elf":
                    continue
            except OSError:
                continue
            r = subprocess.run(["gdb", "-p", q, "-batch", "-ex", "bt 30"], capture_output=True, text=True, timeout=120)
            return "\n".join(l for l in r.stdout.splitlines() if l.startswith("#"))
        return "game process is gone"

    def close(self):
        subprocess.run(["systemctl", "--user", "kill", "-s", "KILL", self.unit], capture_output=True)
        try:
            self.proc.wait(5)
        except Exception:
            pass

    def func(self, addr):
        if self.syms is None:
            r = subprocess.run(["nm", "-n", os.path.join(self.build, "soh.elf")], capture_output=True, text=True).stdout
            self.syms = [(int(x[0], 16), x[2]) for x in (l.split() for l in r.splitlines())
                         if len(x) == 3 and x[1] in "tT"]
        i = bisect.bisect_right(self.syms, (addr, "~")) - 1
        return self.syms[i][1] if i >= 0 else hex(addr)

    # --- controls
    def step(self, n=1):
        if n > 0:
            self.cmd(f"step {n}")
    def cvar(self, n, v): self.cmd(f"cvar {n} {v}")
    def pad(self, port, buttons=0, x=0, y=0): self.cmd(f"pad {port} {buttons:x} {x} {y}")
    def mash(self, port, buttons=0, period=0): self.cmd(f"mash {port} {buttons:x} {period}")

    def press(self, port, buttons, hold=2, after=4, x=0, y=0):
        self.pad(port, buttons, x, y); self.step(hold); self.pad(port); self.step(after)

    def release(self):
        for p in range(1, 5):
            self.pad(p); self.mash(p)

    def state(self):
        s = loads(self.cmd("state"))
        for p in s.get("players", []):
            p["act"] = self.func(p["action"])
        return s

    def p(self, port, s=None):
        for q in (s or self.state()).get("players", []):
            if q["port"] == port:
                return q
        return None

    def actors(self, cat=-1, id=None):
        a = loads(self.cmd(f"actors {cat}"))
        return [x for x in a if id is None or x["id"] == id]

    def tp(self, port, pos, yaw=0):
        return self.cmd(f"tp {port} {pos[0]} {pos[1]} {pos[2]} {yaw}")

    def shot(self, name):
        from PIL import Image
        ppm = f"{self.work}/{name}.ppm"
        self.cmd("shot " + ppm)
        Image.open(ppm).save(f"{self.work}/{name}.png")
        os.unlink(ppm)
        return f"{self.work}/{name}.png"

    # --- helpers
    def wait(self, cond, limit=600, every=5, what="condition"):
        n = 0
        while True:
            s = self.state()
            if cond(s):
                return s
            if n >= limit:
                raise Hang(f"timeout waiting for {what}: {brief(s)}")
            self.step(every)
            n += every

    def start(self, entrance, cs=0, age=1):
        """Boot straight into an entrance from whatever game state is running."""
        self.cmd(f"start {entrance:x} {cs:x} {age}")
        self.step(3)
        return self.wait(lambda s: s["play"] and s["gameplayFrames"] > 2, 300, what="scene load")

    def control(self, limit=600, mash=A | B):
        """Play on (mashing through text) until every player is present and free to move."""
        if mash:
            for p in range(1, 5):
                self.mash(p, mash, 6)
        try:
            down = [False]

            def done(s):
                # The owl repeats himself forever for whoever takes the first answer.
                owl = bool(s["play"]) and s["textId"] == 0x206A and s["msgMode"] != 0
                if owl != down[0]:
                    down[0] = owl
                    for p in range(1, 5):
                        self.pad(p, 0, 0, -80 if owl else 0)
                return free(s, self.nplayers)
            s = self.wait(done, limit, 3, "all players in control")
        finally:
            for p in range(1, 5):
                self.mash(p)
        return s


IN_CS, LOADING, TALK, DEAD, ITEMCS = 0x20000000, 0x1, 0x40, 0x80, 0x10000000


def free(s, n):
    if not s["play"] or s["csState"] or s["transTrigger"] or s["transMode"] or s["msgMode"] or s["inCs"]:
        return False
    ps = s["players"]
    return (len(ps) == n and s["activeCamera"] == 0 and
            all(not p["csAction"] and not p["sf1"] & (IN_CS | LOADING | TALK | DEAD | ITEMCS) and
                p["act"] != "Player_Action_CsAction" for p in ps))


def brief(s):
    if not s.get("play"):
        return str(s)
    o = (f"scene={s['scene']:#x} room={s['room']} ent={s['entrance']:#x} cs={s['csState']}/{s['csFrames']} "
         f"cam={s['activeCamera']} trans={s['transTrigger']}/{s['transMode']} msg={s['msgMode']}/{s['textId']:#x} "
         f"inCs={s['inCs']} hp={s['health']}")
    for p in s["players"]:
        o += (f"\n   P{p['port']} room={p['room']} pos=({p['pos'][0]:.0f},{p['pos'][1]:.0f},{p['pos'][2]:.0f}) "
              f"csA={p['csAction']} {p['act']} sf1={p['sf1']:#x} sf2={p['sf2']:#x}")
    return o
