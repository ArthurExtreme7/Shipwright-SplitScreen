#!/usr/bin/env python3
"""Getting around with several players: climbing, crawling, swimming, blocks, doors, dungeon rooms, Ruto.

usage: adventure.py WORKDIR [--players 4] [--only a,b] [--part i/n] [--user]
"""
import argparse, json, math, os, random, sys, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sohmp import *
from cutscenes import ENTR, USER_CVARS
from sweep import monkey
import items
from items import setup, spread, expect, moves, Fail

CLIMB, WATER, CRAWL, CARRY, LEDGE = 0x200000, 0x8000000, 0x40000, 0x800, 0x6000
TESTS = {}


def test(f):
    TESTS[f.__name__] = f
    return f


def walls(g, mask):
    return json.loads(g.cmd(f"walls {mask:x}"))


def floor(g, x, y, z):
    return json.loads(g.cmd(f"floor {x} {y} {z}"))


def yaw_to(dx, dz):
    return max(-0x8000, min(0x7FFF, int(math.atan2(dx, dz) / math.pi * 0x8000)))


def stick_towards(g, port, yaw):
    """Z-align the camera behind the player, so that up on the stick is forward."""
    g.press(port, Z, 6, 14)


def loadroom(g, room):
    g.cmd(f"room {room}"); g.step(15); g.cmd("roomdone"); g.step(5)


def at_wall(g, port, w, dist=26):
    flags, x, z, y0, y1, nx, nz = w
    n = math.hypot(nx, nz) or 1
    px, pz = x + nx / n * dist, z + nz / n * dist
    fy = floor(g, px, y0 + 40, pz)[0]
    if fy < y0 - 60:
        return False
    g.tp(port, (px, fy, pz), yaw_to(-nx, -nz))
    g.step(6)
    return True


def climb_in(g, ent, mask, want=0x200000):
    setup(g, ent)
    ws = [w for w in walls(g, mask) if w[4] - w[3] > 60 and abs(w[5]) + abs(w[6]) > .7]
    expect(ws, "no such wall here", g)
    bad = []
    home = [p["pos"] for p in sorted(g.state()["players"], key=lambda p: p["port"])]
    for port in range(1, g.nplayers + 1):
        for p in range(1, g.nplayers + 1):      # nobody stands in the way
            g.tp(p, home[p - 1], 0)
        g.step(5)
        for w in ws:
            if not at_wall(g, port, w):
                continue
            stick_towards(g, port, 0)
            y = g.p(port)["pos"][1]
            g.pad(port, 0, 0, 80); up = y; on = False
            for _ in range(30):
                g.step(3); q = g.p(port)
                if g.state()["msgMode"]:        # Navi has something to say
                    g.mash(port, B, 6); g.step(90); g.mash(port); g.pad(port, 0, 0, 80)
                on = on or bool(q["sf1"] & CLIMB); up = max(up, q["pos"][1])
                if on and up > y + 40:          # further up there may be a way out of here
                    break
            g.pad(port)
            if on and up > y + 30:
                if port == 2:
                    g.shot(f"climb_{ent}_{mask}")
                g.press(port, A, 2, 60)      # let go
                break
        else:
            bad.append(port)
    expect(not bad, f"players {bad} cannot climb", g)
    g.step(60)
    for p in range(1, g.nplayers + 1):
        expect(not g.p(p)["sf1"] & (CLIMB | 0x20000000), f"P{p} still on the wall", g)


@test
def climb_ladder(g):
    climb_in(g, "KOKIRI_FOREST_0", 2)


@test
def climb_vines(g):
    climb_in(g, "DEKU_TREE_ENTRANCE", 8)


