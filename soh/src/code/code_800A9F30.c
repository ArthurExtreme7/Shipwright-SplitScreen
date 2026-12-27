#include "global.h"

// One for each player.
UnkRumbleStruct D_80160FD0[4];

void func_800A9F30(PadMgr* a, s32 b) {
    u8 rumbleEnable[4];
    s32 soloPort = LocalMP_GetSoloPort();
    s32 port;

    // TODO: Workaround for rumble being too long. Implement os thread functions.
    // Game logic runs at 20hz but input thread runs at 60 hertz, so we call this 3 times
    for (int i = 0; i < 3; i++) {
        for (port = 0; port < 4; port++) {
            func_800D2E30(&D_80160FD0[port]);
            rumbleEnable[port] = D_80160FD0[port].rumbleEnable[0];
        }
        if (soloPort != 0) {
            // The first controller plays them, see LocalMP_RemapSoloPads.
            rumbleEnable[0] = rumbleEnable[soloPort - 1];
            rumbleEnable[soloPort - 1] = 0;
        }
        PadMgr_RumbleSet(a, rumbleEnable);
    }
}

// Works out how strongly a player feels a rumble from the (squared) distance to its source. 0 if not at all.
static s32 Rumble_GetStrengthForPort(s32 port, f32 distSq, u8 strength, u8 decreaseRate) {
    s32 rumblePort = LocalMP_GetRumblePort(gPlayState);
    Actor* source = LocalMP_GetUpdatingActor();
    s32 dist;

    if ((source != NULL) && (gPlayState != NULL) && (source->category == ACTORCAT_EXPLOSIVE)) {
        // Explosions only know the distance to player 1.
        Player* player = LocalMP_FindPlayerByPort(gPlayState, port);

        if (player == NULL) {
            return 0;
        }
        distSq = SQ(Actor_WorldDistXYZToActor(source, &player->actor));
    } else if ((rumblePort != 0) && (rumblePort != port)) {
        return 0;
    }

    dist = (1000000.0f < distSq) ? 1000 : (s32)sqrtf(distSq);
    if ((dist >= 1000) || (strength == 0) || (decreaseRate == 0)) {
        return 0;
    }
    return MAX(strength - (dist * 255) / 1000, 0);
}

void func_800A9F6C(f32 a, u8 b, u8 c, u8 d) {
    s32 port;

    for (port = 1; port <= 4; port++) {
        UnkRumbleStruct* rumble = &D_80160FD0[port - 1];
        s32 strength = Rumble_GetStrengthForPort(port, a, b, d);

        if (strength > 0) {
            rumble->unk_10A = strength;
            rumble->unk_10B = c;
            rumble->unk_10C = d;
        }
    }
}

void func_800AA000(f32 a, u8 b, u8 c, u8 d) {
    s32 port;
    s32 i;

    for (port = 1; port <= 4; port++) {
        UnkRumbleStruct* rumble = &D_80160FD0[port - 1];
        s32 strength = Rumble_GetStrengthForPort(port, a, b, d);

        if (strength <= 0) {
            continue;
        }
        for (i = 0; i < 0x40; i++) {
            if (rumble->unk_04[i] == 0) {
                rumble->unk_04[i] = strength;
                rumble->unk_44[i] = c;
                rumble->unk_84[i] = d;
                break;
            }
        }
    }
}

void func_800AA0B4(void) {
    s32 i;

    for (i = 0; i < ARRAY_COUNT(D_80160FD0); i++) {
        func_800D3140(&D_80160FD0[i]);
    }

    gPadMgr.retraceCallback = func_800A9F30;
    gPadMgr.retraceCallbackValue = 0;
}

void func_800AA0F0(void) {
    PadMgr* padmgr = &gPadMgr;
    s32 i;

    if ((padmgr->retraceCallback == func_800A9F30) && (padmgr->retraceCallbackValue == 0)) {
        padmgr->retraceCallback = NULL;
        padmgr->retraceCallbackValue = 0;
    }

    for (i = 0; i < ARRAY_COUNT(D_80160FD0); i++) {
        func_800D3178(&D_80160FD0[i]);
    }
}

u32 func_800AA148(void) {
    return gPadMgr.pakType[0] == 1;
}

void func_800AA15C(void) {
    s32 i;

    for (i = 0; i < ARRAY_COUNT(D_80160FD0); i++) {
        D_80160FD0[i].unk_104 = 2;
    }
}

void Rumble_ClearRequests(void) {
    s32 i;

    for (i = 0; i < ARRAY_COUNT(D_80160FD0); i++) {
        D_80160FD0[i].unk_104 = 0;
    }
}

void func_800AA178(u32 a) {
    s32 i;

    for (i = 0; i < ARRAY_COUNT(D_80160FD0); i++) {
        D_80160FD0[i].unk_105 = !!a;
    }
}
