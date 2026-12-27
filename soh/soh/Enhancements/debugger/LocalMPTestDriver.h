#pragma once

#include "z64.h"

// Scripted in-game test driver for local multiplayer.
//
// Completely inert unless the SOH_MP_TEST_DIR environment variable points to a directory holding two
// FIFOs, `cmd` and `out`. When active, the game runs in lockstep with an external script, which can
// hold buttons on all four controllers, step frames, warp, edit the save and query player/camera state.
// See scripts/mp_tests/ for the driver and the scenarios.

#ifdef __cplusplus
extern "C" {
#endif

void LocalMPTest_OnFrame(GameState* gameState);
void LocalMPTest_OverridePads(OSContPad* pads);
s32 LocalMPTest_IsActive(void);

#ifdef __cplusplus
}
#endif
