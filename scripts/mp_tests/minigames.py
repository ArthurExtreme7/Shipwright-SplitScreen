#!/usr/bin/env python3
"""The games people run for money, played by player 1 and by player 2 while everybody else watches.

usage: minigames.py WORKDIR [--players 4] [--only a,b] [--ports 1,2] [--user]
"""
import argparse, math, os, sys, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sohmp import *
from cutscenes import ENTR, USER_CVARS
from items import setup, expect, moves, Fail

MAN, ITM, FISH, BOWL, TAKARA, DIVE, TA, NIWLADY = 0xC1, 0xC0, 0xFE, 0x14B, 0x17C, 0x124, 0x84, 0x13C
GALLERY_AIM = "Player_Action_8084FA54"
TESTS = {}


def test(f):
    TESTS[f.__name__] = f
    return f


def find(g, id, n=0):
    # the fish are the same kind of actor as the owner of the pond
    a = [x for x in g.actors() if x["id"] == id and (id != FISH or x["params"] < 100)]
    expect(len(a) > n, f"test set-up: no actor {id:#x} here", g)
    return a[n]


def front(g, port, a, dist=60, off=0, dy=0):
    y = (a["yaw"] + off) / 0x8000 * math.pi
    yaw = (a["yaw"] + off + 0x8000) & 0xFFFF
    g.tp(port, (a["pos"][0] + math.sin(y) * dist, a["pos"][1] + dy, a["pos"][2] + math.cos(y) * dist),
         yaw - 0x10000 if yaw >= 0x8000 else yaw)


