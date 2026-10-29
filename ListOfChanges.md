Commit-1
-Fixed deku scrub softlock on deku tree
-Fixed players 2-4 being unable to get more than 3 hearts
-Fixed Hud layout when having magic/more than 10 hearts
-players 2-4 now teleport to player 1 when he goes through an door/loading area (they're now unable to open doors and go through loading areas, disableable in settings)
-Fixed all the camera issues i found while playtesting;
-Decoupled all (i think) camera actions an player can do, meaning now something player C does wont interfere with the camera of player B, D or A (hopefully)
-implemented first person to all players, so now all players can properly use slingshot/bow and arrow
-fixed the camera moving up/down on all screens based on the actions player 1 was taking
-fixed controller settings getting cleared-ish to other players when the game restarts
-fixed player 1 swim locking players 2-4 out of using items
-disabled the mini map thing making sounds when player 1 presses L (minimap is now off by default... i think)
-fix dudongo's cavern crash (king dudongo's cutscene)
-hid some settings that are still an WIP
-did some global changes to all enemy/entity code to attempt to have it function with more than just 1 player, results will vary
-fixed enemies/entities freezing and becoming intangible for player 1 if player 2 goes into an floor higher/lower than player 1
-increased camera FOV when on 3/4 player splitscreen so players can actually see stuff on the smaller viewports
-fixed multiple fairies showing up outta nowhere
-fixed camera pointing up/down if players 2-4 aren't exactly level with player 1
-fixed(?) player 2-4 area loading. give it a test i'd appreciate feedback or glitch report

to-do
playtest to check if stuff's working (yikes)
fix some gamebreaking glitch someone's gonna find within 5 minutes of me releasing the mod
fix dark link only facing player 1

Commit-2
-fixed secondary players' cameras not having valid camDataIdx set when entering new areas (which would cause the function to return NULL)
-fixed game crashing if player 1 walks out of a building while being held by another player
-fixed billboards (sprites that always face the camera) not really working on some camera angles (specifically navi)
-fixed players 2-4 getting stuck in tunnels when player 1 uses them without "Allow Players 2-4 to Load Areas" enabled
