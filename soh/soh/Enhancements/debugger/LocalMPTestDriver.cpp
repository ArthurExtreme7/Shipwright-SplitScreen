
#if defined(__linux__)

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sstream>
#include <string>
#include <vector>

#include <libultraship/bridge.h>
#include <libultraship/libultraship.h>
#include <fast/Fast3dWindow.h>
#include <fast/interpreter.h>

#include "soh/OTRGlobals.h"
#include "soh/ShipInit.hpp"
#include "LocalMPTestDriver.h"

extern "C" {
#include "variables.h"
#include "functions.h"
#include "macros.h"
extern PlayState* gPlayState;
void Play_Init(GameState* thisx);
void Sram_InitDebugSave(void);
void Sram_InitNewSave(void);
GetItemEntry ItemTable_Retrieve(int16_t getItemID);
void BossGoma_SetupDefeated(Actor* thisx, PlayState* play);
void BossDodongo_SetupDeathCutscene(Actor* thisx);
void BossVa_SetupBodyDeath(Actor* thisx, PlayState* play);
void BossVa_SetupSupportCut(Actor* thisx, PlayState* play);
void BossVa_SetupZapperDeath(Actor* thisx, PlayState* play);
void Play_Main(GameState* thisx);
}

namespace {

struct Mash {
    u16 mask = 0;
    s32 period = 0;
};

FILE* sCmd = nullptr;
FILE* sOut = nullptr;
bool sChecked = false;
bool sActive = false;
s32 sStepsLeft = 0;
u32 sFrame = 0;
OSContPad sPads[4];
Mash sMash[4];
GameState* sGameState = nullptr;

void Reply(const std::string& text) {
    fputs(text.c_str(), sOut);
    fputs("\n.\n", sOut);
    fflush(sOut);
}

PlayState* GetPlay(GameState* gs) {
    return ((gs != nullptr) && (gs->main == Play_Main)) ? (PlayState*)gs : nullptr;
}

Player* FindPlayer(PlayState* play, int port) {
    for (Actor* a = play->actorCtx.actorLists[ACTORCAT_PLAYER].head; a != nullptr; a = a->next) {
        if (a->id == ACTOR_PLAYER && ((Player*)a)->controllerPort == port) {
            return (Player*)a;
        }
    }
    return nullptr;
}

std::string StateJson(GameState* gs) {
    std::ostringstream o;
    PlayState* play = GetPlay(gs);

    o << "{\"frame\":" << sFrame << ",\"play\":" << (play != nullptr ? "true" : "false")
      << ",\"main\":" << (uintptr_t)gs->main;
    if (play == nullptr) {
        o << "}";
        return o.str();
    }
    o << ",\"ammo\":[";
    for (int i = 0; i < 16; i++) {
        o << (i ? "," : "") << (int)gSaveContext.inventory.ammo[i];
    }
    o << "],\"upgrades\":" << gSaveContext.inventory.upgrades;
    o << ",\"inv\":[";
    for (int i = 0; i < 24; i++) {
        o << (i ? "," : "") << (int)gSaveContext.inventory.items[i];
    }
    o << "],\"own\":["; // what belongs to each player
    for (int port = 1; port <= 4; port++) {
        Player* p = FindPlayer(play, port);
        o << (port > 1 ? "," : "") << "{\"magic\":" << Magic_GetAmountForPort(port)
          << ",\"magicState\":" << (p ? Magic_GetStateForPlayer(p) : -1) << ",\"nayru\":" << *Magic_GetNayrusLoveTimer(port)
          << ",\"lens\":" << LocalMP_IsLensActiveForPort(port)
          << ",\"quick\":[" << (int)Interface_GetQuickItemForPortAndSlot(port, 0) << ","
          << (int)Interface_GetQuickItemForPortAndSlot(port, 1)
          << "],\"slot\":" << Interface_GetQuickItemSelectedSlotForPort(port)
          << ",\"wheel\":" << Interface_IsRadialQuickMenuHoldingPlayer(play, port) << "}";
    }
    o << "],\"lens\":" << (int)play->actorCtx.lensActive << ",\"fw\":[" << gSaveContext.fw.set << ","
      << gSaveContext.fw.pos.x << "," << gSaveContext.fw.pos.y << "," << gSaveContext.fw.pos.z << ","
      << gSaveContext.fw.roomIndex << "," << gSaveContext.fw.entranceIndex << "]";
    o << ",\"scene\":" << play->sceneNum << ",\"room\":" << (int)play->roomCtx.curRoom.num
      << ",\"prevRoom\":" << (int)play->roomCtx.prevRoom.num << ",\"roomStatus\":" << (int)play->roomCtx.status
      << ",\"entrance\":" << gSaveContext.entranceIndex << ",\"csIndex\":" << gSaveContext.cutsceneIndex
      << ",\"csState\":" << (int)play->csCtx.state << ",\"csFrames\":" << play->csCtx.frames
      << ",\"gameplayFrames\":" << play->gameplayFrames << ",\"activeCamera\":" << play->activeCamera
      << ",\"transTrigger\":" << (int)play->transitionTrigger << ",\"transMode\":" << (int)play->transitionMode
      << ",\"nextEntrance\":" << play->nextEntranceIndex << ",\"msgMode\":" << (int)play->msgCtx.msgMode
      << ",\"endType\":" << (int)play->msgCtx.textboxEndType << ",\"yreg31\":" << (int)YREG(31)
      << ",\"ocaAction\":" << (int)play->msgCtx.ocarinaAction << ",\"ocaMode\":" << (int)play->msgCtx.ocarinaMode << ",\"textId\":" << play->msgCtx.textId << ",\"pause\":" << (int)play->pauseCtx.state
      << ",\"gameOver\":" << (int)play->gameOverCtx.state << ",\"health\":[" << gSaveContext.health << ","
      << gSaveContext.health2 << "," << gSaveContext.health3 << "," << gSaveContext.health4
      << "],\"healthCap\":" << gSaveContext.healthCapacity << ",\"rupees\":" << gSaveContext.rupees
      << ",\"questItems\":" << gSaveContext.inventory.questItems << ",\"equipment\":" << gSaveContext.inventory.equipment
      << ",\"day\":" << gSaveContext.dayTime << ",\"inCs\":" << Play_InCsMode(play)
      << ",\"gallery\":" << (int)play->shootingGalleryStatus << ",\"bowling\":" << (int)play->bombchuBowlingStatus
      << ",\"game\":" << (LocalMP_GetMinigamePlayer(play) ? (int)LocalMP_GetMinigamePlayer(play)->controllerPort : 0)
      << ",\"cams\":[";
    for (int i = 0; i < NUM_CAMS; i++) {
        Camera* c = play->cameraPtrs[i];
        if (i) {
            o << ",";
        }
        if (c == nullptr) {
            o << "null";
            continue;
        }
        int port = 0;
        if (c->player != nullptr) {
            for (int p = 1; p <= 4; p++) {
                if (FindPlayer(play, p) == c->player) {
                    port = p;
                }
            }
        }
        o << "{\"port\":" << port << ",\"status\":" << c->status << ",\"setting\":" << c->setting
          << ",\"mode\":" << c->mode << ",\"data\":" << c->camDataIdx << ",\"eye\":[" << c->eye.x << "," << c->eye.y
          << "," << c->eye.z << "],\"at\":[" << c->at.x << "," << c->at.y << "," << c->at.z << "]}";
    }
    o << "],\"players\":[";
    bool first = true;
    for (Actor* a = play->actorCtx.actorLists[ACTORCAT_PLAYER].head; a != nullptr; a = a->next) {
        if (a->id != ACTOR_PLAYER) {
            continue;
        }
        Player* p = (Player*)a;
        if (!first) {
            o << ",";
        }
        first = false;
        o << "{\"port\":" << (int)p->controllerPort << ",\"alive\":" << (a->update != nullptr ? 1 : 0) << ",\"pos\":["
          << a->world.pos.x << "," << a->world.pos.y << "," << a->world.pos.z << "],\"yaw\":" << a->shape.rot.y
          << ",\"room\":" << (int)a->room << ",\"sf1\":" << p->stateFlags1 << ",\"sf2\":" << p->stateFlags2
          << ",\"sf3\":" << (int)p->stateFlags3 << ",\"csAction\":" << (int)p->csAction
          << ",\"action\":" << (uintptr_t)p->actionFunc << ",\"speed\":" << p->linearVelocity
          << ",\"bg\":" << a->bgCheckFlags << ",\"floorY\":" << a->floorHeight << ",\"flags\":" << a->flags
          << ",\"item\":" << (int)p->itemAction << ",\"heldItem\":" << (int)p->heldItemAction
          << ",\"held\":" << (p->heldActor ? p->heldActor->id : -1) << ",\"getItem\":" << p->getItemId
          << ",\"interact\":" << (p->interactRangeActor ? p->interactRangeActor->id : -1)
          << ",\"focus\":" << (p->focusActor ? p->focusActor->id : -1)
          << ",\"talk\":" << (p->talkActor ? p->talkActor->id : -1) << ",\"unk6AD\":" << (int)p->unk_6AD
          << ",\"doorType\":" << (int)p->doorType << ",\"scale\":" << a->scale.x
          << ",\"navi\":" << (p->naviActor ? 1 : 0) << ",\"mask\":" << (int)p->currentMask
          << ",\"shown\":" << (int)p->unk_862 << "}";
    }
    o << "]}";
    return o.str();
}

std::string ActorsJson(PlayState* play, int cat) {
    std::ostringstream o;
    bool first = true;
    o << "[";
    for (int i = 0; i < ACTORCAT_MAX; i++) {
        if (cat >= 0 && i != cat) {
            continue;
        }
        for (Actor* a = play->actorCtx.actorLists[i].head; a != nullptr; a = a->next) {
            if (!first) {
                o << ",";
            }
            first = false;
            o << "{\"cat\":" << i << ",\"id\":" << a->id << ",\"params\":" << a->params << ",\"pos\":["
              << a->world.pos.x << "," << a->world.pos.y << "," << a->world.pos.z << "],\"yaw\":" << a->shape.rot.y
              << ",\"room\":" << (int)a->room << ",\"hp\":" << (int)a->colChkInfo.health << ",\"ptr\":" << (uintptr_t)a
              << ",\"upd\":" << (uintptr_t)a->update << ",\"drawn\":" << (int)a->isDrawn << ",\"flags\":" << a->flags
              << ",\"textId\":" << a->textId << "}";
        }
    }
    o << "]";
    return o.str();
}

void StartPlay(GameState* gs, int entrance, int cs, int age) {
    gSaveContext.gameMode = GAMEMODE_NORMAL;
    gSaveContext.entranceIndex = entrance;
    // The running scene still gets one update, so hand the cutscene to the next one like an exit does.
    gSaveContext.cutsceneIndex = 0;
    gSaveContext.nextCutsceneIndex = cs;
    gSaveContext.linkAge = age;
    if (gPlayState != nullptr && gs == &gPlayState->state) {
        // The closing scene writes these back into the new save.
        gPlayState->linkAgeOnLoad = age;
        gPlayState->actorCtx.flags = {};
    }
    if (gPlayState != nullptr && gs == &gPlayState->state) {
        for (Actor* a = gPlayState->actorCtx.actorLists[ACTORCAT_ITEMACTION].head; a != nullptr; a = a->next) {
            if (a->id == ACTOR_MAGIC_DARK) {
                Actor_Kill(a); // would go on counting in the new save
            }
        }
    }
    gSaveContext.nayrusLoveTimer = 0;
    gSaveContext.respawnFlag = 0;
    gSaveContext.respawn[RESPAWN_MODE_DOWN].entranceIndex = ENTR_LOAD_OPENING;
    gSaveContext.seqId = (u8)NA_BGM_DISABLED;
    gSaveContext.natureAmbienceId = 0xFF;
    gSaveContext.showTitleCard = true;
    gSaveContext.forceRisingButtonAlphas = gSaveContext.unk_13E8 = gSaveContext.unk_13EA = gSaveContext.unk_13EC = 0;
    for (int i = 0; i < ARRAY_COUNT(gSaveContext.buttonStatus); i++) {
        gSaveContext.buttonStatus[i] = BTN_ENABLED;
    }
    gs->running = false;
    SET_NEXT_GAMESTATE(gs, Play_Init, PlayState);
}

bool Shot(const std::string& path) {
    auto wnd = std::dynamic_pointer_cast<Fast::Fast3dWindow>(Ship::Context::GetInstance()->GetWindow());
    auto intp = wnd->GetInterpreterWeak().lock();
    u32 w = intp->mCurDimensions.width;
    u32 h = intp->mCurDimensions.height;
    u32 stride = (w + 1) & ~1; // glReadPixels packs rows to 4 bytes
    std::vector<u16> px(stride * h);
    if (!intp->mRendersToFb) {
        return false;
    }
    intp->mRapi->ReadFramebufferToCPU(intp->mGameFb, w, h, px.data());
    FILE* f = fopen(path.c_str(), "wb");
    if (f == nullptr) {
        return false;
    }
    fprintf(f, "P6\n%u %u\n255\n", w, h);
    std::vector<u8> row(w * 3);
    for (u32 y = 0; y < h; y++) {
        for (u32 x = 0; x < w; x++) {
            u16 c = px[y * stride + x];
            row[x * 3] = ((c >> 11) & 31) << 3;
            row[x * 3 + 1] = ((c >> 6) & 31) << 3;
            row[x * 3 + 2] = ((c >> 1) & 31) << 3;
        }
        fwrite(row.data(), 1, row.size(), f);
    }
    fclose(f);
    return true;
}

// Returns true when the command resumes the game.
bool HandleCommand(GameState* gs, const std::string& line) {
    std::istringstream in(line);
    std::string cmd;
    in >> cmd;
    PlayState* play = GetPlay(gs);

    if (cmd == "step") {
        in >> sStepsLeft;
        return true;
    } else if (cmd == "pad") {
        int port, sx, sy;
        u32 buttons;
        in >> port >> std::hex >> buttons >> std::dec >> sx >> sy;
        sPads[port - 1] = {};
        sPads[port - 1].button = buttons;
        sPads[port - 1].stick_x = sx;
        sPads[port - 1].stick_y = sy;
    } else if (cmd == "mash") {
        int port, period;
        u32 buttons;
        in >> port >> std::hex >> buttons >> std::dec >> period;
        sMash[port - 1].mask = buttons;
        sMash[port - 1].period = period;
    } else if (cmd == "cvar") {
        std::string name;
        std::string v;
        in >> name >> v;
        if (v.find('.') != std::string::npos) {
            CVarSetFloat(name.c_str(), strtof(v.c_str(), nullptr));
        } else {
            CVarSetInteger(name.c_str(), atoi(v.c_str()));
        }
        ShipInit::Init(name); // options that hook into the game
    } else if (cmd == "newsave") {
        int debug = 0;
        in >> debug;
        if (debug) {
            Sram_InitDebugSave();
        } else {
            Sram_InitNewSave();
        }
        Interface_ResetExtraItemData();
        gSaveContext.fileNum = 2;
        gSaveContext.linkAge = 1;
        gSaveContext.dayTime = 0x6AAB;
        gSaveContext.magicLevel = 0;
        gSaveContext.health2 = gSaveContext.health3 = gSaveContext.health4 = gSaveContext.health;
        memset(gSaveContext.playerName, 0x0A, 8);
    } else if (cmd == "start") {
        int entrance, cs, age;
        in >> std::hex >> entrance >> cs >> std::dec >> age;
        StartPlay(gs, entrance, cs, age);
    } else if (cmd == "exitto" && play) {
        // Same thing an exit does: normal transition from the running scene.
        int entrance, type;
        in >> std::hex >> entrance >> std::dec >> type;
        play->nextEntranceIndex = entrance;
        play->transitionTrigger = TRANS_TRIGGER_START;
        play->transitionType = type;
    } else if (cmd == "state") {
        Reply(StateJson(gs));
        return false;
    } else if (cmd == "sounds" && play) {
        // what the sound engine is playing, for whom, and how far away it thinks that is
        std::string r = "[";
        for (int b = 0; b < 7; b++) {
            for (int c = 0; c < gChannelsPerBank[gSfxChannelLayout][b]; c++) {
                u8 idx = gActiveSounds[b][c].entryIndex;
                if (idx == 0xFF) {
                    continue;
                }
                SoundBankEntry* e = &gSoundBanks[b][idx];
                int port = 0;
                for (int p = 1; p <= 4; p++) {
                    Player* pl = FindPlayer(play, p);
                    if (pl != nullptr && e->posX == &pl->actor.projectedPos.x) {
                        port = p;
                    }
                }
                if (r.size() > 1) {
                    r += ",";
                }
                r += "[" + std::to_string(port) + "," + std::to_string(e->sfxId) + "," +
                          std::to_string(e->dist) + "," + std::to_string(e->vol ? *e->vol : 1.0f) + "]";
            }
        }
        r += "]";
        Reply(r);
        return false;
    } else if (cmd == "actors" && play) {
        int cat = -1;
        in >> cat;
        Reply(ActorsJson(play, cat));
        return false;
    } else if (cmd == "tp" && play) {
        int port, yaw;
        Vec3f pos;
        in >> port >> pos.x >> pos.y >> pos.z >> yaw;
        Player* p = FindPlayer(play, port);
        if (p == nullptr) {
            Reply("err noplayer");
            return false;
        }
        p->actor.world.pos = p->actor.home.pos = p->actor.prevPos = pos;
        p->actor.world.rot.y = p->actor.shape.rot.y = p->yaw = yaw;
        p->linearVelocity = p->actor.speedXZ = 0.0f;
        p->actor.velocity.y = 0.0f;
        p->fallStartHeight = pos.y;
    } else if (cmd == "walls" && play) {
        // walls <mask>: scene walls with one of these wall flags (2 ladder, 8 climbable, 0x30 crawlspace):
        // centre, lowest and highest y, normal
        unsigned mask;
        in >> std::hex >> mask;
        CollisionHeader* col = play->colCtx.colHeader;
        std::ostringstream o;
        o << "[";
        bool first = true;
        for (int i = 0; i < col->numPolygons; i++) {
            CollisionPoly* poly = &col->polyList[i];
            unsigned flags = func_80041DB8(&play->colCtx, poly, BGCHECK_SCENE);
            if (!(flags & mask)) {
                continue;
            }
            Vec3f v[3];
            CollisionPoly_GetVerticesByBgId(poly, BGCHECK_SCENE, &play->colCtx, v);
            o << (first ? "" : ",") << "[" << flags << "," << (MIN(MIN(v[0].x, v[1].x), v[2].x) + MAX(MAX(v[0].x, v[1].x), v[2].x)) / 2 << ","
              << (MIN(MIN(v[0].z, v[1].z), v[2].z) + MAX(MAX(v[0].z, v[1].z), v[2].z)) / 2 << ","
              << MIN(MIN(v[0].y, v[1].y), v[2].y) << "," << MAX(MAX(v[0].y, v[1].y), v[2].y) << ","
              << poly->normal.x / 32767.0f << "," << poly->normal.z / 32767.0f << "]";
            first = false;
        }
        o << "]";
        Reply(o.str());
        return false;
    } else if (cmd == "trans" && play) {
        // The doors and room borders of the scene: id, params, position, yaw, room in front, room behind
        std::ostringstream o;
        o << "[";
        for (int i = 0; i < play->transiActorCtx.numActors; i++) {
            TransitionActorEntry* e = &play->transiActorCtx.list[i];
            o << (i ? "," : "") << "[" << (abs(e->id) & 0x1FFF) << "," << e->params << "," << e->pos.x << ","
              << e->pos.y << "," << e->pos.z << "," << e->rotY << "," << (int)e->sides[0].room << ","
              << (int)e->sides[1].room << "]";
        }
        o << "]";
        Reply(o.str());
        return false;
    } else if (cmd == "roomof" && play) {
        // Everybody belongs to this room now.
        int room;
        in >> room;
        for (Actor* a = play->actorCtx.actorLists[ACTORCAT_PLAYER].head; a != nullptr; a = a->next) {
            a->room = room;
        }
    } else if (cmd == "clear" && play) {
        // The enemies of this room are beaten.
        int room;
        in >> room;
        Flags_SetClear(play, room);
    } else if (cmd == "floor" && play) {
        // floor <x> <y> <z>: height of the ground below and of the water surface there
        Vec3f pos;
        in >> pos.x >> pos.y >> pos.z;
        CollisionPoly* poly;
        s32 bg;
        f32 water = -32000.0f;
        WaterBox* box;
        f32 y = BgCheck_EntityRaycastFloor3(&play->colCtx, &poly, &bg, &pos);
        WaterBox_GetSurface1(play, &play->colCtx, pos.x, pos.z, &water, &box);
        std::ostringstream o;
        o << "[" << y << "," << water << "]";
        Reply(o.str());
        return false;
    } else if (cmd == "give" && play) {
        int item;
        in >> item;
        Item_Give(play, item);
    } else if (cmd == "getitem" && play) {
        // Full "item get" sequence for one player.
        int port, gi;
        in >> port >> gi;
        Player* p = FindPlayer(play, port);
        Reply(p && GiveItemEntryWithoutActor(play, ItemTable_Retrieve(gi)) ? "ok" : "err");
        return false;
    } else if (cmd == "evt") {
        int flag, v;
        in >> std::hex >> flag >> v;
        if (v) {
            Flags_SetEventChkInf(flag);
        } else {
            Flags_UnsetEventChkInf(flag);
        }
    } else if (cmd == "infset") {
        int flag;
        in >> std::hex >> flag;
        Flags_SetInfTable(flag);
    } else if (cmd == "evtget") {
        int flag;
        in >> std::hex >> flag;
        Reply(Flags_GetEventChkInf(flag) ? "1" : "0");
        return false;
    } else if (cmd == "switch" && play) {
        int flag, v;
        in >> std::hex >> flag >> v;
        if (v) {
            Flags_SetSwitch(play, flag);
        } else {
            Flags_UnsetSwitch(play, flag);
        }
    } else if (cmd == "switchget" && play) {
        int flag;
        in >> std::hex >> flag;
        Reply(Flags_GetSwitch(play, flag) ? "1" : "0");
        return false;
    } else if (cmd == "sram") {
        // sram <field> <value>
        std::string field;
        int v;
        in >> field >> v;
        if (field == "health") {
            gSaveContext.health = v;
        } else if (field == "health2") {
            gSaveContext.health2 = v;
        } else if (field == "health3") {
            gSaveContext.health3 = v;
        } else if (field == "health4") {
            gSaveContext.health4 = v;
        } else if (field == "healthCapacity") {
            gSaveContext.healthCapacity = v;
        } else if (field == "magic" && play) {
            gSaveContext.isMagicAcquired = true;
            gSaveContext.magicLevel = 0;
            gSaveContext.magicFillTarget = v;
            LocalMP_RestoreOtherPlayers(play, true);
        } else if (field == "rupees") {
            gSaveContext.rupees = v;
        } else if (field == "quest") {
            gSaveContext.inventory.questItems |= v;
        } else if (field == "time") {
            gSaveContext.dayTime = v;
            gSaveContext.skyboxTime = v;
        } else if (field == "equip_sword") {
            gSaveContext.inventory.equipment |= OWNED_EQUIP_FLAG(EQUIP_TYPE_SWORD, v - 1);
            gSaveContext.equips.buttonItems[0] = ITEM_SWORD_KOKIRI + v - 1;
            Inventory_ChangeEquipment(EQUIP_TYPE_SWORD, v);
            if (play) {
                Player_SetEquipmentData(play, FindPlayer(play, 1));
            }
        } else if (field == "equip_shield") {
            gSaveContext.inventory.equipment |= OWNED_EQUIP_FLAG(EQUIP_TYPE_SHIELD, v - 1);
            Inventory_ChangeEquipment(EQUIP_TYPE_SHIELD, v);
            if (play) {
                Player_SetEquipmentData(play, FindPlayer(play, 1));
            }
        } else if (field == "keys" && play) {
            gSaveContext.inventory.dungeonKeys[gSaveContext.mapIndex] = v;
        } else if (field == "bosskey" && play) {
            gSaveContext.inventory.dungeonItems[gSaveContext.mapIndex] |= 1;
        } else {
            Reply("err field");
            return false;
        }
    } else if (cmd == "quick" && play) {
        // quick <port> <slot> <item> : assign a per-player quick item
        int port, slot, item;
        in >> port >> slot >> item;
        Interface_SetQuickItemForPortAndSlot(play, port, slot, item, SLOT(item));
    } else if (cmd == "quickinv" && play) {
        // quickinv <port> <slot> <inventory slot> : ready whatever is in that place of the item screen
        int port, slot, inv;
        in >> port >> slot >> inv;
        Interface_SetQuickItemForPortAndSlot(play, port, slot, gSaveContext.inventory.items[inv], inv);
    } else if (cmd == "setinv") {
        int inv, item;
        in >> inv >> item;
        gSaveContext.inventory.items[inv] = item;
    } else if (cmd == "setammo") {
        int item, n;
        in >> item >> n;
        AMMO(item) = n;
    } else if (cmd == "cbtn" && play) {
        int btn, item;
        in >> btn >> item;
        gSaveContext.equips.buttonItems[btn] = item;
        gSaveContext.equips.cButtonSlots[btn - 1] = SLOT(item);
        Interface_LoadItemIcon1(play, btn);
    } else if (cmd == "spawn" && play) {
        int id, params;
        float x, y, z;
        int yaw;
        in >> id >> params >> x >> y >> z >> yaw;
        Actor* a = Actor_Spawn(&play->actorCtx, play, id, x, y, z, 0, yaw, 0, params);
        Reply(std::to_string((uintptr_t)a));
        return false;
    } else if (cmd == "killcat" && play) {
        int cat;
        in >> cat;
        for (Actor* a = play->actorCtx.actorLists[cat].head; a != nullptr; a = a->next) {
            Actor_Kill(a);
        }
    } else if (cmd == "hit" && play) {
        // hit <ptr> : leave the actor with one hit point.
        uintptr_t ptr;
        in >> ptr;
        ((Actor*)ptr)->colChkInfo.health = 1;
    } else if (cmd == "bossdeath" && play) {
        // The moment a boss takes the last hit.
        for (Actor* a = play->actorCtx.actorLists[ACTORCAT_BOSS].head; a != nullptr; a = a->next) {
            if (a->id == ACTOR_BOSS_GOMA) {
                BossGoma_SetupDefeated(a, play);
            } else if (a->id == ACTOR_BOSS_DODONGO) {
                BossDodongo_SetupDeathCutscene(a);
            } else if (a->id == ACTOR_BOSS_VA && a->params == -1) {
                // By now its supports would be cut and its arms and jellyfish gone
                for (Actor* b = play->actorCtx.actorLists[ACTORCAT_BOSS].head; b != nullptr; b = b->next) {
                    if (b->id != ACTOR_BOSS_VA || b->params < 0 || b->params >= 19) {
                        continue;
                    }
                    if (b->params < 3) {
                        BossVa_SetupSupportCut(b, play);
                    } else if (b->params < 6) {
                        BossVa_SetupZapperDeath(b, play);
                    } else {
                        Actor_Kill(b);
                    }
                }
                BossVa_SetupBodyDeath(a, play);
            } else {
                continue;
            }
            break;
        }
    } else if (cmd == "room" && play) {
        // Load a dungeon room the way a door does.
        int room;
        in >> room;
        func_8009728C(play, &play->roomCtx, room);
    } else if (cmd == "roomdone" && play) {
        func_80097534(play, &play->roomCtx);
    } else if (cmd == "moveactor" && play) {
        uintptr_t ptr;
        Vec3f pos;
        in >> ptr >> pos.x >> pos.y >> pos.z;
        ((Actor*)ptr)->world.pos = pos;
    } else if (cmd == "peek") {
        uintptr_t ptr;
        int size;
        in >> ptr >> size;
        long long v = 0;
        memcpy(&v, (void*)ptr, size);
        Reply(std::to_string(v));
        return false;
    } else if (cmd == "poke") {
        uintptr_t ptr;
        int size;
        long long v;
        in >> ptr >> size >> v;
        memcpy((void*)ptr, &v, size);
    } else if (cmd == "shot") {
        std::string path;
        in >> path;
        Reply(Shot(path) ? "ok" : "err");
        return false;
    } else if (cmd == "quit") {
        Reply("ok");
        _exit(0);
    } else {
        Reply("err unknown " + cmd);
        return false;
    }
    Reply("ok");
    return false;
}

} // namespace

