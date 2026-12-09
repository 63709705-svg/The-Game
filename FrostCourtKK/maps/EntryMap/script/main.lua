require 'y3'
-- Legacy map modules also read global arg. Filter once, before any map code loads.
local access,reason
arg,access,reason=require('mifa_launch_access').resolve(arg)
log.info('[MIFA_ACCESS] entry='..access..' reason='..reason)
if access=='test' and arg.lua_mifa_text_audit=='yes'
    and (arg.lua_mifa_local_settings=='yes' or arg.lua_mifa_boss_edges=='yes') then
    require('mifa_player_text_check').start()
end
if arg.lua_mifa_meta=='storagecare' then
    require('mifa_test_storage_check').start(arg.lua_mifa_storage_care,arg.lua_mifa_run)
    return
end
require 'mifa_arena'.start {
    mode = arg.lua_mifa_mode or 'manual',
    wasd_test = arg.lua_mifa_wasd,
    wall_test = arg.lua_mifa_walls == 'yes',
    field_test = arg.lua_mifa_field == 'yes',
    combat_test = arg.lua_mifa_combat == 'yes',
    spitter_test = arg.lua_mifa_spitter == 'yes',
    growth_test = arg.lua_mifa_growth == 'yes',
    choice_test = arg.lua_mifa_choices == 'yes',
    common_upgrade_test = arg.lua_mifa_common_upgrades == 'yes',
    coop_test = arg.lua_mifa_coop == 'yes',
    rescue_test = arg.lua_mifa_rescue == 'yes',
    round_test = arg.lua_mifa_round == 'yes',
    seal_test = arg.lua_mifa_seal == 'yes',
    element_test = tonumber(arg.lua_mifa_elements),
    cardinal_test = arg.lua_mifa_cardinal == '2',
    expanded_spells = arg.lua_mifa_expanded_spells == 'yes',
    boss_test = tonumber(arg.lua_mifa_boss),
    natural_party_test = arg.lua_mifa_natural_party == 'yes',
    camera_pair_test = arg.lua_mifa_campair == 'yes',
    input_pair_test = arg.lua_mifa_input_pair == 'yes',
    identity_pair_test = arg.lua_mifa_identity_pair == 'yes',
    mobload_test = tonumber(arg.lua_mifa_mobload),
    art_test = arg.lua_mifa_art == 'yes',
    boss_edges = arg.lua_mifa_boss_edges == 'yes',
    meta_test = arg.lua_mifa_meta,
    meta_profile = arg.lua_mifa_meta_profile,
    pace_test = tonumber(arg.lua_mifa_pace),
    pace_profile = arg.lua_mifa_pace_profile,
    build_test = tonumber(arg.lua_mifa_build),
    imprint_test = tonumber(arg.lua_mifa_imprint),
    round_peer = arg.lua_mifa_round_peer == 'yes',
    round_reader = arg.lua_mifa_round_reader,
    read_rounds = '1,2,3,4,5,6,7,8,9,10,11',
    save_phase = arg.lua_mifa_save,
    save_token = arg.lua_mifa_save_token,
    direction_test = arg.lua_mifa_directions == 'yes',
    training = arg.lua_mifa_training == 'yes',
    developer_camera = arg.lua_mifa_camera == 'developer',
    run_id = arg.lua_mifa_run or tostring(y3.game.get_game_init_time_stamp()),
}

-- Capture only the game renderer for a locally requested playtest.
if arg.lua_mifa_capture == 'yes' and not arg.lua_mifa_meta and arg.lua_mifa_walls ~= 'yes' and arg.lua_mifa_field ~= 'yes'
    and arg.lua_mifa_combat ~= 'yes' and arg.lua_mifa_spitter ~= 'yes' and arg.lua_mifa_growth ~= 'yes'
    and arg.lua_mifa_choices ~= 'yes' and arg.lua_mifa_coop ~= 'yes' and arg.lua_mifa_rescue ~= 'yes'
    and arg.lua_mifa_round ~= 'yes' and arg.lua_mifa_seal ~= 'yes' and not arg.lua_mifa_imprint and not arg.lua_mifa_build and not arg.lua_mifa_elements and not arg.lua_mifa_cardinal and not arg.lua_mifa_boss and not arg.lua_mifa_pace and not arg.lua_mifa_round_reader and arg.lua_mifa_directions ~= 'yes' then
    y3.ctimer.wait(14, function()
        y3.player.with_local(function(player)
            local name = ('arena_%s_p%d'):format(arg.lua_mifa_run, player:get_id())
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures', name, 1280, 720)
        end)
    end)
end
