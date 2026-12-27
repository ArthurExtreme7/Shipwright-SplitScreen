#include "soh/Enhancements/game-interactor/GameInteractor_Hooks.h"
#include "soh/ShipInit.hpp"

extern "C" {
#include "functions.h"
#include "macros.h"
#include "variables.h"
extern PlayState* gPlayState;
}

static constexpr int32_t CVAR_RUPEE_DASH_DEFAULT = 0;
#define CVAR_RUPEE_DASH_NAME CVAR_ENHANCEMENT("RupeeDash")
#define CVAR_RUPEE_DASH_VALUE CVarGetInteger(CVAR_RUPEE_DASH_NAME, CVAR_RUPEE_DASH_DEFAULT)

static constexpr int32_t CVAR_RUPEE_DASH_INTERVAL_DEFAULT = 5;
#define CVAR_RUPEE_DASH_INTERVAL_NAME CVAR_ENHANCEMENT("RupeeDashInterval")
#define CVAR_RUPEE_DASH_INTERVAL_TIME \
    CVarGetInteger(CVAR_RUPEE_DASH_INTERVAL_NAME, CVAR_RUPEE_DASH_INTERVAL_DEFAULT) * 20

static void UpdateRupeeDash() {
    // Initialize Timer
    static uint16_t rupeeDashTimer = 0;

    // The rupees are shared, so this may only count once per frame, not once per player.
    if (!LocalMP_IsFirstPlayerUpdate(gPlayState)) {
        return;
    }

    // Did time change by DashInterval?
    if (rupeeDashTimer < CVAR_RUPEE_DASH_INTERVAL_TIME) {
        rupeeDashTimer++;
        return;
    }

    rupeeDashTimer = 0;
    if (gSaveContext.rupees > 0) {
        uint16_t walletSize = (CUR_UPG_VALUE(UPG_WALLET) + 1) * -1;
        Rupees_ChangeBy(walletSize);
    } else {
        for (s32 port = 1; port <= 4; port++) {
            Player* player = LocalMP_IsHudPortHidden(port) ? nullptr : LocalMP_FindPlayerByPort(gPlayState, port);

            if (player != nullptr && !(player->stateFlags1 & PLAYER_STATE1_DEAD)) {
                Health_ChangeBy(gPlayState, -16, player);
            }
        }
    }
}

static void RegisterRupeeDash() {
    COND_HOOK(OnPlayerUpdate, CVAR_RUPEE_DASH_VALUE, UpdateRupeeDash);
}

static RegisterShipInitFunc initFunc(RegisterRupeeDash, { CVAR_RUPEE_DASH_NAME });