extern "C" s32 LocalMPTest_IsActive(void) {
    return sActive;
}

extern "C" void LocalMPTest_OverridePads(OSContPad* pads) {
    if (!sActive) {
        return;
    }
    for (int i = 0; i < 4; i++) {
        pads[i] = sPads[i];
        if (sMash[i].period > 0 && (sFrame % sMash[i].period) == 0) {
            pads[i].button |= sMash[i].mask;
        }
    }
}

extern "C" void LocalMPTest_OnFrame(GameState* gameState) {
    if (!sChecked) {
        sChecked = true;
        const char* dir = getenv("SOH_MP_TEST_DIR");
        if (dir != nullptr) {
            sCmd = fopen((std::string(dir) + "/cmd").c_str(), "r");
            sOut = fopen((std::string(dir) + "/out").c_str(), "w");
            sActive = (sCmd != nullptr) && (sOut != nullptr);
        }
    }
    if (!sActive) {
        return;
    }

    sFrame++;
    if (sStepsLeft > 0) {
        sStepsLeft--;
        if (sStepsLeft > 0) {
            return;
        }
        Reply("ok");
    }

    char buf[1024];
    while (fgets(buf, sizeof(buf), sCmd) != nullptr) {
        std::string line(buf);
        while (!line.empty() && (line.back() == '\n' || line.back() == '\r')) {
            line.pop_back();
        }
        if (line.empty()) {
            continue;
        }
        if (HandleCommand(gameState, line)) {
            return;
        }
    }
    _exit(0); // the script went away
}

#else

#include "LocalMPTestDriver.h"

extern "C" s32 LocalMPTest_IsActive(void) {
    return 0;
}
extern "C" void LocalMPTest_OverridePads(OSContPad* pads) {
}
extern "C" void LocalMPTest_OnFrame(GameState* gameState) {
}

#endif
