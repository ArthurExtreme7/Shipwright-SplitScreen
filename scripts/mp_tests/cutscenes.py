#!/usr/bin/env python3
"""Plays every cutscene between the new-game intro and the Master Sword and checks that

 * it really starts, plays to its end and never freezes or crashes,
 * afterwards every player exists, stands on solid ground and can walk.

usage: cutscenes.py WORKDIR [--players 4] [--jobs 3] [--only name,name] [--noise] [--user] [--list]
  --noise  players 2-4 press random buttons while the cutscene plays
  --user   use the quick menu / second item slot / area loading options
A contact sheet of each cutscene is written to WORKDIR/<name>.png
"""
import argparse, json, math, os, random, re, sys, traceback
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sohmp import *
from sweep import ITEMS_CHILD

ENTR = {}
for _l in open(REPO + "/soh/include/tables/entrance_table.h"):
    _m = re.search(r"DEFINE_ENTRANCE\(ENTR_(\w+),", _l)
    if _m:
        ENTR[_m[1]] = len(ENTR)

SONG_PLAYBACK = 0x1B
SONGS = {6: [CD, CR, CL] * 2, 7: [CU, CL, CR] * 2, 8: [CL, CU, CR] * 2, 9: [CR, CD, CU] * 2,
         10: [CR, A, CD] * 2, 11: [A, CD, CU] * 2}
SARIA, EPONA, LULLABY, SUN, TIME, STORMS = 6, 7, 8, 9, 10, 11
ACT = dict(BOX=0xA, GREAT_FAIRY=0xB, KING_DODONGO=0x27, GOHMA=0x28, TREEMOUTH=0x3E, BREAKWALL=0x59, JABU=0x5A, WARP=0x5D,
           SWORD=0x6C, TALON=0x84, GUARD=0xB3, DARUNIA=0x98, RUTO=0xA1, IMPA=0xA9, BARINADE=0xBA, MALON=0xE7,
           OCARINA=0xF1, TAG=0x12E, SARIA=0x146, OWL=0x14D, WINDMILL=0x153, KING_ZORA=0x164, MIDO=0x16D, ZELDA=0x1D3)
KOKIRI_SWORD, DEKU_SHIELD = 0x3B, 0x3E
EMERALD, RUBY, SAPPHIRE, LETTER, FAIRY_OCARINA, OOT = 0x6C, 0x6D, 0x6E, 0x22, 0x07, 0x08


class Fail(Exception):
    pass


USER_CVARS = {MP + k: 1 for k in ("SecondaryPlayersLoadAreas", "RadialQuickItemMenu", "SecondItemSlot")}


def _real_settings():
    """The gameplay settings of the real config (only read), so that --user plays the way the game is really played."""
    def walk(o, pre):
        for k, v in o.items():
            if isinstance(v, dict):
                walk(v, f"{pre}{k}.")
            elif isinstance(v, (int, float)) and "TunicColor" not in pre and "Teleport" not in k:
                USER_CVARS[pre + k] = v
    try:
        c = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../build-linux/soh/shipofharkinian.json")))["CVars"]
    except (OSError, ValueError, KeyError):
        return
    for group in ("gEnhancements", "gCheats"):
        walk(c.get(group, {}), group + ".")
    for k in ("PlayerCount", "SplitScreen"):
        USER_CVARS.pop(MP + k, None)


_real_settings()


