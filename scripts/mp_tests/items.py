#!/usr/bin/env python3
"""Every player uses every child item and action, then the general co-op situations.

usage: items.py WORKDIR [--players 4] [--only a,b] [--user]
"""
import argparse, math, os, random, sys, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sohmp import *
from cutscenes import ENTR, USER_CVARS

OPEN = (2000, -239, 8000)      # flat grass, far from every wall
FIELD = "HYRULE_FIELD_WOODED_EXIT"
BOMB, CHU, BOOM, ARROW, DINS, SPIN = 0x10, 0xDA, 0x32, 0x16, 0x9F, 0x84
GIVE = [0x3B, 0x3E, 0x4D, 0x8C, 0x8E, 0x96, 0x58, 0x50, 2, 6, 7, 0xE, 9, 0xF, 0x10, 0x14, 5, 0xD, 0x13, 0x24, 0x8A, 0x8A]
TESTS = {}


class Fail(Exception):
    pass


def test(f):
    TESTS[f.__name__] = f
    return f


def setup(g, ent=FIELD, evt=(7, 9, 0xA0, 0x59), age=1, give=GIVE, hearts=160):
    g.release(); g.step(5); g.cmd("newsave")
    for e in evt:
        g.cmd(f"evt {e:x} 1")
    g.start(ENTR[ent], 0, age)
    g.control(3000, B)
    for i in give:
        g.cmd(f"give {i}")
    g.cmd("sram equip_sword 1"); g.cmd("sram equip_shield 1")
    for h in ("healthCapacity", "health", "health2", "health3", "health4"):
        g.cmd(f"sram {h} {hearts}")
    g.cmd("sram magic 48")
    g.step(40)
    s = g.state()
    if len(s["players"]) != g.nplayers:
        raise Fail("test set-up: players missing")
    return s


def spread(g, centre, r=150):
    """Room for everybody so that they do not pick each other up."""
    for p in range(1, g.nplayers + 1):
        a = (p - 1) * 2 * math.pi / g.nplayers
        g.tp(p, (centre[0] + math.sin(a) * r, centre[1] + 5, centre[2] + math.cos(a) * r), int(a / math.pi * 0x7FFF) if a <= math.pi else int((a - 2 * math.pi) / math.pi * 0x7FFF))
    g.step(15)


def expect(ok, what, g):
    if not ok:
        raise Fail(f"{what}\n{brief(g.state())}")