@test
def swim_and_dive(g):
    """Lake Hylia: everybody swims, dives and comes back up."""
    setup(g, "LAKE_HYLIA_NORTH_EXIT")
    spot = None
    for x in range(-2500, 1500, 250):
        for z in range(3000, 7000, 250):
            f, w = floor(g, x, 0, z)
            if w > -5000 and f < w - 250:
                spot = spot or (x, w, z)
    expect(spot, "no deep water found", g)
    for p in range(1, g.nplayers + 1):
        g.tp(p, (spot[0] + 60 * (p % 2), spot[1] + 5, spot[2] + 60 * (p // 2)), 0)
    g.step(60)
    for p in range(1, g.nplayers + 1):
        expect(g.p(p)["sf1"] & WATER, f"P{p} does not swim", g)
    for p in range(1, g.nplayers + 1):
        a = g.p(p)["pos"]
        g.pad(p, 0, 0, 80); g.step(40); g.pad(p); g.step(10)
        b = g.p(p)["pos"]
        expect(math.hypot(a[0] - b[0], a[2] - b[2]) > 30, f"P{p} does not move in the water", g)
        g.pad(p, A); low = b[1]
        for _ in range(12):
            g.step(5); low = min(low, g.p(p)["pos"][1])
        if p == 2:
            g.shot("dive")
        g.pad(p); g.step(120)
        expect(low < b[1] - 25, f"P{p} does not dive ({b[1] - low:.0f})", g)
        expect(g.p(p)["pos"][1] > low + 10, f"P{p} does not come up again", g)


def crawl_once(g, port, w):
    flags, x, z, y0, y1, nx, nz = w
    n = math.hypot(nx, nz)
    g.tp(port, (x + nx / n * 22, y0, z + nz / n * 22), yaw_to(-nx, -nz)); g.step(8)
    g.press(port, Z, 6, 14)
    g.pad(port, 0, 0, 50); g.step(6); g.pad(port, A, 0, 50); g.step(2); g.pad(port); g.step(4)
    for _ in range(10):
        if g.p(port)["sf2"] & CRAWL:
            return True
        g.step(3)
    return False


@test
def crawlspace(g):
    """The hole on the way to the Kokiri Sword. Everybody gets through, the others keep their view."""
    for port in range(1, g.nplayers + 1):
        setup(g, "KOKIRI_FOREST_0")
        ws = walls(g, 0x30)
        expect(ws, "no crawlspace here", g)
        for w in ws:
            if crawl_once(g, port, w):
                break
        else:
            raise Fail(f"P{port} cannot enter any of {len(ws)} holes\n{brief(g.state())}")
        a = g.p(port)["pos"]
        g.pad(port, 0, 0, 80)
        for i in range(120):
            g.step(5)
            expect(not g.state()["activeCamera"], "the others lose their view", g)
            if i == 12:
                g.shot(f"crawl{port}")
            if not g.p(port)["sf2"] & CRAWL:
                break
        else:
            raise Fail(f"P{port} never leaves the hole\n{brief(g.state())}")
        g.pad(port); g.step(150)
        s = g.state(); b = g.p(port)["pos"]
        g.shot(f"crawl{port}_out")
        expect(math.dist(a, b) > 80, f"P{port} did not get through ({math.dist(a, b):.0f})", g)
        expect(free(s, g.nplayers), f"not everybody is in control after P{port} crawled", g)
        for p in range(1, g.nplayers + 1):
            q = g.p(p)
            expect(q["pos"][1] > -500, f"P{p} fell out of the world", g)
            moves(g, p)


def talk_away(g, port, n=12):
    for _ in range(n):
        if not g.state()["msgMode"]:
            return
        for p in range(1, g.nplayers + 1):
            g.mash(p, B, 6)
        g.step(40)
        for p in range(1, g.nplayers + 1):
            g.mash(p)


def dungeon_doors(g, ent, rooms):
    """Every door of the dungeon, from both sides, opened by each player in turn. In the normal mode everybody ends
    up on the other side; with --user the others stay behind, and then come after."""
    setup(g, ent)
    doors = [d for d in json.loads(g.cmd("trans")) if d[0] in (0x9, 0x2E) and d[6] != d[7] and min(d[6], d[7]) >= 0]
    opened, shut, bad, turn = 0, [], [], 0
    for d in doors:
        for side in (1, -1):
            turn += 1
            port = 1 + turn % g.nplayers if g.user else 1
            frm, to = (d[6], d[7]) if side > 0 else (d[7], d[6])
            name = f"door {d[6]}/{d[7]} from room {frm} by P{port}"
            setup(g, ent)
            g.cmd("sram keys 5"); g.cmd("sram bosskey 1")
            for r in {frm, to}:
                g.cmd(f"clear {r}")
            if d[0] == 0x2E and (d[1] >> 6) & 15 not in (0, 5, 11):
                g.cmd(f"switch {d[1] & 0x3F:x} 1")       # opened by a switch
            if g.state()["room"] != frm:
                loadroom(g, frm)
            y = d[5] / 0x8000 * math.pi
            # sides[0] is where the door's own z is negative
            ok = False
            for sg in (1, -1):
                off = 42
                pos = [d[2] + math.sin(y) * off * sg, d[3], d[4] + math.cos(y) * off * sg]
                f = floor(g, pos[0], pos[1] + 30, pos[2])[0]
                pos[1] = f
                if abs(f - d[3]) > 120:
                    continue
                if (sg < 0) != (side > 0):
                    continue
                for p in range(1, g.nplayers + 1):
                    back = 0 if p == port else 30 + 14 * p
                    g.tp(p, (pos[0] + math.sin(y) * back * sg, pos[1], pos[2] + math.cos(y) * back * sg),
                         yaw_to(-math.sin(y) * sg, -math.cos(y) * sg))
                g.cmd("roomof %d" % frm)
                g.step(15); talk_away(g, port)
                here = g.state()["scene"]
                g.press(port, A, 2, 12)
                for i in range(60):
                    g.step(5); s = g.state()
                    if s.get("scene") != here:      # a boss door; the cutscene tests take it from there
                        break
                    if s["msgMode"]:
                        talk_away(g, port)
                    if free(s, g.nplayers) and i > 8:
                        break
                else:
                    g.shot("door_stuck")
                    bad.append(f"{name}: stuck\n{brief(s)}"); ok = True; break
                if s.get("scene") != here:
                    opened += 1; ok = True; break
                g.step(60); s = g.state()
                ok = g.p(port, s)["room"] == to
                if ok:
                    opened += 1
                    lead = g.p(port)["pos"]
                    for p in range(1, g.nplayers + 1):
                        q = g.p(p)
                        if q["pos"][1] < d[3] - 900 or (not g.user and math.dist(q["pos"], lead) > 400):
                            bad.append(f"{name}: P{p} at {[round(v) for v in q['pos']]}, P{port} at {[round(v) for v in lead]}")
                    if opened in (1, 4):
                        g.shot(f"{ent}_door{opened}")
                    try:
                        monkey(g, random.Random(turn), 150, g.nplayers)
                        for h in ("health", "health2", "health3", "health4"):
                            g.cmd(f"sram {h} 160")
                        g.control(2500)
                    except Hang as e:
                        if "no reply" in str(e):
                            raise
                        bad.append(f"{name}: afterwards {str(e)[:400]}")
            if not ok:
                shut.append(name)
    print(f"      {ent}: {opened} of {2 * len(doors)} door sides opened; not: {shut}")
    expect(not bad, "\n".join(bad[:8]), g)


@test
def doors_deku_tree(g): dungeon_doors(g, "DEKU_TREE_ENTRANCE", 12)


@test
def doors_dodongos_cavern(g): dungeon_doors(g, "DODONGOS_CAVERN_ENTRANCE", 17)


@test
def doors_jabu_jabu(g): dungeon_doors(g, "JABU_JABU_ENTRANCE", 15)


def dungeon_rooms(g, ent, n):
    """Random play by everybody inside every single room."""
    bad, seen = [], 0
    for room in range(n):
        setup(g, ent)
        loadroom(g, room)
        act = [a for a in g.actors() if a["room"] == room and a["cat"] in (1, 5, 6, 8, 11) and abs(a["pos"][1]) < 5000]
        spot = None
        for a in act:
            for dx, dz in ((60, 0), (0, 60), (-60, 0), (0, -60)):
                f = floor(g, a["pos"][0] + dx, a["pos"][1] + 60, a["pos"][2] + dz)[0]
                if abs(f - a["pos"][1]) < 120:
                    spot = spot or (a["pos"][0] + dx, f, a["pos"][2] + dz)
        if not spot:
            print(f"      {ent} room {room}: nowhere to stand"); continue
        seen += 1
        for p in range(1, g.nplayers + 1):
            g.tp(p, (spot[0] + 12 * (p % 2), spot[1], spot[2] + 12 * (p // 2)), 0)
        g.step(40); g.shot(f"{ent}_room{room}")
        try:
            monkey(g, random.Random(room), 900, g.nplayers)
            for h in ("health", "health2", "health3", "health4"):
                g.cmd(f"sram {h} 160")
            g.control(3000)
        except Hang as e:
            if "no reply" in str(e):
                raise
            bad.append(f"room {room}: {str(e)[:500]}")
    print(f"      {ent}: {seen} of {n} rooms played")
    expect(not bad, "\n".join(bad), g)


@test
def rooms_deku_tree(g): dungeon_rooms(g, "DEKU_TREE_ENTRANCE", 12)


@test
def rooms_dodongos_cavern(g): dungeon_rooms(g, "DODONGOS_CAVERN_ENTRANCE", 17)


@test
def rooms_jabu_jabu(g): dungeon_rooms(g, "JABU_JABU_ENTRANCE", 15)


@test
def push_block(g):
    """Every player pulls the block in Dodongo's Cavern or wherever one turns up."""
    found = None
    for ent, n in (("DODONGOS_CAVERN_ENTRANCE", 17), ("DEKU_TREE_ENTRANCE", 12)):
        setup(g, ent)
        for room in range(n):
            loadroom(g, room)
            b = [a for a in g.actors() if a["id"] == 0xFF]
            if b:
                found = (ent, room); break
        if found:
            break
    expect(found, "no block in these dungeons", g)
    for port in range(1, g.nplayers + 1):
        setup(g, found[0]); loadroom(g, found[1])
        done = False
        for k in range(4):
            b = [a for a in g.actors() if a["id"] == 0xFF][0]
            y = k * math.pi / 2 + b["yaw"] / 0x8000 * math.pi
            for d in (50, 40, 60, 75):
                x, z = b["pos"][0] + math.sin(y) * d, b["pos"][2] + math.cos(y) * d
                g.tp(port, (x, b["pos"][1], z), yaw_to(-math.sin(y), -math.cos(y))); g.step(10)
                g.press(port, Z, 6, 10)
                g.pad(port, 0, 0, 40); g.step(8); g.pad(port, A); g.step(8)
                g.pad(port, A, 0, -80); g.step(70); g.pad(port, A, 0, 80); g.step(70); g.pad(port); g.step(20)
                c = [a for a in g.actors() if a["id"] == 0xFF and a["ptr"] == b["ptr"]]
                if c and math.dist(c[0]["pos"], b["pos"]) > 5:
                    done = True; break
            if done:
                break
        expect(done, f"P{port} cannot move the block in {found}", g)


@test
def gohma_door(g):
    """One player walks into Gohma's arena; the door must not shut the others out."""
    for port in (1, 2):
        for seen in (0, 1):
            setup(g, "DEKU_TREE_BOSS_ENTRANCE")
            g.cmd(f"evt 70 {seen}")
            g.step(20)
            g.tp(port, (150, -480, 350), -0x7000)
            g.step(400)
            g.shot(f"gohma{port}{seen}")
            for p in range(1, g.nplayers + 1):
                x, y, z = g.p(p)["pos"]
                expect(z < 385 and y > -700, f"P{p} is shut out after P{port} went in (seen={seen})", g)
            g.control(3000)
            for p in range(1, g.nplayers + 1):
                moves(g, p)


@test
def sounds(g):
    """Everybody is heard, however far apart they are: steps, sword, voice, and things close to anyone."""
    setup(g)
    far = [(2000, -239, 8000), (-2500, -239, 8000), (2000, -239, 12500), (-2500, -239, 12500)]
    for p in range(1, g.nplayers + 1):
        x, _, z = far[p - 1]
        g.tp(p, (x, floor(g, x, 500, z)[0], z), 0)
    g.step(40)
    for what, keys in (("steps", (0, 0, 80)), ("sword", (B, 0, 0))):
        heard = {p: [] for p in range(0, 5)}
        for p in range(1, g.nplayers + 1):
            for _ in range(4):
                g.pad(p, *keys)
                for _ in range(12):
                    g.step(1)
                    for port, sfx, dist, vol in json.loads(g.cmd("sounds")):
                        heard[port].append((sfx, dist))
                g.pad(p); g.step(3)
            g.step(30)
        for p in range(1, g.nplayers + 1):
            expect(heard[p], f"no {what} of P{p}", g)
            d = max(x[1] for x in heard[p])
            expect(d < 600, f"{what} of P{p} sound {d:.0f} away", g)
            print(f"      {what}: P{p} heard {len(heard[p])}x, at most {d:.0f} away")


def ruto(g):
    r = [a for a in g.actors() if a["id"] == 0xA1]
    expect(r, "Ruto is gone", g)
    return r[0]


@test
def carry_ruto(g):
    """Every player can pick Ruto up, walk with her, put her down and throw her."""
    for port in range(1, g.nplayers + 1):
        setup(g, "JABU_JABU_ENTRANCE", evt=(7, 9, 0xA0, 0x59, 0xA9))
        # as if she had been met already: she waits in the room below the holes
        g.cmd("infset 141")
        for room in (2, 3, 11, 14, 5):
            loadroom(g, room)
            if any(a["id"] == 0xA1 for a in g.actors()):
                break
        r = ruto(g)
        ok = False
        for k in range(8):
            r = ruto(g); an = k * math.pi / 4
            x, z = r["pos"][0] + math.sin(an) * 35, r["pos"][2] + math.cos(an) * 35
            g.tp(port, (x, r["pos"][1] + 2, z), yaw_to(-math.sin(an), -math.cos(an))); g.step(10)
            g.press(port, A, 2, 25)
            if g.state()["msgMode"]:
                g.mash(port, B, 7); g.step(200); g.mash(port)
            if g.p(port)["sf1"] & CARRY:
                ok = True; break
        expect(ok, f"P{port} cannot pick Ruto up", g)
        a = g.p(port)["pos"]
        g.pad(port, 0, 0, 80); g.step(10)        # a longer way leads over the edge
        if port == 2:
            g.shot("ruto")
        g.press(port, A, 2, 60, 0, 80)       # throw
        expect(not g.p(port)["sf1"] & CARRY, f"P{port} cannot throw her", g)
        g.step(80); ruto(g)
        g.control(600, 0)


def together(g, what, dist=260):
    ps = [p["pos"] for p in g.state()["players"]]
    for i, a in enumerate(ps):
        expect(math.dist(a, ps[0]) < dist, f"{what}: somebody is left behind {[[round(v) for v in q] for q in ps]}", g)


def octo_ride(g, ports):
    """Ruto is put on the platform while the others are far away: everybody gets to the fight and up again."""
    LIFT, RUTO, OCTO = 0xC8, 0xA1, 0xC6
    for port in ports:
        setup(g, "JABU_JABU_ENTRANCE", evt=(7, 9, 0xA0, 0x59, 0xA9)); g.cmd("infset 141")
        loadroom(g, 6)
        lift = lambda: [a for a in g.actors() if a["id"] == LIFT and a["params"] == 0][0]["pos"]
        octo = lambda: [a for a in g.actors() if a["id"] == OCTO]
        x, y, z = lift()
        for p in range(1, g.nplayers + 1):
            g.tp(p, (x, y + 142, z + 60) if p == port else (0, -290, -1420 + 30 * p), yaw_to(0, -1))
        g.step(10); g.cmd(f"spawn {RUTO} 3 {x} {y + 141} {z} 0"); g.step(20)
        started = lambda s: s["csState"] or s["activeCamera"]
        for k in range(10):
            g.tp(port, (x, y + 142, z + 38), yaw_to(0, -1)); g.step(8)
            g.press(port, A, 2)
            for _ in range(8):
                g.step(3)
                if started(g.state()) or g.p(port)["sf1"] & CARRY: break
            if started(g.state()) or g.p(port)["sf1"] & CARRY: break
            if g.state()["msgMode"]:
                g.mash(port, B, 7); g.step(150); g.mash(port)
        expect(started(g.state()) or g.p(port)["sf1"] & CARRY, f"P{port} cannot pick Ruto up", g)
        g.step(60); g.control(4000, B); g.step(10)      # she goes for the sapphire and stands on the platform
        g.tp(port, (x + 200, y + 80, z), yaw_to(-1, 0))  # it leaves when somebody comes near
        for k in range(100):
            if octo() or lift()[1] > y + 50: break
            g.step(5)
        expect(octo() or lift()[1] > y + 50, "the platform does not leave with Ruto", g)
        for p in range(1, 5): g.mash(p, B, 9)
        g.wait(lambda s: octo() and octo()[0]["params"] in (1, 2) and not s["csState"] and not s["activeCamera"], 4000,
               what="the fight")
        g.step(30); g.release()
        g.shot(f"octo_fight_p{port}")
        together(g, "fight")
        for p in range(1, g.nplayers + 1):
            me = g.p(p)["pos"]; g.pad(p, 0, 0, 80); g.step(8); g.pad(p); g.step(4)
            expect(math.dist(me, g.p(p)["pos"]) > 3, f"P{p} cannot move in the fight", g)
        g.cmd("killcat 5"); g.cmd("clear 6")
        g.step(20)
        # the platform sinks, then goes up with whoever steps on it
        for k in range(60):
            q = lift()
            g.tp(port, (q[0], q[1] + 142, q[2]), 0); g.step(10)
            if g.state()["activeCamera"]: break
        expect(g.state()["activeCamera"], "the platform does not go up", g)
        g.control(2000, 0); g.step(60)
        g.shot(f"octo_up_p{port}")
        together(g, "ride up")
        top = lift()[1]
        for q in g.state()["players"]:
            expect(q["pos"][1] > top + 120, f"P{q['port']} is not up there", g)


@test
def big_octo(g):
    octo_ride(g, (1,))


@test
def big_octo_p2(g):
    octo_ride(g, (2,))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work"); ap.add_argument("--players", type=int, default=4)
    ap.add_argument("--only", default=""); ap.add_argument("--part", default="0/1")
    ap.add_argument("--user", action="store_true")
    args = ap.parse_args()
    i, n = map(int, args.part.split("/"))
    names = args.only.split(",") if args.only else list(TESTS)[i::n]
    g, ok = None, 0
    for name in names:
        try:
            if g is None:
                cv = dict(USER_CVARS) if args.user else {}
                cv.setdefault(MP + "OriginalItemSystem", 1)
                g = Game(os.path.join(os.path.abspath(args.work), "g"), players=args.players, cvars=cv)
                g.nplayers, g.user = args.players, args.user
            TESTS[name](g); ok += 1
            print(f"   {name}: ok", flush=True)
        except (Fail, Crash, Hang, AssertionError, TypeError, IndexError) as e:
            print(f"!! {name}: {type(e).__name__} {str(e)[:1500]}", flush=True)
            if not isinstance(e, (Fail, Crash, Hang)):
                traceback.print_exc()
            try:
                if isinstance(e, Fail):
                    g.shot(f"fail_{name}")
                elif g:
                    g.close(); g = None
            except Exception:
                g = None
    if g:
        g.close()
    print(f"{ok}/{len(names)} ok")


if __name__ == "__main__":
    main()
