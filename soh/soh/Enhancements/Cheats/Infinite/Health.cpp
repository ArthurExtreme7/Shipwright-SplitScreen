#include <libultraship/bridge.h>
#include "soh/Enhancements/game-interactor/GameInteractor_Hooks.h"
#include "soh/ShipInit.hpp"

extern "C" {
#include "z64.h"
#include "functions.h"
#include "macros.h"
extern SaveContext gSaveContext;
extern PlayState* gPlayState;
}

#define CVAR_INFINITE_HEALTH_NAME CVAR_CHEAT("InfiniteHealth")
#define CVAR_INFINITE_HEALTH_DEFAULT 0
#define CVAR_INFINITE_HEALTH_VALUE CVarGetInteger(CVAR_INFINITE_HEALTH_NAME, CVAR_INFINITE_HEALTH_DEFAULT)

void OnGameFrameUpdateInfiniteHealth() {
    if (!GameInteractor::IsSaveLoaded(true)) {
        return;
    }

    gSaveContext.health = gSaveContext.healthCapacity;

    for (s32 port = 2; (port <= 4) && (gPlayState != nullptr); port++) {
        Player* player = LocalMP_FindPlayerByPort(gPlayState, port);

        // Whoever was knocked out already has to get up the regular way.
        if (player != nullptr && !(player->stateFlags1 & PLAYER_STATE1_DEAD)) {
            *Health_GetPtrForPlayer(player) = gSaveContext.healthCapacity;
        }
    }
}

void RegisterInfiniteHealth() {
    COND_HOOK(OnGameFrameUpdate, CVAR_INFINITE_HEALTH_VALUE, OnGameFrameUpdateInfiniteHealth);
}

static RegisterShipInitFunc initFunc(RegisterInfiniteHealth, { CVAR_INFINITE_HEALTH_NAME });