def talk(g, port, id, dists=(60, 45, 80, 95), dy=0):
    """Talk to them with `port` while the others stand even closer by or further away."""
    for k in range(12):
        front(g, port, find(g, id), dists[k % len(dists)], (0, 0x1000, -0x1000)[k // 4 % 3], dy)
        g.step(10)
        g.press(port, A, 2, 8)
        s = g.state()
        if s["msgMode"] or s["csState"]:
            return s
    expect(False, f"P{port} cannot talk to {id:#x}", g)


def chat(g, port, until, limit=1500, what="", choice=A):
    """Press A through the conversation with that player's pad only."""
    for _ in range(limit // 10):
        s = g.state()
        if until(s):
            return s
        g.press(port, choice, 2, 8)
    expect(False, f"P{port}: conversation never got to {what}", g)


def decline(g, port):
    """Say no to everything until the conversation is over."""
    for _ in range(80):
        s = g.state()
        if free(s, g.nplayers):
            return
        if s["endType"] == 0x10 and s["msgMode"] == 53:
            g.press(port, 0, 3, 5, 0, -80)
            g.press(port, A, 2, 12)
        else:
            g.press(port, B, 2, 8)


def others(g, port):
    return [p for p in range(1, g.nplayers + 1) if p != port]


@test
def gallery(g, port):
    setup(g, "SHOOTING_GALLERY_1"); g.cmd("sram rupees 99")
    for i, p in enumerate(others(g, port)):
        g.tp(p, (-60 + i * 60, 20, 330), 0x7FFF)
    talk(g, port, MAN)
    s = chat(g, port, lambda s: s["gallery"] > 0, what="the start of the game")
    expect(s["game"] == port, f"the game belongs to P{s['game']}, P{port} paid", g)
    g.step(40); s = g.state()
    q = g.p(port, s)
    expect(GALLERY_AIM in q["act"] and math.dist(q["pos"], (-12, 20, 182)) < 30, f"P{port} is not at the counter", g)
    for p in others(g, port):
        expect(GALLERY_AIM not in g.p(p, s)["act"], f"P{p} was made to shoot too", g)
        moves(g, p)
    g.shot(f"gallery_p{port}")
    g.press(port, B, 4, 25)         # the first press only loads the slingshot
    left = g.state()["gallery"]
    for n in range(4):
        g.press(port, B, 20, 12)
        now = g.state()["gallery"]
        expect(now == left - 1 or now < 0, f"shot {n + 1}: {left} -> {now}", g)
        left = now
    for _ in range(120):
        s = g.state()
        if s["msgMode"]:
            break
        g.press(port, B, 16, 12)
    expect(s["msgMode"], "the game never ended", g)
    # "Again?" - no, thanks
    decline(g, port)
    g.control(900, B); g.step(30)
    expect(g.state()["game"] == 0, "the game goes on for ever", g)
    for p in range(1, g.nplayers + 1):
        moves(g, p)


@test
def bowling(g, port):
    setup(g, "BOMBCHU_BOWLING_ALLEY_0", evt=(7, 9, 0xA0, 0x59, 0x25)); g.cmd("sram rupees 99")
    talk(g, port, BOWL)
    chat(g, port, lambda s: s["bowling"] > 0 and not s["msgMode"] and s["activeCamera"] == 0, what="the game")
    g.control(900, 0)
    s = g.state(); left = s["bowling"]; g.shot(f"bowling_p{port}")
    for p in range(1, g.nplayers + 1):
        g.tp(p, (-60 + p * 24, 20, 170), 0x7FFF); g.step(10)
        g.press(p, B, 2, 12); g.press(p, A, 2, 40)
        now = g.state()["bowling"]
        expect(now == left - 1, f"P{p} rolled a bombchu: {left} -> {now}", g)
        left = now
    g.step(200)
    for _ in range(30):
        s = g.state()
        if s["bowling"] <= 0 or s["msgMode"]:
            break
        g.press(port, B, 2, 12); g.press(port, A, 2, 60)
    g.wait(lambda s: s["msgMode"] or s["bowling"] == 0, 1500, what="the end of the game")
    decline(g, port)
    g.control(900, B)
    for p in range(1, g.nplayers + 1):
        moves(g, p)


@test
def treasure_chests(g, port):
    setup(g, "TREASURE_BOX_SHOP_0"); g.cmd("sram rupees 99")
    talk(g, port, TAKARA)
    chat(g, port, lambda s: s["rupees"] < 99, what="paying")
    g.control(900, B)
    g.shot(f"chests_p{port}")
    doors = [t for t in loads(g.cmd("trans"))]
    print("      ", doors[:3])


@test
def fishing(g, port):
    setup(g, "FISHING_POND_0"); g.cmd("sram rupees 99")
    g.step(60)
    talk(g, port, FISH)
    s = chat(g, port, lambda s: s["game"] != 0, what="renting the rod")
    expect(s["game"] == port, f"the rod belongs to P{s['game']}, P{port} paid", g)
    g.control(600, 0); g.step(40); s = g.state()
    rods = [p["port"] for p in s["players"] if p["heldItem"] == 2]
    expect(rods == [port], f"players holding a rod: {rods}", g)
    g.tp(port, (0, 0, 1100), 0x7FFF)
    for i, p in enumerate(others(g, port)):
        g.tp(p, (-150 - i * 60, 0, 1200), 0x7FFF)
    g.step(30)
    pond = find(g, FISH)
    ok = False
    for x, z in ((0, 1010), (60, 1000), (-60, 1000), (0, 960), (120, 980)):
        f = loads(g.cmd(f"floor {x} 200 {z}"))[0]
        g.tp(port, (x, f, z), 0x7FFF); g.step(20)
        g.press(port, B, 2, 60)
        if "80850C68" in g.p(port)["act"]:
            ok = True; break
    expect(ok, f"P{port} cannot cast", g)
    s = g.state()
    expect(s["activeCamera"] == 0, "everybody has to watch the lure", g)
    g.shot(f"fishing_p{port}")
    for p in others(g, port):
        expect("80850C68" not in g.p(p)["act"], f"P{p} fishes too", g)
        moves(g, p)
        g.press(p, B, 2, 30)
        expect(g.p(p)["heldItem"] != 2, f"P{p} pulled out a rod", g)
    caught = False
    g.cvar("gEnhancements.CustomizeFishing", 1); g.cvar("gEnhancements.InstantFishing", 1)
    g.cvar("gEnhancements.GuaranteeFishingBite", 1); g.cvar("gEnhancements.FishNeverEscape", 1)
    def lure_them():
        for i, f in enumerate(x for x in g.actors() if x["id"] == FISH and 100 <= x["params"] < 200):
            g.cmd(f"moveactor {f['ptr']} {(i % 5 - 2) * 40} -30 {850 - i // 5 * 130}")
    lure_them()
    for k in range(25):
        for _ in range(25):
            s = g.state()
            if s["msgMode"]:
                caught = True; break
            if "80850C68" not in g.p(port, s)["act"] and "80850E84" not in g.p(port, s)["act"]:
                g.press(port, B, 2, 60)
            g.press(port, A, 14, 10)
        lure_them()
        if caught:
            break
    g.shot(f"fishing_catch_p{port}")
    expect(caught, f"P{port} never catches a fish", g)
    for _ in range(60):
        if free(g.state(), g.nplayers): break
        g.press(port, A, 2, 12)
    g.control(900, A)
    expect(g.state()["activeCamera"] == 0 and g.state()["csState"] == 0, "stuck after the catch", g)
    # reel in, give the rod back at the counter
    for _ in range(40):
        if "80850C68" not in g.p(port)["act"]: break
        g.press(port, A, 30, 2)
    g.step(60)
    pond = find(g, FISH)
    for _ in range(6):
        talk(g, port, FISH)
        for _ in range(10):
            s = g.state()
            if not s["msgMode"] or s["game"] == 0: break
            g.press(port, 0, 1, 2, 0, -80) if s["endType"] == 0x10 else None
            g.press(port, 0, 2, 4, 0, -80); g.press(port, 0, 2, 4, 0, -80)
            g.press(port, A, 2, 10)
        if g.state()["game"] == 0: break
    g.control(900, B); g.step(60)
    expect(g.state()["game"] == 0, "cannot give the rod back", g)
    expect(g.p(port)["heldItem"] != 2, "still holds the rod", g)
    for p in range(1, g.nplayers + 1):
        moves(g, p)


@test
def diving(g, port):
    setup(g, "ZORAS_DOMAIN_ENTRANCE"); g.cmd("sram rupees 99")
    talk(g, port, DIVE)
    chat(g, port, lambda s: s["rupees"] < 99, what="paying")
    s = g.control(1500, B)
    r = [a for a in g.actors() if a["id"] == 0x131]
    expect(len(r) == 5, f"{len(r)} rupees thrown", g)
    g.shot(f"diving_p{port}")
    # everybody helps
    for i in range(40):
        r = [a for a in g.actors() if a["id"] == 0x131 and a["upd"]]
        if not r or g.state()["msgMode"]: break
        p = i % g.nplayers + 1
        g.tp(p, r[0]["pos"], 0); g.step(12)
    s = g.wait(lambda s: s["msgMode"], 300, what="winning")
    g.control(900, B)
    talk(g, port, DIVE)
    s = chat(g, port, lambda s: s["upgrades"] >> 9 & 7, what="the silver scale")
    g.control(900, B)
    for p in range(1, g.nplayers + 1): moves(g, p)


def grab(g, port, a):
    """Pick that actor up."""
    for k in range(10):
        a = [x for x in g.actors() if x["ptr"] == a["ptr"]][0]
        an = k * math.pi / 5
        g.tp(port, (a["pos"][0] + math.sin(an) * 25, a["pos"][1], a["pos"][2] + math.cos(an) * 25),
             int(math.remainder(an + math.pi, 2 * math.pi) / math.pi * 0x7FFF))
        g.step(2)
        g.press(port, A, 2, 12)
        if g.p(port)["sf1"] & 0x800:
            return True
    return False


@test
def talons_cuccos(g, port):
    """One sits next to Talon, the others search."""
    setup(g, "LON_LON_BUILDINGS_TALONS_HOUSE", evt=(7, 9, 0xA0, 0x59, 0x13, 0x14)); g.cmd("sram rupees 99")
    talk(g, port, TA)
    for _ in range(60):                 # milk / play / no: take the middle one
        s = g.state()
        if s["rupees"] == 89: break
        if s["endType"] in (0x10, 0x11, 0x20) and s["msgMode"] == 53:
            g.press(port, 0, 3, 5, 0, -80) if s["endType"] != 0x10 else None
        g.press(port, A, 2, 10)
    expect(g.state()["rupees"] == 89, "could not start the game", g)
    g.control(1500, B)
    t = find(g, TA); front(g, port, t, 60)
    g.shot(f"talon_p{port}")
    sup = [a for a in g.actors() if a["id"] == 0x19 and a["params"] == 0xD]
    expect(len(sup) == 3, f"{len(sup)} special cuccos", g)
    finders = others(g, port) or [port]
    for i, a in enumerate(sup):
        p = finders[i % len(finders)]
        expect(grab(g, p, a), f"P{p} cannot pick up a cucco", g)
        g.wait(lambda s: s["msgMode"], 200, what=f"Talon noticing what P{p} found")
        if i < 2:
            g.control(600, B)
            expect(not g.p(p)["sf1"] & 0x800, f"P{p} still holds the cucco", g)
    g.step(20)
    for p in range(1, 5): g.mash(p, A, 9)
    g.wait(lambda s: s["scene"] == 0x4C and s["entrance"] in (0x5E4, 0x5E5, 0x5E6, 0x5E7), 900, what="the way back in")
    for p in range(1, 5): g.mash(p, B, 7)
    g.step(900); g.release()
    g.control(1500, B)
    for p in range(1, g.nplayers + 1): moves(g, p)


@test
def anjus_cuccos(g, port):
    setup(g, "KAKARIKO_VILLAGE_FRONT_GATE"); g.cmd("sram time 32768"); g.step(60)
    for i, a in enumerate([x for x in g.actors() if x["id"] == 0x19]):
        if i == 0:          # one of them by hand
            expect(grab(g, port, a), f"P{port} cannot pick up a cucco", g)
            g.step(10)
            q = g.p(port); g.press(port, A, 2, 40)
        g.cmd(f"moveactor {a['ptr']} {300 + i * 8} 85 {1560 + i * 15}")
    g.step(40)
    talk(g, port, NIWLADY)
    g.control(1500, B); g.shot(f"anju_p{port}")
    for p in range(1, g.nplayers + 1): moves(g, p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work"); ap.add_argument("--players", type=int, default=4)
    ap.add_argument("--only", default=""); ap.add_argument("--ports", default="1,2")
    ap.add_argument("--user", action="store_true")
    args = ap.parse_args()
    g, ok, n = None, 0, 0
    for name in args.only.split(",") if args.only else TESTS:
        for port in map(int, args.ports.split(",")):
            n += 1
            try:
                if g is None:
                    cv = dict(USER_CVARS) if args.user else {}
                    cv.setdefault(MP + "OriginalItemSystem", 1)
                    g = Game(os.path.join(os.path.abspath(args.work), "g"), players=args.players, cvars=cv)
                    g.nplayers, g.user = args.players, args.user
                TESTS[name](g, port); ok += 1
                print(f"   {name} P{port}: ok", flush=True)
            except Exception as e:
                print(f"!! {name} P{port}: {type(e).__name__} {str(e)[:1500]}", flush=True)
                if not isinstance(e, (Fail, Crash, Hang)):
                    traceback.print_exc()
                try:
                    g.shot(f"fail_{name}_p{port}"); g.state()
                    if not isinstance(e, Fail): g.close(); g = None
                except Exception:
                    g = None
    if g:
        g.close()
    print(f"{ok}/{n} ok")


if __name__ == "__main__":
    main()