def idle(g, port, limit=300, what=""):
    for _ in range(limit // 5):
        s = g.state()
        if free(s, g.nplayers) and "Idle" in g.p(port, s)["act"]:
            return s
        g.step(5)
    raise Fail(f"P{port} does not get back to standing {what}\n{brief(g.state())}")


def seen(g, ids, n=60, every=1, cat=-1):
    for _ in range(n // every):
        if any(a["id"] in ids for a in g.actors(cat)):
            return True
        g.step(every)
    return False


def item(g, port, it, btn=L, hold=2, after=0):
    g.cmd("sram time 32768")            # noon: Stalchildren come out at night
    g.cmd(f"quick {port} 0 {it}")
    g.step(2)
    g.press(port, btn, hold, after)


def moves(g, port):
    for x, y in ((0, 80), (0, -80), (80, 0), (-80, 0)):
        a = g.p(port)["pos"]
        g.pad(port, 0, x, y); g.step(25); g.pad(port); g.step(5)
        if math.dist(a, g.p(port)["pos"]) > 40:
            return
    expect(False, f"P{port} cannot walk", g)


def every(name):
    """Run f(g, port) for each player in the open field."""
    def deco(f):
        def run(g):
            s = setup(g)
            c = OPEN
            bad = []
            for port in range(1, g.nplayers + 1):
                spread(g, c)
                try:
                    f(g, port)
                    g.pad(port)
                    idle(g, port, what="afterwards")
                    others = [p for p in g.state()["players"] if p["port"] != port]
                    moves(g, port)
                except Fail as e:
                    bad.append(f"P{port}: {e}")
                    s = setup(g)
            if bad:
                raise Fail("\n".join(bad))
        TESTS[name] = run
        return f
    return deco


@every("sword")
def sword(g, p):
    g.press(p, B, 2, 12); g.step(10)        # draw
    acts = set()
    g.press(p, B, 2, 0)
    for _ in range(12):
        acts.add(g.p(p)["act"]); g.step(1)
    expect(any("808502D0" in a or "Slash" in a or "Attack" in a for a in acts), f"no slash, saw {acts}", g)


@every("jump_attack_roll_backflip")
def agility(g, p):
    y0 = g.p(p)["pos"][1]
    g.press(p, B, 2, 25)
    g.pad(p, Z); g.step(4); g.pad(p, Z | A); g.step(2); g.pad(p, Z)
    ys = []
    for _ in range(20):
        ys.append(g.p(p)["pos"][1]); g.step(1)
    expect(max(ys) - y0 > 9, f"no jump attack ({max(ys) - y0:.0f})", g)
    g.pad(p); g.step(30)
    g.pad(p, 0, 0, 80); g.step(12); g.pad(p, A, 0, 80); g.step(2); g.pad(p, 0, 0, 80); g.step(3)
    expect("Roll" in g.p(p)["act"] or "80844" in g.p(p)["act"] or "Running" not in g.p(p)["act"], "no roll", g)
    g.pad(p); g.step(30)


@every("shield")
def shield(g, p):
    g.pad(p, R); g.step(12)
    s = g.p(p)
    expect(s["sf1"] & 0x400000, "R does not raise the shield", g)
    g.pad(p); g.step(12)
    expect(not g.p(p)["sf1"] & 0x400000, "shield stays up", g)


@every("deku_stick")
def stick(g, p):
    item(g, p, 0, after=15)
    expect(g.p(p)["heldItem"] == 6, f"no stick in hand (held item {g.p(p)['heldItem']})", g)
    g.press(p, B, 2, 25)
    g.press(p, A, 2, 25)


@every("deku_nut")
def nut(g, p):
    item(g, p, 1)
    expect(seen(g, (ARROW, 0x0F0)), "no nut thrown", g)


@every("bomb")
def bomb(g, p):
    hp = list(g.state()["health"])
    item(g, p, 2, after=10)
    expect(seen(g, (BOMB,)), "no bomb", g)
    expect(g.p(p)["held"] == BOMB, "the bomb is not in this player's hands", g)
    g.press(p, L, 2, 25) if False else g.press(p, A, 2, 30)
    expect(g.p(p)["held"] != BOMB, "cannot put the bomb down", g)
    g.pad(p, 0, 0, -80); g.step(40); g.pad(p); g.step(70)
    expect(not any(a["id"] == BOMB for a in g.actors(3)), "bomb never blows up", g)


@every("bomb_thrown")
def bomb_thrown(g, p):
    item(g, p, 2, after=10)
    expect(g.p(p)["held"] == BOMB, "no bomb in hand", g)
    g.pad(p, 0, 0, 80); g.step(10); g.pad(p, A, 0, 80); g.step(3); g.pad(p); g.step(90)


@every("bombchu")
def chu(g, p):
    item(g, p, 9, after=10)
    expect(seen(g, (CHU,)), "no bombchu", g)
    g.press(p, A, 2, 20); g.press(p, A, 2, 20); g.step(150)     # second A leaves the first person view
    expect(not any(a["id"] == CHU for a in g.actors()), "bombchu still there", g)


@every("slingshot")
def sling(g, p):
    item(g, p, 6, after=20)
    cam0 = g.p(p)["act"]
    item(g, p, 6, hold=14)
    expect(seen(g, (ARROW,), 30), f"no seed fired ({cam0} {g.p(p)['act']})", g)
    g.press(p, A, 2, 10); g.press(p, A, 2, 20)


@every("boomerang")
def boomerang(g, p):
    item(g, p, 0xE, after=20)
    for _ in range(3):      # the first throw may come while still getting it out
        item(g, p, 0xE, hold=14)
        if seen(g, (BOOM,), 20):
            break
    expect(seen(g, (BOOM,), 10), "boomerang not thrown", g)
    for _ in range(60):
        if not any(a["id"] == BOOM for a in g.actors()):
            break
        g.step(3)
    expect(not any(a["id"] == BOOM for a in g.actors()), "boomerang never comes back", g)
    expect(not g.p(p)["sf1"] & 0x2000000, "the game still thinks the boomerang is out", g)
    g.press(p, A, 2, 15)


@every("ocarina")
def ocarina(g, p):
    item(g, p, 7, after=40)
    expect(g.state()["msgMode"], "no ocarina staff", g)
    for b in (CL, CU, CR, CL, CU, CR):      # Zelda's lullaby, not learned: nothing may happen
        g.pad(p, b); g.step(4); g.pad(p); g.step(4)
    g.step(20)
    g.press(p, B, 2, 60)


@every("bottle_swing")
def bottle(g, p):
    item(g, p, 0x14, after=10)
    g.step(40)


@every("keaton_mask")
def mask(g, p):
    item(g, p, 0x24, after=10)
    expect(g.p(p)["mask"], "mask not put on", g)
    item(g, p, 0x24, after=10)
    expect(not g.p(p)["mask"], "mask not taken off", g)


@every("show_quest_item")
def show_quest_item(g, p):
    """Egg, Cucco, Zelda's letter held up with nobody to give them to: shown for a moment, then put away."""
    for it in (0x21, 0x22, 0x23):
        for hurt in (False, True):
            g.cmd(f"give {it}")
            g.cmd("killcat 5")              # Stalchildren come out at night
            item(g, p, it)
            for _ in range(300):            # not while the title of the area is shown
                g.step(1)
                if g.p(p)["shown"]:
                    break
            else:
                raise Fail(f"P{p}: item {it:#x} is not held up\n{brief(g.state())}")
            if p == 2 and it == 0x22 and not hurt:
                g.step(5); g.shot("shown")
            if hurt:
                me = g.p(p)["pos"]
                g.cmd(f"spawn {BOMB} 0 {me[0]} {me[1]} {me[2] + 12} 0")
            g.step(150)
            idle(g, p, 300, f"after showing item {it:#x}")
            q = g.p(p)
            expect(not q["shown"] and not q["flags"] & 0x100,
                   f"item {it:#x} stuck in P{p}'s hand (hurt={hurt}, shown={q['shown']}, flags={q['flags']:#x})", g)


@every("lens_dins_farores_nayrus")
def magic(g, p):
    for it in (0xF, 5, 0x13):
        item(g, p, it, after=10)
        idle(g, p, 500, f"after item {it:#x}")
    item(g, p, 0xF, after=10)
    item(g, p, 0xF, after=10)


def own(g, port, s=None):
    return (s or g.state())["own"][port - 1]


def rest(g, key, port, s=None):
    return [o[key] for i, o in enumerate((s or g.state())["own"][:g.nplayers]) if i != port - 1]


BOTTLE0 = 18        # first bottle on the item screen
RED, GREEN, BLUE, FAIRY, FISHB, MILK, HALF, FIREB, BUGS, EMPTY = 0x15, 0x16, 0x17, 0x18, 0x19, 0x1A, 0x1F, 0x1C, 0x1D, 0x14


def use(g, port, slot=0):
    """Use what is ready in this quick slot."""
    g.cmd("sram time 32768")
    if own(g, port)["slot"] != slot:
        g.press(port, DD if slot else DU, 2, 4)
    g.press(port, L, 2, 2)


def magic_costs(g, p, it, cost, limit=500):
    s = g.state(); m, others = own(g, p, s)["magic"], rest(g, "magic", p, s)
    item(g, p, it, after=10)
    idle(g, p, limit, f"after item {it:#x}")
    g.wait(lambda s: own(g, p, s)["magicState"] not in (1, 2, 4, 5, 9), 200, 5, "magic to settle")
    g.step(30)
    s = g.state()
    expect(own(g, p, s)["magic"] == m - cost, f"item {it:#x}: magic {m} -> {own(g, p, s)['magic']}, wanted {m - cost}", g)
    expect(rest(g, "magic", p, s) == others, f"item {it:#x} took somebody else's magic", g)


@every("dins_fire_owner")
def dins_owner(g, p):
    cams = [c["setting"] for c in g.state()["cams"][:1]]
    g.cmd("sram magic 48"); g.step(60)
    magic_costs(g, p, 5, 12)
    if p != 1:
        expect(g.state()["cams"][0]["setting"] == cams[0], "player 1's camera moved", g)


@every("nayrus_love_owner")
def nayru_owner(g, p):
    g.cmd("sram magic 48"); g.step(60)
    magic_costs(g, p, 0x13, 24)
    s = g.state()
    expect(own(g, p, s)["nayru"] > 0, "no protection", g)
    hp0 = list(s["health"])
    g.cmd("killcat 5")
    me = g.p(p)["pos"]
    g.cmd(f"spawn {BOMB} 0 {me[0]} {me[1]} {me[2] + 30} 0"); g.step(110)
    expect(g.state()["health"] == hp0, f"hurt in spite of Nayru's Love {hp0} -> {g.state()['health']}", g)
    idle(g, p)
    # somebody else's does not shorten or lengthen it
    q = p % g.nplayers + 1
    n0 = own(g, p)["nayru"]
    item(g, q, 0x13, after=10); idle(g, q, 500)
    n1, m1 = own(g, p)["nayru"], own(g, q)["nayru"]
    expect(0 < m1 < n1, f"timers mixed up {n0} {n1} {m1}", g)
    g.step(40)
    n2 = own(g, p)["nayru"]
    expect(35 <= n2 - n1 <= 45, f"the timer runs at the wrong speed ({n2 - n1} in 40 frames)", g)
    for _ in range(13):
        g.cmd("sram time 32768"); g.step(100)
    s = g.state()
    expect(not own(g, p, s)["nayru"] and not own(g, q, s)["nayru"], "Nayru's Love never ends", g)
    expect(own(g, p, s)["magicState"] == 0 and own(g, q, s)["magicState"] == 0, "magic stays locked", g)


@every("lens_owner")
def lens_owner(g, p):
    g.cmd("sram magic 48"); g.step(60)
    q = p % g.nplayers + 1
    s = g.state(); m, others = own(g, p, s)["magic"], rest(g, "magic", p, s)
    for slot in (0, 1):
        g.cmd(f"quick {p} 0 1"); g.cmd(f"quick {p} 1 1"); g.cmd(f"quick {p} {slot} {0xF}"); g.step(2)
        use(g, p, slot); g.step(10)
        s = g.state()
        expect(own(g, p, s)["lens"] and s["lens"], f"lens in slot {slot} does not stay on", g)
        expect(not any(rest(g, "lens", p, s)), "somebody else got the lens too", g)
        if slot == 0:
            g.step(170)
            s = g.state()
            expect(own(g, p, s)["magic"] < m, "the lens costs no magic", g)
            expect(rest(g, "magic", p, s) == others, "the lens takes somebody else's magic", g)
            item(g, q, 0xF, after=10)           # both
            if p == 2:
                g.shot("lens_2_and_3")
            item(g, q, 0xF, after=10)           # and off again
            s = g.state()
            expect(own(g, p, s)["lens"] and not own(g, q, s)["lens"], "another player's lens switched this one off", g)
        use(g, p, slot); g.step(10)
        s = g.state()
        expect(not own(g, p, s)["lens"] and not s["lens"], "lens stays on", g)
        g.step(20)
    g.press(p, DU, 2, 4)


@test
def farores_wind_point(g):
    """The point is set where the caster stands; dispel, set again, return. Not where the game forbids it."""
    setup(g)
    item(g, 2, 0xD, after=60)
    expect(not g.state()["fw"][0], "warp point in a forbidden place", g)
    for p in range(1, g.nplayers + 1):
        setup(g, "DEKU_TREE_ENTRANCE")
        base = g.p(1)["pos"]
        g.tp(p, (base[0] + (100 if p > 1 else 0), base[1] + 5, base[2] - 100)); g.step(20)
        for back in (1, 0):
            g.cmd("sram magic 48"); g.step(80)
            me = g.p(p)["pos"]
            item(g, p, 0xD, after=10); idle(g, p, 600, "after Farore's Wind")
            s = g.state()
            expect(s["fw"][0], f"P{p}: no warp point", g)
            if p != 1:
                expect(math.dist(s["fw"][1:4], base) < 130, f"P{p}: warp point {s['fw']} not where the caster came in", g)
            g.step(60)
            item(g, p, 0xD, after=80)
            expect(g.state()["msgMode"], f"P{p}: no question", g)
            if p == 3 and back:
                g.shot("farores_question")
            if back:
                g.pad(p, 0, 0, -80); g.step(4); g.pad(p); g.step(10)
                g.press(p, A, 2, 60); idle(g, p, 400, "after dispelling")
                expect(not g.state()["fw"][0], f"P{p}: warp point not dispelled", g)
                g.step(120)
            else:
                g.press(p, A, 2, 4)
                expect(g.state()["transTrigger"] or g.state()["transMode"], f"P{p}: no warp", g)
                g.wait(lambda s: free(s, g.nplayers), 900, 5, "arrival")
                expect(math.dist(g.p(1)["pos"], s["fw"][1:4]) < 80, f"P{p}: arrived somewhere else", g)
                for q in range(1, g.nplayers + 1):
                    moves(g, q)


@every("bottle_contents")
def bottles(g, p):
    """Every bottle content from either slot: right effect, right player, right bottle emptied."""
    q = p % g.nplayers + 1
    for n, it in enumerate((RED, GREEN, BLUE, FAIRY, MILK, HALF, FISHB, BUGS, FIREB)):
        slot = n & 1
        for k in range(4):
            g.cmd(f"setinv {BOTTLE0 + k} {EMPTY if k else it}")
        b = BOTTLE0 + n % 4
        g.cmd(f"setinv {BOTTLE0} {EMPTY}"); g.cmd(f"setinv {b} {it}")
        g.cmd(f"quick {p} {1 - slot} 1"); g.cmd(f"quickinv {p} {slot} {b}")
        g.cmd(f"quickinv {q} 0 {b}")            # another player has the same bottle ready
        for k in range(1, 5):
            g.cmd(f"sram {hp(k)} 32")
        g.step(3)
        use(g, p, slot)
        g.step(20)
        idle(g, p, 600, f"after bottle {it:#x}")
        g.step(10)
        s = g.state()
        want = HALF if it == MILK else EMPTY
        expect(s["inv"][b] == want, f"bottle {it:#x}: {s['inv'][b]:#x} left in it", g)
        expect(own(g, p, s)["quick"][slot] == want, f"bottle {it:#x}: own button shows {own(g, p, s)['quick']}", g)
        expect(own(g, q, s)["quick"][0] == want, f"bottle {it:#x}: P{q}'s button still shows {own(g, q, s)['quick'][0]:#x}", g)
        h = s["health"][:g.nplayers]
        if it in (RED, BLUE, FAIRY, MILK, HALF):
            expect(h[p - 1] > 32, f"bottle {it:#x} does not heal", g)
        expect(all(v == 32 for i, v in enumerate(h) if i != p - 1), f"bottle {it:#x} healed somebody else {h}", g)
        g.cmd("killcat 8") if False else None
    for k in range(1, 5):
        g.cmd(f"sram {hp(k)} 160")
    g.press(p, DU, 2, 4)


@every("shared_ammo")
def ammo(g, p):
    for it, act in ((1, NUTACT := 0), (2, 0), (9, 0)):
        g.cmd(f"setammo {it} 5"); n = list(g.state()["ammo"])
        item(g, p, it, after=30)
        m = g.state()["ammo"]
        expect(sum(n) - sum(m) == 1, f"item {it}: ammo {n} -> {m}", g)
        g.press(p, A, 2, 20); g.press(p, A, 2, 150)
        idle(g, p, 300)
        g.cmd(f"setammo {it} 0")
        item(g, p, it, after=30)
        expect(g.state()["ammo"][it if it < 6 else it] <= 0 and g.p(p)["held"] == -1, f"item {it} used without ammo", g)
        g.cmd(f"setammo {it} 20")


@every("bomb_limit_is_personal")
def bomb_limit(g, p):
    q = p % g.nplayers + 1
    for _ in range(3):
        item(g, q, 2, after=8); g.press(q, A, 2, 3)
        g.tp(q, [v + d for v, d in zip(OPEN, (-300, 5, 0))]); g.step(2)
    item(g, p, 2, after=10)
    expect(g.p(p)["held"] == BOMB, f"P{p} gets no bomb while P{q}'s are out", g)
    g.press(p, A, 2, 5)
    me = g.p(p)["pos"]; g.tp(p, (me[0], me[1] + 5, me[2] - 200)); g.step(100); spread(g, OPEN)


@every("item_wheel")
def wheel(g, p):
    """D-pad toggles the wheel; the stick chooses instead of walking; A takes, B leaves it."""
    g.cmd(f"quick {p} 0 1"); g.step(10)
    g.press(p, DR, 2, 6)
    expect(own(g, p)["wheel"], "the wheel does not open", g)
    expect(not any(rest(g, "wheel", p)), "somebody else's wheel opens", g)
    g.step(40)
    expect(own(g, p)["wheel"], "the wheel closes by itself", g)
    a = g.p(p)["pos"]
    g.pad(p, 0, 80, 0); g.step(20)
    if p == 2:
        g.shot("wheel")
    expect(math.dist(a, g.p(p)["pos"]) < 2, "walks while the wheel is open", g)
    q = p % g.nplayers + 1
    moves(g, q)
    g.pad(p, 0, 80, 0); g.step(2); g.pad(p, A, 80, 0); g.step(2); g.pad(p); g.step(6)
    expect(not own(g, p)["wheel"], "A does not close the wheel", g)
    got = own(g, p)["quick"][0]
    expect(got not in (1, 0xFF), f"nothing chosen ({got:#x})", g)
    g.press(p, DL, 2, 6)
    expect(own(g, p)["wheel"], "the wheel does not open again", g)
    g.pad(p, 0, -80, 0); g.step(15); g.pad(p); g.step(2); g.press(p, B, 2, 8)
    expect(not own(g, p)["wheel"] and own(g, p)["quick"][0] == got, "B does not just leave the wheel", g)
    expect(g.p(p)["act"].find("8083") < 0 and "Idle" in g.p(p)["act"], f"B did something else too ({g.p(p)['act']})", g)
    g.press(p, DR, 2, 8); g.press(p, DR, 2, 8)
    expect(not own(g, p)["wheel"], "the D-pad does not close the wheel", g)
    g.press(p, DR, 2, 8)
    me = g.p(p)["pos"]
    g.cmd(f"spawn {BOMB} 0 {me[0]} {me[1]} {me[2] + 30} 0"); g.step(110)
    expect(not own(g, p)["wheel"], "the wheel stays up when hurt", g)
    g.cmd(f"quick {p} 0 1"); g.step(5)


@test
def egg_hatches_for_all(g):
    """Several players have the egg ready when it hatches."""
    setup(g); g.cmd("give 33")
    for p in range(1, g.nplayers + 1):
        g.cmd(f"quickinv {p} {p & 1} 23")
    g.cmd("setinv 23 34"); g.step(10)
    s = g.state()
    for p in range(1, g.nplayers + 1):
        expect(own(g, p, s)["quick"][p & 1] == 34, f"P{p} still holds the egg", g)


@every("hurt_and_knocked_down")
def hurt(g, p):
    s = g.state()
    before = list(s["health"])
    me = g.p(p, s)["pos"]
    g.cmd(f"spawn {BOMB} 0 {me[0]} {me[1]} {me[2] + 30} 0")
    g.step(110)
    after = g.state()["health"]
    expect(after[p - 1] < before[p - 1], f"not hurt by an explosion ({before} -> {after})", g)
    expect(all(after[i] == before[i] for i in range(g.nplayers) if i != p - 1), f"somebody else lost hearts ({before} -> {after})", g)


@test
def everybody_at_once(g):
    """All items, all players, at the same time, for a while."""
    s = setup(g, hearts=320)
    c = OPEN
    rng = random.Random(3)
    spread(g, c, 200)
    for r in range(80):
        for p in range(1, g.nplayers + 1):
            if r % 4 == 0:
                g.cmd(f"quick {p} 0 {rng.choice([0, 1, 2, 5, 6, 7, 9, 0xE, 0xF, 0x13, 0x14, 0x24])}")
            g.pad(p, rng.choice([0, L, L, B, A, R, Z, Z | A, CU]), rng.randint(-80, 80), rng.randint(-80, 80))
        g.step(6)
        for h in ("health", "health2", "health3", "health4"):
            g.cmd(f"sram {h} 320")
    for p in range(1, 5):
        g.pad(p); g.mash(p, B, 7 + p)
    g.wait(lambda s: free(s, g.nplayers), 900, 5, "everybody in control")


def hp(port):
    return "health" if port == 1 else f"health{port}"


def kill(g, ports):
    for _ in range(6):
        left = [p for p in ports if not g.p(p)["sf1"] & DEAD]
        if not left:
            return
        for p in left:
            me = g.p(p)["pos"]
            g.cmd(f"sram {hp(p)} 4")
            g.cmd(f"spawn {BOMB} 0 {me[0]} {me[1]} {me[2] + 12} 0")
        for _ in range(26):         # stop as soon as everybody is down
            g.step(5)
            if all(g.p(p)["sf1"] & DEAD for p in ports):
                return
    raise Fail(f"P{left} survive\n{brief(g.state())}")


def is_down(g, port, s=None):
    return bool(g.p(port, s)["sf1"] & DEAD)


def revive(g, helper, port, dy=0):
    """Walk up to the fallen one (here: be put next to them) and tap A."""
    b = g.p(port)["pos"]
    g.tp(helper, (b[0] + 40, b[1] + 5 + dy, b[2]), -0x4000)
    g.step(15)
    a = g.p(helper)["pos"]
    g.press(helper, A, 2, 3)
    act = g.p(helper)["act"]
    for _ in range(40):
        g.step(5)
        if not is_down(g, port):
            break
    else:
        raise Fail(f"P{helper} cannot help P{port} up\n{brief(g.state())}")
    expect(math.dist(a, g.p(helper)["pos"]) < 45, f"A made P{helper} do something else as well ({act})", g)


@test
def fallen_player_needs_help(g):
    """One player down: the others play on, the fallen one stays down until somebody taps A next to them."""
    for port in range(1, g.nplayers + 1):
        setup(g)
        spread(g, OPEN, 250)
        kill(g, [port])
        others = [p for p in range(1, g.nplayers + 1) if p != port]
        s = g.state()
        if s["gameOver"] or s["activeCamera"]:
            raise Fail(f"P{port} down stops the game for the others\n{brief(s)}")
        moves(g, others[0])
        g.mash(port, A | B, 5)                  # the fallen one cannot do it alone,
        for p in others:
            g.mash(p, A, 9)                     # nor does A from far away help
        g.step(500)
        g.release()
        expect(is_down(g, port) and g.state()["health"][port - 1] == 0, f"P{port} got up without help", g)
        expect(not g.state()["inCs"], "the others count as being in a cutscene", g)
        g.tp(others[-1], [v + d for v, d in zip(g.p(port)["pos"], (40, 5, 0))], -0x4000)
        g.step(30)
        g.shot(f"fallen_{port}")
        expect(is_down(g, port), "standing next to somebody is not enough", g)
        revive(g, others[-1], port)
        expect(g.state()["health"][port - 1] == 48, "wrong health after the revival", g)
        g.step(60)
        for p in range(1, g.nplayers + 1):
            moves(g, p)


@test
def fallen_player_next_area(g):
    """The party leaves while somebody is down: they come along, still down, and can be helped up there."""
    for down in ([2], [1], [1, 3]):
        setup(g)
        spread(g, OPEN, 250)
        down = [p for p in down if p <= g.nplayers]
        if len(down) == g.nplayers:
            continue
        kill(g, down)
        g.cmd(f"exitto {ENTR['LON_LON_RANCH_ENTRANCE']:x} 2")
        g.step(60)
        for _ in range(200):
            g.step(5)
            s = g.state()
            if s["play"] and s["scene"] == 0x63 and len(s["players"]) == g.nplayers and all(is_down(g, p, s) for p in down):
                break
        else:
            raise Fail(f"{down} not down in the next area\n{brief(s)}")
        g.step(120)
        expect(not g.state()["gameOver"], "game over on arrival", g)
        for p in down:
            revive(g, [q for q in range(1, g.nplayers + 1) if q not in down][0], p)
        g.step(60)
        for p in range(1, g.nplayers + 1):
            moves(g, p)


@test
def fallen_player_in_water(g):
    for port in (1, 2):
        setup(g, "LAKE_HYLIA_NORTH_EXIT")
        for p in range(1, g.nplayers + 1):
            g.tp(p, (-800 + p * 120, -1250, 4200), 0)
        g.step(120)
        s = g.state()
        expect(all(p["sf1"] & 0x8000000 for p in s["players"]), "test set-up: not in the water", g)
        g.cmd(f"sram {hp(port)} 0")
        g.step(120)
        expect(is_down(g, port), "did not go down", g)
        h = 3
        b = g.p(port)["pos"]
        g.tp(h, (b[0] + 40, g.p(h)["pos"][1], b[2]), -0x4000)
        g.step(30); g.shot(f"water_{port}")
        g.press(h, A, 2, 3)
        for _ in range(40):
            g.step(5)
            if not is_down(g, port):
                break
        expect(not is_down(g, port), "cannot be helped in the water", g)
        g.step(40)
        moves(g, port)


@test
def pause_while_player1_is_down(g):
    setup(g)
    spread(g, OPEN, 250)
    kill(g, [1])
    g.step(100)
    g.press(1, START, 2, 40)
    expect(g.state()["pause"], "the pause menu does not open", g)
    g.press(1, R, 2, 25); g.press(1, START, 2, 60)
    expect(not g.state()["pause"] and is_down(g, 1), "wrong state after the pause menu", g)
    revive(g, 2, 1)
    g.step(60); moves(g, 1)


@test
def everybody_dies_continue(g):
    setup(g)
    spread(g, OPEN, 250)
    kill(g, range(1, g.nplayers + 1))
    g.mash(1, A, 9)
    seen_over = False
    for i in range(400):
        g.step(5)
        s = g.state()
        seen_over = seen_over or bool(s["play"] and s["gameOver"])
        if s["play"] and i > 60 and free(s, g.nplayers) and all(h > 0 for h in s["health"][:g.nplayers]) and not s["gameOver"]:
            break
    else:
        raise Fail(f"no way back after the game over\n{brief(s)}")
    g.release()
    expect(seen_over, "no game over although everybody is down", g)
    for p in range(1, g.nplayers + 1):
        moves(g, p)


@test
def pause_menu(g):
    setup(g)
    for port in range(1, g.nplayers + 1):
        g.press(port, START, 2, 40)
        s = g.state()
        if not s["pause"]:
            if port == 1:
                raise Fail("START does not pause")
            continue
        for b in (R, R, R, R, Z, Z):
            g.press(port, b, 2, 25)
        g.press(port, START, 2, 60)
        idle(g, 1, 300, "after the pause menu")


@test
def chest_by_each_player(g):
    """A treasure chest in front of each player in turn (the map chest in the Deku Tree)."""
    for port in range(1, g.nplayers + 1):
        setup(g)                        # elsewhere first: leaving a scene saves its opened chests
        setup(g, "DEKU_TREE_ENTRANCE")
        c = [a for a in g.actors() if a["id"] == 10][0]
        y = c["yaw"] / 0x8000 * math.pi
        g.tp(port, (c["pos"][0] - math.sin(y) * 25, c["pos"][1] + 5, c["pos"][2] - math.cos(y) * 25), c["yaw"])
        g.step(25)
        if port == 2:
            g.shot("chest")
        g.press(port, A, 2, 30)
        if port == 2:
            g.step(160); g.shot("chest_open")
        s = g.state()
        for q in range(1, 5):
            g.mash(q, B, 7)
        got = False
        for _ in range(120):
            s = g.state()
            got = got or s["msgMode"] != 0
            if got and free(s, g.nplayers):
                break
            g.step(4)
        g.release()
        expect(got, f"P{port} does not open the chest", g)
        idle(g, port, 600, "after the chest")


@test
def void_out(g):
    """Falling out of the world brings a player back without the rest."""
    for port in range(1, g.nplayers + 1):
        s = setup(g)
        me = g.p(port, s)["pos"]
        g.tp(port, (me[0], -5000, me[2]))
        for _ in range(150):
            g.step(4)
            s = g.state()
            if free(s, g.nplayers) and g.p(port, s)["pos"][1] > -1500:
                break
        else:
            raise Fail(f"P{port} never comes back from the void\n{brief(s)}")
        moves(g, port)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work"); ap.add_argument("--players", type=int, default=4)
    ap.add_argument("--part", help="i/n: run every n-th test"); ap.add_argument("--only"); ap.add_argument("--user", action="store_true")
    a = ap.parse_args()
    names = a.only.split(",") if a.only else list(TESTS)
    if a.part:
        i, n = map(int, a.part.split("/")); names = names[i::n]
    os.makedirs(a.work, exist_ok=True)
    g, bad = None, 0
    for n in names:
        try:
            if g is None:
                cv = dict(USER_CVARS if a.user else {}); cv.setdefault(MP + "OriginalItemSystem", 1)
                g = Game(a.work + "/g", players=a.players, cvars=cv)
            TESTS[n](g)
            print("   " + n + ": ok", flush=True)
        except Exception as e:
            bad += 1
            print(f"!! {n}: {type(e).__name__} {str(e)[:2600]}", flush=True)
            try:
                g.shot("fail_" + n)
            except Exception:
                pass
            if isinstance(e, (Hang, Crash)) and "timeout waiting" not in str(e):
                g.close(); g = None
    if g:
        g.close()
    print(f"\n{len(names) - bad}/{len(names)} ok")


if __name__ == "__main__":
    main()
