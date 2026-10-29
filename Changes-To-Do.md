# All Changes Made in This Session

## Files Modified
- `soh/include/local_mp_hud_layout.h`
- `soh/soh/SohGui/SohMenuSettings.cpp`
- `soh/src/code/z_actor.c`
- `soh/src/code/z_camera.c`
- `soh/src/code/z_parameter.c`
- `soh/src/code/z_play.c`
- `soh/src/overlays/actors/ovl_En_Elf/z_en_elf.c`
- `soh/src/overlays/actors/ovl_En_Torch2/z_en_torch2.c`

---

## 1. Camera CamDataIdx Fixes (Crash Fixes) - KEEP
**File:** `soh/src/code/z_camera.c`

Fixed crashes in Kokiri Forest (ramp and house exits) by adding NULL checks for `Camera_GetCamBGData()` returns in all camera mode functions. The root cause was `camera->camDataIdx` being -1 for secondary players in splitscreen, causing `Camera_GetCamBGData()` to return NULL, leading to null pointer dereferences in `Camera_Vec3sToVec3f()`.

**Changes:**
- `Camera_GetCamCamBGData()` (line 809): Added early return NULL if `camDataIdx < 0`
- `Camera_Normal2` (~line 2337): NULL check for `bgData`
- `Camera_Unique0` (~line 5484): NULL check for `sceneCamData`
- `Camera_Talk` (~line 4455): NULL check, uses default fov=6000
- `Camera_Fixed1` (~line 4525): NULL check, falls back to current eye position
- `Camera_Fixed3` (~line 4676): NULL check, falls back to current eye position and default fov
- `Camera_Data4` (~line 5125): NULL check, falls back to current eye position
- `Camera_Unique3` (~line 5397): NULL check, skips eye/at update if no data
- `Camera_Unique7` (~line 5677): NULL check for both initialization and later BGCAM_ROT usage
- `Camera_Spec6` (~line 7287): NULL check, falls back to current eyeNext position
- `Camera_Spec9` (~line 7430): NULL check, falls back to current eye position

---

## 2. Player Carried Crash Fix - KEEP
**File:** `soh/src/code/z_actor.c` (`Actor_Delete` function)

Fixed crash when player 1 exits a building while being carried by another player. When an actor is destroyed during scene transition:
- If carried actor is destroyed: Clear carrier's `heldActor` and `PLAYER_STATE1_CARRYING_ACTOR` flag
- If carrier is destroyed: Clear carried actor's `parent` pointer

---

## 3. Tunnel/Warp Teleport Deferral - DISCARD
**File:** `soh/src/code/z_play.c`

Added logic to defer teleport of players 2-4 when player 1 is in a warp/tunnel transition:
- `sLocalMPPlayer1InWarp` and `sLocalMPPendingWarpTeleport` flags
- `LocalMP_TeleportOthersToPlayer1OnAreaLoad`: Detects warp state via `csAction != 0` or `PLAYER_STATE1_LOADING/IN_CUTSCENE`, defers teleport
- `LocalMP_FollowPlayer1AreaLoad`: Same warp detection
- `Play_InitScene`: Resets flags on scene init

---

## 4. Billboard Matrix Fix (Navi/Fairies) - KEEP
**Files:** `soh/src/code/z_play.c`, `soh/src/overlays/actors/ovl_En_Elf/z_en_elf.c`

Fixed billboards (sprites facing camera) not working correctly in splitscreen:
- **`z_play.c`**: Fixed billboard matrix computation in both split-screen viewport loop and main render path. The original code multiplied view * projection before transposing, causing perspective distortion. Now uses only view matrix rotation (zero translation, transpose 3x3).
- **`z_en_elf.c`** (line 1583): Added `Matrix_ReplaceRotation(&play->billboardMtxF);` in `EnElf_OverrideLimbDraw` for limb 8 (fairy body), making Navi use the per-viewport billboard matrix.

---

## 4. Dark Link (En_Torch2) Multiplayer Support - KEEP
**File:** `soh/src/overlays/actors/ovl_En_Torch2/z_en_torch2.c`

Fixed Dark Link only targeting player 1:
- `EnTorch2_Update`: Uses `Actor_GetClosestPlayer(play, &thisx)` instead of `GET_PLAYER(play)` (line 246)
- `EnTorch2_SwingSword`: Added `targetPlayer` parameter, falls back to player 1 for single-player (line 193)
- All calls to `EnTorch2_SwingSword` updated to pass the closest player

---

## 5. HUD Toggle Settings for Minimap/Rupees - DISCARD
**Files:** `soh/include/local_mp_hud_layout.h`, `soh/src/code/z_parameter.c`, `soh/soh/SohGui/SohMenuSettings.cpp`

Added CVars and UI toggles for minimap and rupee counter visibility in splitscreen:
- `LocalMultiplayer.HUD.Minimap` and `LocalMultiplayer.HUD.Rupees`
- Moved to General tab with "Item System" separator labels
- Rupee counter shows when paused even if disabled

---

## 6. View-Projection Matrix Fix (Culling) - DISCARD
**File:** `soh/src/code/z_play.c`

Fixed `play->viewProjectionMtxF` used for frustum culling - was only projection matrix, missing view transform:
- Added proper view-projection matrix computation in both split-screen loop and main render path
- Computes: `projection * view` matrix for `SkinMatrix_Vec3fMtxFMultXYZW` culling

---

## 8. Rupee Icon Hide Fix - DISCARD
**File:** `soh/src/code/z_parameter.c`

Wrapped rupee icon drawing with `localMultiplayerShowRupees` check (was only wrapping counter digits).

---

## 9. Item System Settings Grouping - DISCARD
**File:** `soh/soh/SohGui/SohMenuSettings.cpp`

Added "Item System" separator labels in General tab to group item-related settings.

---