class Ctx:
    def __init__(self, g, work, name, n, noise, rng):
        self.g, self.work, self.name, self.n, self.noise, self.rng = g, work, name, n, noise, rng
        self.shots, self.frames, self.log = [], 0, []

    # ---- set up
    def new(self, ent, cs=0, age=1, evt=(), items=(), scenes_clear=True, before=None):
        g = self.g
        g.release(); g.step(5); g.cmd("newsave")
        for e in evt:
            g.cmd(f"evt {e:x} 1")
        if before:
            before()
        g.start(ENTR[ent] if isinstance(ent, str) else ent, cs, age)
        for i in items:
            g.cmd(f"give {i}")

    def control(self, limit=1500):
        s = self.g.control(limit)
        self.g.step(5)
        return s

    def actor(self, id, n=0, cat=-1):
        a = self.g.actors(cat, ACT.get(id, id))
        if len(a) <= n:
            raise Fail(f"test set-up: no actor {id} here")
        return a[n]

    def front(self, port, a, dist=60, yaw_off=0, dy=0):
        """Put a player in front of an actor, looking at it."""
        y = (a["yaw"] + yaw_off) / 0x8000 * math.pi
        pos = (a["pos"][0] + math.sin(y) * dist, a["pos"][1] + dy, a["pos"][2] + math.cos(y) * dist)
        yaw = (a["yaw"] + yaw_off + 0x8000) & 0xFFFF
        self.g.tp(port, pos, yaw - 0x10000 if yaw >= 0x8000 else yaw)

    def face(self, port, pos, a):
        yaw = int(math.atan2(a["pos"][0] - pos[0], a["pos"][2] - pos[2]) / math.pi * 0x8000)
        self.g.tp(port, pos, max(-0x8000, min(0x7FFF, yaw)))

    # ---- play
    def snap(self):
        if len(self.shots) < 36:
            self.shots.append(self.g.shot(f"{self.name}_{len(self.shots)}"))

    def song(self, song, port=1):
        g = self.g
        for p in range(1, 5):
            g.mash(p); g.pad(p)
        g.step(4)
        for b in SONGS[song]:
            g.pad(port, b); g.step(4); g.pad(port); g.step(4)
        for _ in range(80):     # B would cancel the ocarina
            s = g.state()
            if not s["msgMode"] or s["csState"] or s["msgMode"] == SONG_PLAYBACK:
                break
            g.step(3)

    def watch(self, limit=9000, need_cs=True, every=240, done=None, port=1, songs=True, b_only=True):
        """Play until everybody is back in control (or done(state))."""
        g, seen, still, last, n, calm, taken = self.g, False, 0, None, 0, 0, 0
        mashing, self.b_only = False, b_only     # A would start the next conversation right away
        while True:
            s = g.state()
            if not s["play"]:
                g.step(3); n += 3
                if n > limit:
                    raise Fail("never came back to the game")
                continue
            seen = seen or s["csState"] != 0 or (need_cs == "cam" and s["activeCamera"] != 0) or (
                need_cs == "text" and s["msgMode"] != 0)
            for p in s["players"]:
                if any(math.isnan(v) for v in p["pos"]) or p["pos"][1] < -20000:
                    raise Fail(f"P{p['port']} fell out of the world: {brief(s)}")
            if s["msgMode"] == SONG_PLAYBACK and songs and 0xF <= s["ocaAction"] <= 0x1A:
                self.song(s["ocaAction"] - 0xF, port); mashing = False; n += 48
                self.log.append(f"played song {s['ocaAction'] - 0xF}")
                g.step(20)
                continue
            if done and done(s):
                break
            if free(s, self.n) and (seen or not need_cs):
                calm += 1
                if calm >= 8:
                    break
            else:
                calm = 0
            if n // every >= taken:
                taken += 1
                self.snap()
            if not mashing:
                for p in range(1, self.n + 1):
                    if p == 1 or not self.noise:
                        g.mash(p, B if self.b_only else A | B, 7 + p)
                mashing = True
            if self.noise:
                for p in range(2, self.n + 1):
                    b = 0
                    for bit in (A, B, Z, R, L, CL, CD, CR, DU, DD, DL, DR):
                        if self.rng.random() < .15:
                            b |= bit
                    g.pad(p, b, self.rng.randint(-80, 80), self.rng.randint(-80, 80))
            key = (s["scene"], s["csFrames"], s["msgMode"], s["textId"], s["transMode"], s["activeCamera"],
                   tuple(tuple(round(v) for v in p["pos"]) for p in s["players"]))
            still = still + 3 if key == last else 0
            last = key
            if n > limit or still > 900:
                self.snap()
                raise Fail(("froze" if still > 900 else f"not over after {n} frames") + f": {brief(s)}"
                           + ("" if seen else "\n   (and no cutscene was seen)"))
            g.step(3); n += 3
        self.frames += n
        g.release(); g.step(10)
        if need_cs and not seen:
            raise Fail("cutscene never started")
        self.snap()
        return g.state()

    def check(self):
        """Everybody can walk."""
        for p in self.g.state()["players"]:     # somebody may be looking around (C-up)
            if p["sf1"] & 0x100000:
                self.g.press(p["port"], A, 2, 15)
        g = self.g
        g.release()
        for p in g.state()["players"]:          # or have the ocarina out
            if p["act"] == "Player_Action_8084E3C4":
                g.press(p["port"], B, 2, 40)
        s = g.wait(lambda s: free(s, self.n), 900, 3, "all players in control after the cutscene")
        stuck = []
        for port in range(1, self.n + 1):
            for x, y in ((0, 80), (0, -80), (80, 0), (-80, 0)):
                a = g.p(port)
                g.pad(port, 0, x, y); g.step(12); g.pad(port); g.step(6)
                b = g.p(port)
                if b is None or a is None:
                    break
                if math.dist(a["pos"], b["pos"]) > 8:
                    break
            else:
                stuck.append(port)
            if g.state()["csState"] or g.state()["transTrigger"]:
                break       # walked into the next exit / cutscene, so walking works
        if stuck:
            raise Fail(f"players {stuck} cannot move: {brief(g.state())}")

    def sheet(self, title):
        from PIL import Image, ImageDraw
        if not self.shots:
            return
        ims = [Image.open(p).convert("RGB").resize((320, 240)) for p in self.shots]
        cols = min(6, len(ims)); rows = (len(ims) + cols - 1) // cols
        out = Image.new("RGB", (cols * 320, rows * 240 + 16))
        for i, im in enumerate(ims):
            out.paste(im, ((i % cols) * 320, 16 + i // cols * 240))
        ImageDraw.Draw(out).text((4, 2), title, fill="white")
        out.save(f"{self.work}/{self.name}.png")
        for p in self.shots:
            os.unlink(p)


TESTS = {}


def test(f):
    TESTS[f.__name__] = f
    return f


def scene_cs(name, ent, cs=0, evt=(), items=(), limit=9000, age=1, **kw):
    def f(c):
        c.new(ent, cs, age, evt, items)
        c.watch(limit, **kw)
        c.check()
    f.__name__ = name
    TESTS[name] = f


# ---- cutscenes that belong to an entrance, in the order of the journey
scene_cs("intro_new_game", "LINKS_HOUSE_CHILD_SPAWN", 0xFFF1, limit=16000)
scene_cs("links_house_exit_saria", "KOKIRI_FOREST_OUTSIDE_LINKS_HOUSE")
scene_cs("deku_tree_first_entry", "DEKU_TREE_ENTRANCE")
scene_cs("emerald_and_deku_tree_death", "KOKIRI_FOREST_0", 0xFFF1, items=[EMERALD], limit=16000)
scene_cs("lost_woods_bridge_fairy_ocarina", "LOST_WOODS_BRIDGE_EAST_EXIT", 0, evt=[0x7, 0x9], items=[EMERALD])
scene_cs("hyrule_field_first_entry_owl", "HYRULE_FIELD_WOODED_EXIT", evt=[0x7, 0x9], items=[EMERALD])
scene_cs("kakariko_first_entry", "KAKARIKO_VILLAGE_FRONT_GATE")
scene_cs("graveyard_first_entry", "GRAVEYARD_ENTRANCE")
scene_cs("castle_first_entry", "CASTLE_GROUNDS_SOUTH_EXIT")
scene_cs("death_mountain_first_entry", "DEATH_MOUNTAIN_TRAIL_BOTTOM_EXIT")
scene_cs("goron_city_first_entry", "GORON_CITY_UPPER_EXIT")
scene_cs("crater_first_entry", "DEATH_MOUNTAIN_CRATER_UPPER_EXIT")
scene_cs("ruby_darunia", "DEATH_MOUNTAIN_TRAIL_BOTTOM_EXIT", 0xFFF1, items=[RUBY], limit=12000)
scene_cs("zoras_domain_first_entry", "ZORAS_DOMAIN_ENTRANCE")
scene_cs("zoras_fountain_first_entry", "ZORAS_FOUNTAIN_TUNNEL_EXIT")
scene_cs("jabu_first_entry", "JABU_JABU_ENTRANCE")
scene_cs("sapphire_ruto", "ZORAS_FOUNTAIN_JABU_JABU_BLUE_WARP", 0xFFF0, items=[SAPPHIRE], limit=12000)
scene_cs("lake_hylia_first_entry", "LAKE_HYLIA_NORTH_EXIT")
scene_cs("gerudo_valley_first_entry", "GERUDO_VALLEY_EAST_EXIT")
scene_cs("lon_lon_first_entry", "LON_LON_RANCH_ENTRANCE")
scene_cs("zelda_escape", "HYRULE_FIELD_PAST_BRIDGE_SPAWN", 0xFFF1, items=[EMERALD, RUBY, SAPPHIRE], evt=[0x80, 0x82],
         limit=14000)
scene_cs("temple_of_time_first_entry", "TEMPLE_OF_TIME_ENTRANCE")
scene_cs("zelda_legend_of_triforce", "CUTSCENE_MAP_0", 0xFFF7, limit=20000)


# ---- cutscenes started by doing something
def deku_tree(c, port, answer_yes):
    c.new("KOKIRI_FOREST_OUTSIDE_DEKU_TREE", evt=[0x4, 0xC], items=[KOKIRI_SWORD, DEKU_SHIELD])
    c.control()
    m = c.actor("TREEMOUTH")
    c.face(port, (3640, -140, -800), m)
    c.g.step(30)
    for _ in range(4):        # Z-targeting the tree starts it
        c.g.pad(port, Z); c.g.step(6); c.g.pad(port); c.g.step(10)
        if c.g.state()["csState"]:
            break
    c.watch()
    c.check()


@test
def deku_tree_opens_mouth(c): deku_tree(c, 1, True)


@test
def deku_tree_opens_mouth_p2(c): deku_tree(c, 2, True)


@test
def deku_tree_greets(c):
    c.new("KOKIRI_FOREST_OUTSIDE_DEKU_TREE", evt=[0x4], items=[KOKIRI_SWORD, DEKU_SHIELD])
    c.watch()
    c.check()


def boss(ent, id, name, evt_intro):
    def intro(c):
        c.new(ent, items=ITEMS_CHILD + [KOKIRI_SWORD, DEKU_SHIELD])
        c.g.cmd("sram healthCapacity 320"); c.g.cmd("sram health 320")
        c.control(3000)
        b = c.actor(id)
        c.boss = b
        return b
    return intro


def talk(c, port, a, dist=60, tries=10, **kw):
    """Walk up and press A until the conversation starts."""
    g = c.g
    for k in range(tries):
        c.front(port, a, dist, **kw)
        g.step(8)
        g.press(port, A, 2, 8)
        s = g.state()
        if s["csState"] or s["msgMode"] or s["transTrigger"]:
            return
    raise Fail(f"P{port} could not talk to actor {a['id']:#x}: {brief(g.state())}")


def courtyard(c, port):
    c.new("CASTLE_COURTYARD_ZELDA_0")
    c.control()
    z = c.actor("ZELDA")
    talk(c, port, z, 50)
    # goes through the legend cutscene map and back to the courtyard
    c.watch(40000)
    c.check()


@test
def zelda_meeting(c): courtyard(c, 1)


@test
def zelda_meeting_p2(c): courtyard(c, 2)


@test
def impa_lullaby(c):
    c.new("CASTLE_COURTYARD_ZELDA_0", evt=[0x40], items=[FAIRY_OCARINA, LETTER])
    c.watch(12000)
    c.check()


@test
def saria_song(c):
    c.new("SACRED_FOREST_MEADOW_SOUTH_EXIT", evt=[0x40, 0x59, 0x7, 0x9], items=[FAIRY_OCARINA, LETTER, EMERALD])
    c.control()
    s = c.actor("SARIA")
    c.g.tp(1, (s["pos"][0], s["pos"][1] + 5, -2240), -0x8000)
    c.watch(12000)
    c.check()


def darunia(c, port, song):
    c.new("GORON_CITY_DARUNIA_ROOM_EXIT", evt=[0xA6, 0x40, 0x59, 0x57],
          items=[FAIRY_OCARINA, LETTER, EMERALD, 0x60, 0x62])
    c.control()
    d = c.actor("DARUNIA")
    c.front(port, d, 70)
    c.g.step(20)
    c.g.cmd(f"cbtn 1 {FAIRY_OCARINA}")
    if port == 1:
        c.g.press(1, CL, 2, 40)
    else:
        c.g.cvar(MP + "OriginalItemSystem", 0)
        c.g.press(port, CL, 2, 40)
    c.g.step(30)
    c.snap()
    c.song(song, port)
    c.watch(12000)
    c.check()


@test
def darunia_dance(c): darunia(c, 1, SARIA)


@test
def darunia_wrong_song(c): darunia(c, 1, LULLABY)


@test
def dodongos_cavern_wall(c):
    c.new("DODONGOS_CAVERN_ENTRANCE", items=ITEMS_CHILD)
    c.control()
    w = [a for a in c.g.actors(-1, ACT["BREAKWALL"]) if (a["params"] >> 13) & 3 == 0][0]
    c.front(2, w, 160)
    c.g.cmd(f"spawn {0x10} 0 {w['pos'][0]} {w['pos'][1] + 10} {w['pos'][2]} 0")
    c.watch(3000)
    c.check()


@test
def jabu_swallow(c):
    c.new("ZORAS_FOUNTAIN_TUNNEL_EXIT", evt=[0xB7, 0x33], items=[0x14, 0x19])
    c.control()
    c.g.tp(1, (-1560, 60, -43), 0x4000)
    c.g.step(10)
    c.g.cmd("cbtn 1 25")
    c.g.press(1, CL, 2, 60)
    c.watch(6000)
    c.check()


@test
def song_of_time(c):
    c.new("HYRULE_FIELD_16", evt=[0xA0, 0x80, 0x82], items=[EMERALD, RUBY, SAPPHIRE, FAIRY_OCARINA])
    c.watch(12000)
    c.check()


@test
def drawbridge_zelda_flees(c):
    c.new("HYRULE_FIELD_WOODED_EXIT", evt=[0xA0, 0x40], items=[EMERALD, RUBY, SAPPHIRE, FAIRY_OCARINA])
    c.control()
    c.g.tp(1, (0, 0, 1400), -0x8000)
    c.watch(16000)
    c.check()


def owl_camera(c, port):
    """After talking to the owl the camera has to come back by itself, not when the safety release kicks in."""
    c.new("CASTLE_GROUNDS_SOUTH_EXIT")
    c.control()
    o = c.actor(0x14D)
    c.g.tp(port, (o["pos"][0] + 150, o["pos"][1], o["pos"][2] + 150), 0)
    closed, text = None, False
    for n in range(0, 2400, 3):
        c.g.step(3); s = c.g.state()
        if n % 120 == 0:
            c.snap()
        owl = s["textId"] == 0x206A and s["msgMode"] != 0
        for p in range(1, c.n + 1):
            c.g.mash(p, B, 7 + p); c.g.pad(p, 0, 0, -80 if owl else 0)
        text = text or s["msgMode"] != 0
        if text and not s["msgMode"]:
            closed = n if closed is None else closed
            if free(s, c.n):
                break
        else:
            closed = None
    else:
        raise Fail(f"the owl never ends: {brief(s)}")
    c.frames = n
    c.log.append(f"camera back {n - closed} frames after the text")
    if n - closed > 300:
        raise Fail(f"the camera took {n - closed} frames to come back")
    c.check()


for _p in (1, 2, 3, 4):
    TESTS[f"owl_hyrule_castle_p{_p}"] = lambda c, p=_p: owl_camera(c, p)


@test
def door_of_time_p1_down(c):
    """A story scene starts while player 1 lies on the ground: they get up for it."""
    c.new("TEMPLE_OF_TIME_ENTRANCE", evt=[0xA7, 0x43, 0xA9], items=[EMERALD, RUBY, SAPPHIRE, OOT, 0x64])
    c.control()
    g = c.g
    t = c.actor("TAG")
    g.cmd("sram health 0"); g.step(120)
    if not g.p(1)["sf1"] & 0x80:
        raise Fail("test set-up: P1 is not down")
    g.tp(2, (t["pos"][0], t["pos"][1], t["pos"][2] + 40), -0x8000)
    g.step(10)
    g.cmd(f"quick 2 0 {OOT}"); g.step(2)
    g.press(2, L, 2, 60)
    c.snap()
    c.song(TIME, 2)
    c.watch(9000)
    c.check()


@test
def door_of_time(c):
    c.new("TEMPLE_OF_TIME_ENTRANCE", evt=[0xA7, 0x43, 0xA9], items=[EMERALD, RUBY, SAPPHIRE, OOT, 0x64])
    c.control()
    t = c.actor("TAG")
    c.g.tp(1, (t["pos"][0], t["pos"][1], t["pos"][2] + 40), -0x8000)
    c.g.step(10)
    c.g.cmd(f"cbtn 1 {OOT}")
    c.g.press(1, CL, 2, 60)
    c.snap()
    c.song(TIME)
    c.watch(9000)
    c.check()


@test
def master_sword(c):
    c.new("TEMPLE_OF_TIME_ENTRANCE", evt=[0xA7, 0x43, 0xA9, 0x4B], items=[EMERALD, RUBY, SAPPHIRE, OOT, 0x64])
    c.control()
    c.g.cmd("room 0"); c.g.step(15); c.g.cmd("roomdone")
    c.g.tp(1, (0, 0, 700), -0x8000)
    c.g.pad(1, 0, 0, 80); c.g.step(60); c.g.pad(1)
    c.watch(3000)         # the sword is shown on entering
    sw = c.actor("SWORD")
    for _ in range(8):
        c.g.tp(1, (sw["pos"][0], sw["pos"][1], sw["pos"][2] + 45), -0x8000)
        c.g.step(8)
        c.g.press(1, A, 2, 12)
        if c.g.state()["csState"]:
            break
    c.watch(30000)
    s = c.g.state()
    c.log.append(f"ended as entrance {s['entrance']:#x}")
    c.check()


def fight(c, ent, boss, port, trigger=None):
    """Boss intro, the fight for a while, the death scene and the blue warp."""
    g = c.g
    c.new(ent, items=ITEMS_CHILD + [KOKIRI_SWORD, DEKU_SHIELD])
    for h in ("healthCapacity", "health", "health2", "health3", "health4"):
        g.cmd(f"sram {h} 320")
    if trigger:
        c.control(3000)
        trigger(c, port)
    c.watch(9000, need_cs="cam")
    c.log.append("intro")
    if boss == "KING_DODONGO":
        in_arena(c)
    for _ in range(60):     # everybody runs around and attacks during the fight
        for p in range(1, c.n + 1):
            g.pad(p, c.rng.choice([0, A, B, B, Z, R]), c.rng.randint(-80, 80), c.rng.randint(-80, 80))
        g.step(6)
    g.release()
    for h in ("health", "health2", "health3", "health4"):
        g.cmd(f"sram {h} 320")
    c.snap()
    if not g.actors(-1, ACT[boss]):
        raise Fail(f"{boss} is gone after the fight: {brief(g.state())}")
    g.cmd("bossdeath")
    c.watch(9000)
    c.log.append("death scene")
    return g.state()


def blue_warp(c, port, limit=20000):
    w = c.actor("WARP")
    sc = c.g.state()["scene"]
    c.g.step(120)
    c.g.tp(port, (w["pos"][0], w["pos"][1], w["pos"][2]), 0)
    c.watch(limit, need_cs=False, every=45, done=lambda s: s["scene"] != sc)
    c.log.append("warp")
    c.watch(limit)
    c.check()


def gohma(c, port):
    def look_up(c, port):
        c.g.tp(port, (150, -480, 350), -0x7000)
        c.g.step(20)
        c.g.wait(lambda s: not s["inCs"], 600, 5, "the door to close")
        # Gohma waits on the ceiling until somebody looks at her
        c.face(port, (0, -640, -100), c.actor("GOHMA"))
        c.g.step(10)
        c.g.press(port, CU, 2, 20)
        for _ in range(60):
            c.g.pad(port, 0, 0, -80); c.g.step(5)
            if c.g.state()["activeCamera"]:
                break
        c.g.pad(port)
    fight(c, "DEKU_TREE_BOSS_ENTRANCE", "GOHMA", port, look_up)
    blue_warp(c, port)


@test
def gohma_fight_and_emerald(c): gohma(c, 1)


@test
def gohma_fight_and_emerald_p2(c): gohma(c, 2)


def dodongo(c, port):
    def drop(c, port):
        c.g.tp(port, (-890, -1523, -3304), 0)
    fight(c, "DODONGOS_CAVERN_BOSS_ENTRANCE", "KING_DODONGO", port, drop)
    blue_warp(c, port)


@test
def king_dodongo_fight_and_ruby(c): dodongo(c, 1)


@test
def king_dodongo_fight_and_ruby_p2(c): dodongo(c, 2)


def in_arena(c):
    """Everybody stands in King Dodongo's arena, not burning (the test drops one player at the edge of the lava)."""
    s = c.g.state()
    if any(p["pos"][1] > -1400 for p in s["players"]) or max(s["health"][:c.n]) - min(s["health"][:c.n]) > 8:
        raise Fail(f"not everybody is safely in the arena: {brief(s)}")


@test
def king_dodongo_second_visit(c):
    """Back after losing: the short intro."""
    g = c.g
    c.new("DODONGOS_CAVERN_BOSS_ENTRANCE", evt=[0x71], items=ITEMS_CHILD + [KOKIRI_SWORD, DEKU_SHIELD])
    c.control(3000)
    g.tp(1, (-890, -1523, -3304), 0)
    c.watch(9000, need_cs="cam")
    in_arena(c)
    c.check()


@test
def king_dodongo_hands_full(c):
    """Everybody is in the middle of something when the intro starts, player 1 lies on the ground."""
    g = c.g
    for what in ("bombs", "fallen", "jump"):
        c.new("DODONGOS_CAVERN_BOSS_ENTRANCE", items=ITEMS_CHILD + [KOKIRI_SWORD, DEKU_SHIELD, 2, 2])
        for h in ("healthCapacity", "health", "health2", "health3", "health4"):
            g.cmd(f"sram {h} 320")
        c.control(3000)
        if what == "fallen":
            g.cmd("sram health 0"); g.step(120)
            if not g.p(1)["sf1"] & 0x80:
                raise Fail("test set-up: P1 is not down")
            g.tp(2, (-890, -1523, -3304), 0)
            for _ in range(600):
                g.step(5)
                s = g.state()
                if s["activeCamera"]:
                    break
            else:
                raise Fail(f"no intro with P1 down {brief(s)}")
            g.wait(lambda s: s["activeCamera"] == 0 and not s["inCs"], 4000, 10, "the end of the intro")
            c.snap()
            if any(p["pos"][1] > -1400 for p in g.state()["players"]):
                raise Fail(f"somebody is left up there: {brief(g.state())}")
            continue
        for p in range(1, c.n + 1):
            g.cmd(f"quick {p} 0 2")
        g.step(2)
        for p in range(1, c.n + 1):
            g.pad(p, L)
        g.step(3); g.release(); g.step(12)
        for p in range(1, c.n + 1) if what == "jump" else (1,):
            g.tp(p, (-890 + p * 60, -1200, -3304), 0)
        c.watch(9000, need_cs="cam")
        c.check()


def barinade(c, port):
    fight(c, "JABU_JABU_BOSS_ENTRANCE", "BARINADE", port)
    blue_warp(c, port)


@test
def barinade_fight_and_sapphire(c): barinade(c, 1)


@test
def barinade_fight_and_sapphire_p2(c): barinade(c, 2)


scene_cs("suns_song", "ROYAL_FAMILYS_TOMB_1", items=[FAIRY_OCARINA])


def fairy(name, ent):
    def f(c):
        c.new(ent, evt=[0x59], items=[FAIRY_OCARINA, 0x60])
        c.control()
        play_ocarina(c, (-22, 10, -770), LULLABY)
        c.watch(9000)
        c.check()
    f.__name__ = name
    TESTS[name] = f


def play_ocarina(c, pos, song, port=1, yaw=-0x8000, item=FAIRY_OCARINA):
    if pos:
        c.g.tp(port, pos, yaw)
    c.g.step(20)
    c.g.cmd(f"cbtn 1 {item}")
    c.g.press(port, CL, 2, 60)
    c.snap()
    c.song(song, port)


fairy("great_fairy_magic", "GREAT_FAIRYS_FOUNTAIN_MAGIC_DMT")


@test
def castle_guards_catch_player(c):
    c.new("CASTLE_COURTYARD_GUARDS_DAY_0")
    c.control()
    a = c.g.actors(-1, 0x8F)
    if not a:
        raise Fail("test set-up: no guard")
    c.front(2, a[0], 60)
    c.watch(4000, need_cs=False, done=lambda s: s["scene"] != 0x45 and not s["transMode"])
    c.check()


@test
def zoras_river_waterfall(c):
    c.new("ZORAS_RIVER_WATERFALL_EXIT", evt=[0x59], items=[FAIRY_OCARINA, 0x60])
    c.control()
    t = [a for a in c.g.actors(-1, ACT["TAG"]) if (a["params"] >> 10) & 0x3F == 1]
    if not t:
        raise Fail("test set-up: no waterfall tag")
    play_ocarina(c, t[0]["pos"], LULLABY)
    c.watch(6000, need_cs=False)
    if c.g.cmd("evtget 39").strip() != "1":
        raise Fail("the waterfall did not open")
    c.check()


def show_item(c, port, a, item, dist=60):
    """Stand in front of somebody and hold an item out to them (the item button, in talking range)."""
    c.front(port, a, dist)
    c.g.cmd(f"quick {port} 0 {item}")
    c.g.step(10)
    c.g.press(port, Z, 10, 30)      # camera behind the player: some people only react when they are in view
    c.g.press(port, L, 2, 20)


def malon_epona(c, port):
    """Somebody else than the player closest to her at first takes the ocarina out."""
    c.new("LON_LON_RANCH_ENTRANCE", evt=[0x14, 0x15, 0x16, 0x59], items=[FAIRY_OCARINA])
    c.g.cmd("sram time 32768"); c.control()
    m = c.actor("MALON")
    for k in range(48):                 # she listens to people right next to her; the foal pushes them around
        c.front(port, m, 34 + 4 * (k % 3), yaw_off=(k // 3) * 0x1000); c.g.step(12)
        if c.g.p(port)["sf2"] & 0x800000:
            break
    else:
        raise Fail("test set-up: no room next to Malon")
    c.g.cmd(f"quick {port} 0 {FAIRY_OCARINA}")
    c.g.press(port, L, 2, 40)
    if c.g.state()["textId"] != 0x2061:
        raise Fail(f"P{port} cannot start the song with Malon: {brief(c.g.state())}")
    c.watch(9000, port=port)
    if not c.g.state()["questItems"] & (1 << 13):
        raise Fail("Epona's Song not learned")
    c.check()


def gate_guard(c, port):
    c.new("KAKARIKO_VILLAGE_FRONT_GATE", evt=[0xA1], items=[0x23])
    c.control()
    show_item(c, port, c.actor("GUARD"), 0x23)
    c.watch(3000, need_cs="text")
    c.check()


def king_zora(c, port):
    c.new("ZORAS_DOMAIN_ENTRANCE", evt=[0xA3], items=[0x1B])
    c.control()
    c.g.cmd("room 0"); c.g.step(15); c.g.cmd("roomdone"); c.g.step(5)
    k = c.actor("KING_ZORA")
    c.g.tp(1, (k["pos"][0], k["pos"][1], k["pos"][2] + 180), -0x8000); c.g.step(20)
    for d in (300, 320, 280):
        show_item(c, port, k, 0x1B, d)
        if c.g.state()["msgMode"]:
            break
    c.watch(6000, need_cs="text")
    c.check()


def owl(c, port, ent, evt):
    c.new(ent, evt=[evt])
    c.control()
    o = c.actor("OWL")
    c.g.cmd("sram magic 48")        # the owl on Death Mountain only flies people who met the Great Fairy
    c.front(port, o, 80); c.g.step(30)
    for _ in range(20):
        if c.g.state()["msgMode"] or c.g.state()["csState"]:
            break
        c.g.press(port, A, 2, 8)
    c.watch(9000, b_only=True, need_cs="text")
    c.g.step(100)                   # take-off
    c.watch(9000, need_cs=False)
    c.check()


def ruto(c, port):
    c.new("JABU_JABU_ENTRANCE", evt=[0xA9], items=ITEMS_CHILD + [KOKIRI_SWORD, DEKU_SHIELD])
    c.control()
    c.g.cmd("room 2"); c.g.step(15); c.g.cmd("roomdone"); c.g.step(5)
    r = c.actor("RUTO")
    c.face(port, (r["pos"][0], r["pos"][1] + 10, r["pos"][2] + 130), r)
    c.g.step(20)
    c.g.pad(port, 0, 0, 80); c.g.step(15); c.g.pad(port)
    c.watch(9000)
    c.check()


def buy(c, port):
    c.new("KOKIRI_SHOP_0", items=[KOKIRI_SWORD])
    c.g.cmd("sram rupees 90")
    c.control()
    c.g.tp(port, (0, 0, 10), -0x8000); c.g.step(10)
    before = c.g.state()["rupees"]
    c.g.press(port, A, 2, 50)
    if not c.g.state()["msgMode"]:
        raise Fail(f"P{port} cannot talk to the shopkeeper: {brief(c.g.state())}")
    c.snap()
    for k in range(40):
        s = c.g.state()
        if s["rupees"] < before:
            break
        if s["textId"] == 0x83:     # "Shop around by moving the stick"
            c.g.pad(port, 0, 80, 0); c.g.step(5); c.g.pad(port); c.g.step(40)       # over to the Deku Shield
            c.snap()
        c.g.press(port, A, 2, 25)
    c.snap()
    if c.g.state()["rupees"] >= before:
        raise Fail(f"P{port} bought nothing: {brief(c.g.state())}")
    c.watch(3000, need_cs=False)
    c.check()


for _n in (1, 2):
    _x = "" if _n == 1 else f"_p{_n}"
    TESTS["gate_guard_letter" + _x] = lambda c, n=_n: gate_guard(c, n)
    TESTS["king_zora_ruto_letter" + _x] = lambda c, n=_n: king_zora(c, n)
    TESTS["owl_flight_death_mountain" + _x] = lambda c, n=_n: owl(c, n, "DEATH_MOUNTAIN_TRAIL_BOTTOM_EXIT", 0xA4)
    TESTS["owl_flight_lake_hylia" + _x] = lambda c, n=_n: owl(c, n, "LAKE_HYLIA_NORTH_EXIT", 0xAB)
    TESTS["ruto_meeting" + _x] = lambda c, n=_n: ruto(c, n)
    TESTS["malon_epona" + _x] = lambda c, n=_n: malon_epona(c, n)
    TESTS["shop_purchase" + _x] = lambda c, n=_n: buy(c, n)


def run(job, args, res):
    names, w = job
    g = None
    for name in names:
        rng = random.Random(f"{args.seed}-{name}")
        c = None
        try:
            if g is None:
                cv = dict(USER_CVARS) if args.user else {}
                cv.setdefault(MP + "OriginalItemSystem", 1)
                g = Game(f"{args.work}/w{w}", build=args.build, players=args.players, cvars=cv)
                g.step(5)
            c = Ctx(g, args.work, name, args.players, args.noise, rng)
            TESTS[name](c)
            out = (name, "ok", f"{c.frames} frames " + "; ".join(c.log))
        except (Crash, Hang, Fail) as e:
            out = (name, type(e).__name__.upper(), str(e))
        except Exception:
            out = (name, "TEST BUG", traceback.format_exc())
        res.append(out)
        if c:
            try:
                c.sheet(f"{name}: {out[1]}")
            except Exception as e:
                print("sheet", e)
        print(f"{'  ' if out[1] == 'ok' else '!!'} {name}: {out[1]} {out[2]}", flush=True)
        if out[1] not in ("ok",) and g is not None:
            g.close(); g = None
    if g:
        g.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work"); ap.add_argument("--players", type=int, default=4)
    ap.add_argument("--jobs", type=int, default=3); ap.add_argument("--only", default="")
    ap.add_argument("--seed", default="1"); ap.add_argument("--build", default="build-linux")
    ap.add_argument("--noise", action="store_true"); ap.add_argument("--user", action="store_true")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    args.work = os.path.abspath(args.work)
    if args.list:
        print("\n".join(TESTS)); return
    os.makedirs(args.work, exist_ok=True)
    names = [n for n in TESTS if not args.only or n in args.only.split(",")]
    res = []
    with ThreadPoolExecutor(args.jobs) as ex:
        for f in [ex.submit(run, (names[i::args.jobs], i), args, res) for i in range(args.jobs)]:
            f.result()
    bad = [r for r in res if r[1] != "ok"]
    print(f"\n{len(res) - len(bad)}/{len(res)} ok")
    for r in bad:
        print(" ", r[0], r[1])
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
