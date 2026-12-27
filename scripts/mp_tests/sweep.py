#!/usr/bin/env python3
"""Loads every child-route entrance, checks all players get control, then runs random input on all pads.

usage: sweep.py WORKDIR [--players 4] [--frames 1200] [--jobs 3] [--seed 1] [--only 0xEE,0x0] [--build build-linux]
"""
import argparse, os, random, re, sys, traceback
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(__file__))
from sohmp import *

SCENES = """DEKU_TREE DODONGOS_CAVERN JABU_JABU DEKU_TREE_BOSS DODONGOS_CAVERN_BOSS JABU_JABU_BOSS LINKS_HOUSE
KOKIRI_FOREST KNOW_IT_ALL_BROS_HOUSE MIDOS_HOUSE TWINS_HOUSE SARIAS_HOUSE KOKIRI_SHOP LOST_WOODS SACRED_FOREST_MEADOW
HYRULE_FIELD HYRULE_CASTLE CASTLE_COURTYARD_GUARDS_DAY CASTLE_COURTYARD_ZELDA MARKET_DAY MARKET_NIGHT
MARKET_ENTRANCE_DAY MARKET_ENTRANCE_NIGHT BACK_ALLEY_DAY TEMPLE_OF_TIME TEMPLE_OF_TIME_EXTERIOR_DAY BAZAAR
SHOOTING_GALLERY BOMBCHU_BOWLING_ALLEY TREASURE_BOX_SHOP HAPPY_MASK_SHOP POTION_SHOP_MARKET BOMBCHU_SHOP
DOG_LADY_HOUSE MARKET_GUARD_HOUSE LON_LON_RANCH LON_LON_BUILDINGS STABLE KAKARIKO_VILLAGE
KAKARIKO_CENTER_GUEST_HOUSE IMPAS_HOUSE HOUSE_OF_SKULLTULA POTION_SHOP_KAKARIKO GRAVEYARD ROYAL_FAMILYS_TOMB
GRAVEKEEPERS_HUT REDEAD_GRAVE WINDMILL_AND_DAMPES_GRAVE GRAVE_WITH_FAIRYS_FOUNTAIN DEATH_MOUNTAIN_TRAIL GORON_CITY GORON_SHOP
DEATH_MOUNTAIN_CRATER GREAT_FAIRYS_FOUNTAIN_MAGIC GREAT_FAIRYS_FOUNTAIN_SPELLS ZORAS_RIVER ZORAS_DOMAIN ZORA_SHOP
ZORAS_FOUNTAIN LAKE_HYLIA LAKESIDE_LABORATORY FISHING_POND GERUDO_VALLEY FAIRYS_FOUNTAIN""".split()


def entrances():
    out, idx = [], 0
    for l in open(REPO + "/soh/include/tables/entrance_table.h"):
        m = re.search(r"DEFINE_ENTRANCE\((\w+), SCENE_(\w+), *(\d+)", l)
        if not m:
            continue
        # layer 0 only: groups of entrances share a base name; later layers end in _<spawn>_<layer>
        out.append((idx, m[1], m[2], int(m[3])))
        idx += 1
    seen, res = set(), []
    for i, n, sc, sp in out:
        if sc in SCENES and (sc, sp) not in seen:
            seen.add((sc, sp))
            res.append((i, n, sc))
    return res


def setup(g, n):
    g.cmd("sram equip_sword 1"); g.cmd("sram equip_shield 1"); g.cmd("sram rupees 99")
    for item in ITEMS_CHILD:
        g.cmd(f"give {item}")
    for port in range(1, n + 1):
        g.cmd(f"quick {port} 0 {random.choice([0, 1, 2, 6, 14])}")
        g.cmd(f"quick {port} 1 {random.choice([0, 1, 2, 6, 14, 20])}")


# ITEM_STICK NUT BOMB_BAG_20 BULLET_BAG_30 SLINGSHOT BOOMERANG OCARINA_FAIRY BOMBCHU BOTTLE
ITEMS_CHILD = [0x8A, 0x8C, 0x4D, 0x47, 0x06, 0x0E, 0x07, 0x09, 0x14]


def monkey(g, rng, frames, n):
    t = 0
    while t < frames:
        for p in range(1, n + 1):
            b = 0
            for bit, pr in ((A, .25), (B, .3), (Z, .2), (R, .12), (L, .25), (CU, .04), (CD, .12), (CL, .12),
                            (CR, .12), (DU, .05), (DD, .05)):
                if rng.random() < pr:
                    b |= bit
            ang = rng.random()
            x, y = (0, 0) if ang < .2 else (rng.randint(-80, 80), rng.randint(-80, 80))
            if ang > .6:
                x, y = rng.choice([(0, 80), (80, 0), (-80, 0), (0, -80), (56, 56), (-56, 56)])
            g.pad(p, b, x, y)
        k = rng.randint(2, 14)
        g.step(k)
        t += k
    g.release()


def one(job, args, res):
    ents, w = job
    g = None
    for idx, name, sc in ents:
        rng = random.Random(f"{args.seed}-{idx}")
        stage = "boot"
        try:
            if g is None:
                g = Game(f"{args.work}/w{w}", build=args.build, players=args.players)
                g.step(5)
            stage = "load"
            g.cmd("newsave")
            g.start(idx, 0)
            s = g.control(1500)
            stage = "check"
            bad = [p["port"] for p in s["players"] if p["pos"][1] < -5000]
            if bad:
                raise AssertionError(f"players {bad} fell out: {brief(s)}")
            setup(g, args.players)
            g.step(20)
            if args.shots:
                os.replace(g.shot("x"), f"{args.work}/{idx:03x}_{name}.png")
            stage = "monkey"
            monkey(g, rng, args.frames, args.players)
            stage = "recover"
            g.cvar(MP + "PlayerCount", args.players)
            for port, f in ((1, "health"), (2, "health2"), (3, "health3"), (4, "health4")):
                g.cmd(f"sram {f} 48")
            s = g.control(3000)
            res.append((idx, name, "ok", ""))
        except (Crash, Hang, AssertionError) as e:
            kind = type(e).__name__
            res.append((idx, name, f"{kind} in {stage}", str(e)))
            print(f"!! {idx:#x} {name}: {kind} in {stage}\n{str(e)[:1800]}\n", flush=True)
            if g:
                try:
                    if kind != "Crash" and "no reply" not in str(e):
                        g.shot(f"fail_{idx:x}")
                except Exception:
                    pass
                g.close()
            g = None
    if g:
        g.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work")
    ap.add_argument("--players", type=int, default=4)
    ap.add_argument("--frames", type=int, default=1200)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--seed", default="1")
    ap.add_argument("--only", default="")
    ap.add_argument("--build", default="build-linux")
    ap.add_argument("--shots", action="store_true")
    args = ap.parse_args()
    args.work = os.path.abspath(args.work)
    os.makedirs(args.work, exist_ok=True)
    e = entrances()
    if args.only:
        want = {int(x, 16) for x in args.only.split(",")}
        e = [x for x in e if x[0] in want]
    res = []
    with ThreadPoolExecutor(args.jobs) as ex:
        list(ex.map(lambda j: one(j, args, res), [(e[i::args.jobs], i) for i in range(args.jobs)]))
    ok = sum(r[2] == "ok" for r in res)
    print(f"{ok}/{len(res)} ok")
    for r in sorted(res):
        if r[2] != "ok":
            print(f"  {r[0]:#x} {r[1]}: {r[2]}")
    sys.exit(ok != len(res))


if __name__ == "__main__":
    main()
