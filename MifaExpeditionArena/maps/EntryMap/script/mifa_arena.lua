-- Shared map script. Call require('mifa_arena').start(options) once in main.lua.
-- All gameplay, including the test route, uses the same Y3 simulation timer on every client.
local Arena = {}
local running = false
local HZ, CAST_RANGE, SPEED, DAMAGE, TARGET_HP = 20, 1250, 1200, 10, 30
local layout = require 'mifa_map_layout'
local collision_areas = {}
local spawn_offsets = {
    {x=-430, y=-160},
    {x=-430, y=160},
    {x=-565, y=-65},
    {x=-565, y=65},
}
local players, slots_by_id = {}, {}

-- Current round's participants in simulation order. The caller receives its own list.
function Arena.get_player_ids()
    local ids = {}
    for i, slot in ipairs(players) do ids[i] = slot.id end
    return ids
end

-- Returns nil for a seat that is not participating in this round.
function Arena.get_hero(player_id)
    local slot = slots_by_id[player_id]
    if slot and not slot.departed then
        local unit=slot.control_unit or slot.unit
        if unit and unit:is_exist() then return unit end
    end
end

function Arena.update_choice_pause(growth,frozen,fixture_pause,freeze_world,finish_if_down)
    local waiting=frozen or growth.paused()
    if waiting and finish_if_down() then return 'defeat' end
    local released_by_leave=growth.control_step()
    local pause=growth.paused() or fixture_pause
    freeze_world(pause)
    -- Timeout still consumes its control pulse. Losing the last waiter in the
    -- roster poll can advance combat immediately, just like a native leave.
    if pause or (waiting and not released_by_leave) then return 'waiting' end
end

-- Both phase transitions retire field activities, including delayed seal releases.
local function clear_activities(ctx,reason)
    ctx.seal.clear(reason)
    if ctx.spores then ctx.spores.clear(reason) end
    if ctx.chest then ctx.chest.clear(reason) end
    if ctx.fire_rite then ctx.fire_rite.clear(reason) end
    ctx.seal_view.reset()
    ctx.enemies.reset()
    ctx.enemies.set_ai(false)
    ctx.enemies.set_spawning(false)
end

function Arena.end_expedition_field(ctx)
    if ctx.move_guide then ctx.move_guide.reset() end
    ctx.feedback.clear('field_end')
    local event=ctx.seal.state()
    local unclaimed=0
    for seat=1,4 do unclaimed=unclaimed+#ctx.growth.queue(seat) end
    ctx.road.clear('boss')
    clear_activities(ctx,'boss')
    local old=ctx.combat.begin_boss()
    ctx.element_view.reset()
    local orbs=ctx.growth.clear_drops('boss')
    ctx.record('BOSS_FIELD_CLEARED',('enemies=%d objectives=%d orbs=%d projectiles=%d event=%s seals=%d pending=%d')
        :format(old.enemies,old.objectives,orbs,old.projectiles,event.phase,event.remaining,unclaimed))
end

function Arena.clean_round(ctx)
    if ctx.move_guide then ctx.move_guide.reset() end
    ctx.feedback.clear('round_ended')
    if ctx.boss then ctx.boss.clear('round_ended') end
    if ctx.road then ctx.road.clear('round_ended') end
    if ctx.duo_stride then ctx.duo_stride.clear('round_ended') end
    ctx.freeze_world(false)
    ctx.movement.set_paused(true)
    clear_activities(ctx,'round_ended')
    ctx.growth.finish_round()
    ctx.rescue.finish()
    ctx.rescue_view.reset()
    ctx.growth_view.reset(nil)
    ctx.choice_view.reset()
    ctx.ghost.reset()
    ctx.combat.clear('round_ended')
    ctx.element_view.reset()
end

function Arena.seal_completed(growth,account,fact)
    if not growth.on_seal_success(fact) then return false end
    if account then account.seal_completed() end
    return true
end

local function emit(message)
    -- The local role ID is a log label only. It never feeds simulation or scheduling.
    y3.player.with_local(function(client)
        log.info(('[MIFA] client=%d %s'):format(client:get_id(), message))
    end)
end

function Arena.enemy_died(training,fire_rite,growth,actor,x,y,death_message_id)
    if training then training.enemy_died(actor,death_message_id) end
    if fire_rite then fire_rite.on_enemy_death(actor,x,y) end
    return growth.on_enemy_death(actor,x,y,death_message_id)
end

function Arena.start(options)
    if running then return end
    options = options or {}
    require 'mifa_spell_build'
    local expanded = options.expanded_spells or options.cardinal_test
    local controllers = expanded and require('mifa_spell_controllers').load()
    running = true
    local ox, oy = 0, 0
    local hero_key = options.hero_key or 134218426
    local target_key = options.target_key or 201339863
    local fx_key = options.impact_fx or 134267932
    local mode = options.wasd_test and 'manual' or options.mode or 'manual'
    assert(mode == 'manual' or mode == 'scripted', 'invalid arena mode')
    local session = GameAPI.get_game_init_time_stamp()
    local run_id = tostring(options.run_id or session)
    assert(run_id:match('^[%w_.-]+$'), 'invalid arena run_id')
    local fault_pair=options.meta_test=='dropchoice' or options.meta_test=='dropevent'
    local fault_check=fault_pair or options.meta_test=='faultsave'
    if fault_check then
        assert(options.meta_profile=='T'..run_id, 'fault recovery requires its own run-specific test profile')
    end
    if options.meta_test=='restart10' or options.meta_test=='soak30' or options.meta_test=='resourceprobe' then
        assert(options.meta_profile=='T'..run_id, 'expedition stress check requires its own run-specific test profile')
    end
    local camera = require('mifa_camera').new(layout, options.developer_camera == true)

    local round, tick, target_no, cast_no = 0, 0, 0, 0
    local shots = {}
    local target, first_target, respawn_at, death_listener
    local started, field_combat = false, false
    local legacy_check = options.wasd_test or options.wall_test or options.field_test or options.training or options.direction_test
    local field_check = options.combat_test or options.spitter_test or options.growth_test or options.choice_test or options.coop_test or options.rescue_test
    local managed_round = mode=='manual' and not (legacy_check or field_check or options.save_phase or options.round_reader)
    local scenario_test=options.round_test or options.cardinal_test or options.seal_test or options.imprint_test~=nil or options.build_test~=nil or options.element_test~=nil or options.pace_test~=nil or options.boss_test~=nil or options.meta_test~=nil
    local expedition_enabled=managed_round and (not scenario_test or options.pace_test~=nil or options.boss_test~=nil or options.meta_test~=nil)
    local duo_check=arg.lua_mifa_duo_roles=='yes'
    local slot_check=arg.lua_mifa_slotgates=='yes'
    local isolated_account=options.art_test or options.identity_pair_test or options.input_pair_test or options.natural_party_test or duo_check or slot_check or options.common_upgrade_test
    local guide_phase=options.input_pair_test and arg.lua_mifa_first_guide
    if guide_phase then
        local key=arg.lua_mifa_guide_profile
        assert(type(key)=='string' and #key==33 and key:match('^T[0-9a-f]+$')
            and ((guide_phase=='write' and key=='T'..run_id) or (guide_phase=='read' and key~='T'..run_id)),
            'first move guide requires a separate writer and reader with an isolated test account')
    end
    local account_enabled=expedition_enabled and (not scenario_test or options.meta_test~=nil or isolated_account)
    local settlement_handoff=account_enabled and (not scenario_test or arg.lua_mifa_peer_loss~=nil or arg.lua_mifa_peer_rejoin~=nil)
    local short_spell_check=arg.lua_mifa_piercing=='yes' and 'mifa_piercing_check'
        or arg.lua_mifa_spellattributes=='yes' and 'mifa_spell_attributes_check'
        or arg.lua_mifa_sealrelease=='yes' and 'mifa_sealrelease_check'
        or arg.lua_mifa_nightspores=='yes' and 'mifa_nightspores_check'
        or arg.lua_mifa_lampfield=='yes' and 'mifa_lampfield_check'
        or arg.lua_mifa_stepmark=='yes' and 'mifa_stepmark_check'
        or arg.lua_mifa_beam=='yes' and 'mifa_beam_check'
        or arg.lua_mifa_seeking=='yes' and 'mifa_seeking_check'
        or arg.lua_mifa_forkbeam=='yes' and 'mifa_forkbeam_check'
        or arg.lua_mifa_beamaura=='yes' and 'mifa_beamaura_check'
        or arg.lua_mifa_orbit=='yes' and 'mifa_orbit_check'
        or arg.lua_mifa_wings=='yes' and 'mifa_wings_check'
        or arg.lua_mifa_falling=='yes' and 'mifa_falling_check'
        or arg.lua_mifa_returnblade=='yes' and 'mifa_returnblade_check'
        or arg.lua_mifa_familiar=='yes' and 'mifa_familiar_check'
        or arg.lua_mifa_hexbomb=='yes' and 'mifa_hexbomb_check'
        or arg.lua_mifa_phantom=='yes' and 'mifa_phantom_check'
        or arg.lua_mifa_rockyroad=='yes' and 'mifa_rockyroad_check'
        or arg.lua_mifa_scepter=='yes' and 'mifa_scepter_check'
        or arg.lua_mifa_slam=='yes' and 'mifa_slam_check'
        or arg.lua_mifa_barrage=='yes' and 'mifa_barrage_check'
        or arg.lua_mifa_scythe=='yes' and 'mifa_scythe_check'
        or arg.lua_mifa_swipe=='yes' and 'mifa_swipe_check'
        or arg.lua_mifa_vine=='yes' and 'mifa_vine_check'
        or arg.lua_mifa_dice=='yes' and 'mifa_dice_check'
        or arg.lua_mifa_tremor=='yes' and 'mifa_tremor_check'
        or arg.lua_mifa_buzzsaw=='yes' and 'mifa_buzzsaw_check'
    if short_spell_check then
        assert(options.pace_test==2 and options.pace_profile=='tuned' and options.expanded_spells and expedition_enabled and not account_enabled,
            'short spell fixture requires the two-seat tuned expansion room without an account session')
    end
    local account
    local roles
    local move_guide
    local training, round_view, seal, seal_view, spores, fire_rite
    local observe
    local function record(kind, detail)
        emit(('round=%d mode=%s tick=%d event=%s %s run=%s'):format(round, mode, tick, kind, detail or '', run_id))
        if observe then observe(kind,detail,round,tick) end
    end
    local input_context = {
        roster=Arena.get_player_ids, hero=Arena.get_hero, record=record, run=run_id, session=session,
        tick=function() return tick end, round=function() return round end, mode=function() return mode end,
        test=options.wasd_test == 'injected' or options.wall_test == true or options.field_test == true or field_check==true or options.direction_test == true or scenario_test,
        case=options.wasd_test, bounds=layout.bounds, layout=layout, camera=camera,
    }
    local movement = require('mifa_movement').new(input_context)
    local function point(x, y)
        return y3.point.create(ox + x, oy + y)
    end
    local world = {run=run_id, point=point, tick=input_context.tick, round=input_context.round, mode=input_context.mode, record=record,
        roster=Arena.get_player_ids, hero=Arena.get_hero, layout=layout, fx=fx_key, managed_round=managed_round,meta_damage=account_enabled,
        friendly_fire=require('mifa_build_config').friendly_fire}
    world.feedback=require('mifa_feedback').new(world)
    world.on_shard_heal=function(seat,amount,orb_id)
        y3.player.with_local(function(viewer)
            if viewer:get_id()~=seat then return end
            y3.ui.display_message(viewer,('拾屑回生 · 生命 +%g'):format(amount),1.5,false)
            record('SHARD_HEAL_NOTICE',('viewer=%d orb=%s amount=%g'):format(seat,orb_id,amount))
        end)
    end
    world.on_partner_sprint=function(owner,ally)
        y3.player.with_local(function(viewer)
            local seat=viewer:get_id()
            if seat~=owner and seat~=ally then return end
            local card=require('mifa_relics').cards.RL_017
            y3.ui.display_message(viewer,('%s · 双方移速 +%d%%，持续 %d 秒'):format(card.name,card.move_pct,card.duration_s),2,false)
            record('PARTNER_SPRINT_NOTICE',('viewer=%d owner=%d ally=%d'):format(seat,owner,ally))
        end)
    end
    local element_view = require('mifa_element_view').new(world)
    world.on_element_state,world.on_element_knock=element_view.state,element_view.knock
    world.element_projectile_type,world.element_layer=element_view.projectile_type,element_view.layer
    world.element_impact_type=element_view.impact_type
    world.expanded_spells=expanded
    world.spell_controllers=controllers
    if world.expanded_spells then
        world.beam_view=require('mifa_beam_view').new()
        input_context.beam_view=world.beam_view
        world.orbit_view=require('mifa_orbit_view').new()
        input_context.orbit_view=world.orbit_view
        world.wings_view=require('mifa_wings_view').new()
        input_context.wings_view=world.wings_view
        world.returnblade_view=require('mifa_returnblade_view').new()
        input_context.returnblade_view=world.returnblade_view
        world.phantom_view=require('mifa_phantom_view').new()
        input_context.phantom_view=world.phantom_view
        world.slam_view=require('mifa_slam_view').new()
        input_context.slam_view=world.slam_view
        world.swipe_view=require('mifa_swipe_view').new()
        input_context.swipe_view=world.swipe_view
    end
    local combat = require('mifa_combat').new(world)
    if expedition_enabled then world.expedition=require('mifa_expedition').new(world,combat) end
    local function update_event_view()
        local event=seal
        if fire_rite and tick>=world.expedition.rite_start then event=fire_rite
        elseif spores and tick>=world.expedition.spores_start then event=spores end
        seal_view.update(event.state())
    end
    local road=expedition_enabled and require('mifa_road').new(world,combat)
    local duo_stride=expedition_enabled and require('mifa_duo_stride').new(world,combat)
    world.refresh_duo_speed=duo_stride and duo_stride.refresh_speed
    local boss,boss_won,fixture_pause,edge_action=nil,false,false,nil
    local boss_death_message
    local ghost = require('mifa_ghost').new(world,combat)
    local rescue = require('mifa_rescue').new(world,combat)
    local rescue_view = require('mifa_rescue_view').new(world)
    world.on_rescue = rescue_view.revived
    world.on_hero_death=function(h,...)
        if move_guide then move_guide.clear(h.id) end
        if road then road.release(h,'death') end
        if duo_stride then duo_stride.release(h,'death') end
        return ghost.enter(h,...)
    end
    world.on_hero_revive=function(h)
        if roles then world.present_role(h.unit,h.role_id,h.id) end
        rescue.on_revive(h.id)
        ghost.release(h,'revived')
    end
    world.all_heroes_down=ghost.all_down
    local function fighting()
        return not training or training.phase()=='battle' or training.phase()=='boss'
    end
    world.round_ended=function() return ghost.ended() or not fighting() end
    world.on_boss_defeated=function(target)
        boss_won,boss_death_message=true,target and target.death_message_id
    end
    local reward_combat=combat
    local spell_range=short_spell_check and short_spell_check~='mifa_sealrelease_check' and short_spell_check~='mifa_nightspores_check'
    if short_spell_check=='mifa_spell_attributes_check' then
        reward_combat=require(short_spell_check).reward_combat(combat)
    elseif not slot_check and (spell_range or options.cardinal_test or options.build_test) then
        reward_combat=require('mifa_spell_range_fixture').reward_combat(combat,record)
    end
    local original_chest_check=arg.lua_mifa_chest_check=='relicchest' or arg.lua_mifa_chest_check=='chestrewards'
    local scroll_check=arg.lua_mifa_chest_check=='scrollpair' or arg.lua_mifa_chest_check=='scrollempty'
    local stride_check=arg.lua_mifa_chest_check=='stridesolo' or arg.lua_mifa_chest_check=='stridepair'
    local shard_heal_check=arg.lua_mifa_chest_check=='shardhealsolo' or arg.lua_mifa_chest_check=='shardhealpair'
    local armor_check=arg.lua_mifa_chest_check=='armorsolo' or arg.lua_mifa_chest_check=='armorpair'
    local omen_check=arg.lua_mifa_chest_check=='omensolo' or arg.lua_mifa_chest_check=='omenpair'
    local companion_check=arg.lua_mifa_chest_check=='companionpair' or arg.lua_mifa_chest_check=='companiontrio'
    local still_check=arg.lua_mifa_chest_check=='stillsolo' or arg.lua_mifa_chest_check=='stillpair'
    local backwater_check=arg.lua_mifa_chest_check=='backsolo' or arg.lua_mifa_chest_check=='backpair'
    local crit_heal_check=arg.lua_mifa_chest_check=='crithealsolo' or arg.lua_mifa_chest_check=='crithealpair'
    local attune_relic_check=arg.lua_mifa_chest_check=='attunerelicsolo' or arg.lua_mifa_chest_check=='attunerelicpair'
    local still_cast_check=arg.lua_mifa_chest_check=='stillcastsolo' or arg.lua_mifa_chest_check=='stillcastpair'
    local risk_stride_check=arg.lua_mifa_chest_check=='riskstridesolo' or arg.lua_mifa_chest_check=='riskstridepair'
    local luck_store_check=arg.lua_mifa_chest_check=='luckstoresolo' or arg.lua_mifa_chest_check=='luckstorepair'
    local event_pin_check=arg.lua_mifa_chest_check=='eventpinsolo' or arg.lua_mifa_chest_check=='eventpinpair' or arg.lua_mifa_chest_check=='eventpintrio'
    local chest_pin_check=arg.lua_mifa_chest_check=='chestpinsolo' or arg.lua_mifa_chest_check=='chestpinpair' or arg.lua_mifa_chest_check=='chestpintrio'
    local refine_check=arg.lua_mifa_chest_check=='refinesolo' or arg.lua_mifa_chest_check=='refinepair' or arg.lua_mifa_chest_check=='refinetrio'
    local growth_relic_check=arg.lua_mifa_chest_check=='growthrelicsolo' or arg.lua_mifa_chest_check=='growthrelicpair' or arg.lua_mifa_chest_check=='growthrelictrio'
    local battle_relic_check=arg.lua_mifa_chest_check=='battlerelicsolo' or arg.lua_mifa_chest_check=='battlerelicpair' or arg.lua_mifa_chest_check=='battlerelictrio'
    local potion_check=arg.lua_mifa_chest_check=='potionsolo' or arg.lua_mifa_chest_check=='potionpair' or arg.lua_mifa_chest_check=='potiontrio'
    if original_chest_check then record('CHEST_FIXTURE_POOL','cards=RL_004,RL_005,RL_014') end
    if scroll_check then record('CHEST_FIXTURE_POOL','cards=RL_004,RL_005,RL_014,RL_016') end
    local seeded_choice_check=options.choice_test and tonumber(arg.lua_mifa_comparison_seed)
    local growth = require('mifa_progression').new(world,reward_combat,{
        potions=expedition_enabled,
        -- These reference rooms measure the original three-item chest, including its exhausted pool.
        relic_pool=original_chest_check and {'RL_004','RL_005','RL_014'}
            or scroll_check and {'RL_004','RL_005','RL_014','RL_016'} or nil,
        pace=(expedition_enabled or seeded_choice_check) and (options.pace_profile or 'tuned') or nil,
        choices=not (options.combat_test or options.spitter_test or options.mobload_test),
        legacy_choices=(field_check and not seeded_choice_check) or options.seal_test or options.round_test or options.imprint_test~=nil,
        -- Spell-specific reference runs compare damage and cadence on prescribed builds.
        general_options=event_pin_check and {'UG_009'} or (spell_range or options.cardinal_test or options.build_test or options.element_test)
            and require('mifa_spell_build').order or nil,
        debug_imprints=options.build_test~=nil and options.build_test>1,
        unlocked_imprint=account_enabled and function(id,option) return account.imprint(id,option) end or nil,
    })
    world.hero_build=function(id) return combat.spell_stats(combat.hero(id)) end
    world.choice_paused=growth.paused
    local growth_view = require('mifa_growth_view').new(world)
    world.on_armor_edge_change=growth_view.build_changed
    world.on_still_stride_change=growth_view.build_changed
    world.on_risk_stride_change=growth_view.build_changed
    world.on_shock_stride_change=growth_view.build_changed
    world.on_rescue_power_change=growth_view.build_changed
    world.on_echo_healing_change=growth_view.build_changed
    world.on_still_cast_change=growth_view.build_changed
    local choice_view = require('mifa_choice_view').new {
        feedback=world.feedback,expanded_spells=options.expanded_spells,
        snapshot=growth.choice_state, submit=growth.submit, reroll=growth.reroll, banish=growth.banish, pin=growth.pin,
        record=record, test=options.choice_test or scenario_test,
    }
    world.on_choice_award=function(seat,option,change)
        if option=='EL_1' or option=='EL_4' then element_view.attune(combat.hero(seat),option) end
        choice_view.on_award(seat,option,change)
        growth_view.build_changed(seat)
    end
    world.on_choice_unavailable=function(seat,reason,kind)
        if kind~='event' and reason~='filtered_empty' and reason~='relic_empty' then return end
        y3.player.with_local(function(viewer)
            if viewer:get_id()==seat then
                local message=(kind=='relic' or reason=='relic_empty') and '匣内没有你可领取的铭物，已跳过。' or '本次奖励没有可选卡牌，已跳过。'
                y3.ui.display_message(viewer,message,3,false)
            end
        end)
    end
    world.on_enemy_death = function(actor,x,y,death_message_id)
        return Arena.enemy_died(training,fire_rite,growth,actor,x,y,death_message_id)
    end
    world.on_hero_left = function(id)
        local h=combat.hero(id)
        local slot=slots_by_id[id]
        if slot and slot.unit==h.unit then slot.departed=true; slot.control_unit=nil end
        if road then road.release(h,'left') end
        if duo_stride then duo_stride.release(h,'left') end
        rescue.leave(id)
        ghost.release(h,'left')
        growth.leave_seat(id)
        if field_combat and not ghost.ended() and fighting() then
            rescue_view.update(rescue.state())
        end
    end
    world.on_orb_spawn = growth_view.drop
    world.on_potion_drop=growth_view.drop_potion
    world.on_potion_share=function(seat,restored)
        y3.player.with_local(function(viewer)
            if viewer:get_id()==seat then y3.ui.display_message(viewer,('共饮 · 生命 +%g'):format(restored),1.5,false) end
        end)
    end
    world.on_potion_remove=function(p,reason,seat,restored,gain)
        growth_view.remove(p)
        if reason=='pickup' then
            y3.player.with_local(function(viewer)
                if viewer:get_id()==seat then
                    local bonus=gain>0 and (' · 余露上限 +%g'):format(gain) or ''
                    y3.ui.display_message(viewer,('生命药水 · 生命 +%g%s'):format(restored,bonus),1.5,false)
                end
            end)
        end
    end
    world.on_orb_move = growth_view.move
    world.on_orb_remove = function(shard, reason, player_id, state)
        if reason == 'pickup' then growth_view.pickup(shard, player_id, state)
        else growth_view.remove(shard) end
    end
    world.on_progression_change = function(event, state)
        if event ~= 'reset' then growth_view.update(state) end
    end
    world.register_enemy, world.heroes = combat.register_enemy, combat.heroes
    world.ranged = combat.ranged
    world.targetable = combat.targetable
    world.open_ranged, world.close_ranged = combat.open_ranged, combat.close_ranged
    world.alive, world.nearest, world.melee, world.remove = combat.alive, combat.nearest, combat.melee, combat.remove
    if options.mobload_test then world.mobload_test=true end
    local enemies = require('mifa_enemy').new(world)
    world.spawn_seal_enemy=enemies.spawn
    local frozen, frozen_units = false, {}
    local freeze_states = {'禁止移动','无法控制','动画定帧'}
    local pose = options.natural_party_test and arg.lua_mifa_choice_pose=='yes'
        and require('mifa_choice_pose_study').new(record,function() return tick end)
    local function hold(unit, role)
        if not unit or not unit:is_exist() then return end
        unit:stop()
        if pose then pose.hold(unit,role)
        else for _,flag in ipairs(freeze_states) do unit:add_state(flag) end end
        frozen_units[#frozen_units+1]=unit
    end
    world.on_control_unit=function(h,unit)
        local slot=slots_by_id[h.id]
        if slot and slot.unit==h.unit and not slot.departed then
            slot.control_unit=unit
            camera.bind({id=h.id,player=h.player,unit=unit})
        end
        if frozen then hold(unit, 'player') end
    end
    local function freeze_world(value)
        if frozen==value then
            if value and pose then pose.step() end
            return
        end
        if value and pose then pose.begin() end
        world.feedback.set_paused(value)
        frozen=value
        if value and move_guide then for id=1,4 do move_guide.clear(id) end end
        movement.set_paused(value)
        enemies.set_paused(value)
        combat.set_paused(value)
        if boss then boss.set_paused(value) end
        growth_view.set_paused(value)
        element_view.set_paused(value)
        for _,shot in ipairs(combat.projectiles()) do
            if shot.effect then shot.effect:set_animation_speed(value and 0 or 1) end
        end
        if value then
            for id=1,4 do
                local h=combat.hero(id)
                if h then hold(h.ghost_unit or h.unit, 'player') end
            end
            for _,actor in ipairs(combat.enemies()) do hold(actor.unit, 'enemy') end
            if pose then pose.ready() end
        else
            if pose then pose.begin_release() end
            for _,unit in ipairs(frozen_units) do
                if unit:is_exist() then
                    if pose then pose.release(unit)
                    else for _,flag in ipairs(freeze_states) do unit:remove_state(flag) end end
                end
            end
            frozen_units={}
            if pose then pose.finish() end
        end
        record('CHOICE_WORLD', 'paused='..(value and '1' or '0'))
    end
    world.on_choices_resumed=function()
        if frozen and not fixture_pause and not ghost.all_down() then freeze_world(false) end
    end
    world.on_defeat=function(message_id)
        if training then training.finish('loss',message_id); return end
        freeze_world(false)
        movement.set_paused(true)
        for id=1,4 do
            local unit=ghost.unit(id)
            if unit and unit:is_exist() then unit:stop(); unit:add_state('禁止移动') end
        end
        enemies.reset()
        enemies.set_ai(false)
        enemies.set_spawning(false)
        combat.finish_round()
        element_view.reset()
        growth.finish_round()
        rescue.finish()
        rescue_view.reset()
        choice_view.reset()
        growth_view.reset(growth.state())
        growth_view.step(tick)
    end
    local function install_wall_collision()
        local b, thickness = layout.bounds, layout.wall_thickness
        local function ground_block(area)
            area:set_collision(true, true, false)
            collision_areas[#collision_areas + 1] = area
        end
        local previous=layout.boundary[#layout.boundary]
        for _,vertex in ipairs(layout.boundary) do
            local x0,y0,x1,y1=previous[1],previous[2],vertex[1],vertex[2]
            -- Square caps overlap at bends; the navigation grid cannot leave corner pinholes.
            ground_block(y3.area.create_rectangle_area(point((x0+x1)/2,(y0+y1)/2),
                math.abs(x1-x0)+thickness,math.abs(y1-y0)+thickness))
            previous=vertex
        end
        record('ARENA_WALLS', ('count=%d min_x=%d max_x=%d min_y=%d max_y=%d thickness=%d')
            :format(#layout.boundary,b.min_x,b.max_x,b.min_y,b.max_y,thickness))
        -- Y3 rasterizes circles on the 50 cm navigation grid. Small circles may
        -- lose their centre-side cells on entering negative-coordinate tiles.
        local cell=50
        local function small_bar(x,y,rx,ry)
            local function snap(v) return math.floor(v/cell+.5)*cell end
            local left,right,bottom,top=snap(x-rx),snap(x+rx),snap(y-ry),snap(y+ry)
            ground_block(y3.area.create_rectangle_area(point((left+right)/2,(bottom+top)/2),right-left,top-bottom))
        end
        for _, rock in ipairs(layout.obstacles) do
            local native_radius=rock.radius+layout.obstacle_nav_padding
            ground_block(y3.area.create_circle_area(point(rock.x,rock.y),native_radius))
            if rock.kind then
                small_bar(rock.x,rock.y,rock.radius,rock.radius/2)
                small_bar(rock.x,rock.y,rock.radius/2,rock.radius)
            end
            record('ROCK', ('id=%s x=%d y=%d radius=%d kind=%s native_radius=%d')
                :format(rock.id,rock.x,rock.y,rock.radius,rock.kind or 'rock',native_radius))
        end
    end
    local function select_hero(slot)
        local unit=Arena.get_hero(slot.id)
        if unit then camera.bind({id=slot.id,player=slot.player,unit=unit}) end
    end
    local function release_shot(shot)
        if shot.effect then
            shot.effect:remove()
            shot.effect = nil
        end
    end
    local function clear_target()
        if death_listener then death_listener:remove(); death_listener = nil end
        if target and target.unit:is_exist() then target.unit:remove() end
        target = nil
    end
    local function spawn_target()
        clear_target()
        target_no = target_no + 1
        local unit = assert(y3.unit.create_unit(y3.player.get_by_id(31), target_key, point(0, 0), 180),
            'missing target template ' .. target_key)
        unit:add_state('禁止普攻')
        unit:add_state('禁止移动')
        unit:add_state('禁止施法')
        unit:set_attr('最大生命', TARGET_HP)
        unit:set_attr('生命恢复', 0)
        unit:set_attr('百分比生命恢复', 0)
        unit:set_hp(TARGET_HP)
        target = {unit=unit, id=target_no, hits=0, moving_hits=0, deaths=0, locked=false}
        if target_no == 1 then first_target = target end
        local current = target
        death_listener = unit:event('单位-死亡', function()
            current.deaths = current.deaths + 1
            current.locked = true
            record('DEATH', ('target=%d unit=%d hits=%d moving_hits=%d deaths=%d')
                :format(current.id, unit:get_id(), current.hits, current.moving_hits, current.deaths))
        end)
        record('TARGET', ('target=%d unit=%d hp=%.2f'):format(target_no, unit:get_id(), unit:get_hp()))
        respawn_at = nil
    end
    local function reset(next_mode)
        if move_guide then move_guide.reset() end
        world.feedback.clear('reset')
        if boss then boss.clear('reset') end
        boss_won,fixture_pause,edge_action=false,false,nil
        boss_death_message=nil
        if road then road.clear('reset') end
        if duo_stride then duo_stride.clear('reset') end
        freeze_world(false)
        if seal then seal.reset('reset'); seal_view.reset() end
        if spores then spores.reset('reset') end
        if world.chest then world.chest.reset('reset') end
        if fire_rite then fire_rite.reset('reset') end
        choice_view.reset()
        movement.reset()
        enemies.reset()
        growth_view.reset(nil)
        rescue.reset()
        rescue_view.reset()
        ghost.reset()
        combat.clear()
        element_view.reset()
        for _, shot in ipairs(shots) do release_shot(shot) end
        shots = {}
        clear_target()
        for _, slot in ipairs(players) do
            if slot.unit:is_exist() then slot.unit:remove() end
        end
        players, slots_by_id = {}, {}
        first_target = nil
        round, tick, cast_no, target_no, mode = round + 1, 0, 0, 0, next_mode
        if world.expedition then world.expedition.reset() end
        growth.reset()
        field_combat = next_mode == 'manual' and not legacy_check
        if field_check then
            enemies.set_spawning(false)
            enemies.set_ai(false)
            combat.set_autocast(false)
        end
        for id, spawn in ipairs(spawn_offsets) do
            local player = y3.player.get_by_id(id)
            -- In this Y3 build is_alive() requires both PLAYING and a USER controller.
            if player and player:is_alive() and not (managed_round and combat.has_left(id)) then
                local lane = spawn.y
                local unit = assert(y3.unit.create_unit(player, hero_key, point(spawn.x, lane), 0),
                    'missing hero template ' .. hero_key)
                unit:add_state('禁止普攻')
                unit:add_state('禁止施法')
                unit:set_attr('移动速度', 200)
                local slot = {id=id, player=player, unit=unit, lane=lane, moving_casts=0,role_id=roles and roles.get(id)}
                if slot.role_id then world.present_role(unit,slot.role_id,id) end
                players[#players + 1] = slot
                slots_by_id[id] = slot
                if field_combat then combat.register_hero(slot) end
                select_hero(slot)
                if mode == 'manual' and not input_context.test and not managed_round then
                    if camera.developer then
                        player:display_info('开发镜头：IJKL 平移，Q/E 转向，R/F 俯仰，滚轮或翻页键缩放。Home 找自己，End 看全图。')
                    else
                        player:display_info('WASD 或右键移动，逐影珠会自动攻击射程内最近的敌人。')
                    end
                end
                record('HERO', ('player=%d unit=%d x=%.2f y=%.2f path_ok=%d')
                    :format(id, unit:get_id(), unit:get_point():get_x(), unit:get_point():get_y(),
                        unit:can_walk_to(unit:get_point(), point(820, lane)) and 1 or 0))
            end
        end
        if #players == 0 then
            record('NO_PLAYERS', 'slots=1,2,3,4')
            return
        end
        if field_combat and managed_round then
            movement.set_paused(true)
            for _, slot in ipairs(players) do
                slot.unit:add_state('禁止移动')
                slot.unit:add_state('无法控制')
            end
        elseif field_combat then
            growth_view.reset(growth.state())
            rescue_view.update(rescue.state())
        else spawn_target() end
        for _, slot in ipairs(players) do
            if mode == 'scripted' then
                slot.unit:move_to_pos(point(820, slot.lane))
                record('MOVE_ORDER', ('player=%d x=%.2f y=%.2f'):format(slot.id, ox+820, oy+slot.lane))
            end
        end
        record('CAMP_MAP','map='..layout.map_id)
        record('READY', ('players=%d hero_key=%d target_key=%d fx=%d session=%s roster=%s encounter=%s')
            :format(#players, hero_key, field_combat and 0 or target_key, fx_key, tostring(session),
                table.concat(Arena.get_player_ids(), ','), field_combat and 'EN_001' or 'training'))
        if round == 1 or mode == 'scripted' then
            -- Each client contributes one local token through Y3's network sync channel.
            -- This diagnostic is read-only. Casts and the test result do not wait for peers.
            y3.player.with_local(function(client)
                local id = client:get_id()
                if slots_by_id[id] then
                    local token = ('%s-%d-%d-%d'):format(tostring(session), round, id, math.floor(os.clock()*1000000))
                    y3.sync.send('mifa_arena_peer', {round=round, token=token})
                end
            end)
        end
    end

    if managed_round then
        if expedition_enabled then boss=require('mifa_boss').new(world,combat) end
        if world.expedition then
            spores=require('mifa_nightspores').new(world,combat)
            world.chest=require('mifa_relic_chest').new(world,combat)
            world.request_extra_chest=world.chest.request_extra
            fire_rite=require('mifa_fire_rite').new(world,combat)
        end
        seal=require('mifa_seal').new(world,combat,options.seal_test or options.boss_edges or fault_pair)
        seal_view=require('mifa_seal_view').new(world)
        world.on_objective_death=seal.on_death
        local function online(id)
            local slot=slots_by_id[id]
            return slot~=nil and not slot.departed and not combat.has_left(id) and slot.player:is_alive()
        end
        if account_enabled and (not scenario_test or duo_check or slot_check or options.natural_party_test or options.common_upgrade_test) then
            local Roles=require 'mifa_roles'
            world.present_role=function(unit,role,id)
                unit:set_name(('P%d · %s'):format(id,Roles.catalog[role].name))
                unit:set_name_show_type('单位名')
            end
            roles=Roles.new{phase=function() return training.phase() end,round=input_context.round,online=online,
                apply=function(id,role)
                    slots_by_id[id].role_id=role
                    combat.select_role(id,role)
                end,record=record}
        end
        if account_enabled then
            local backend
            if fault_check then
                backend,input_context.fail_next_account_write=require('mifa_fault_pair_check').storage(run_id,record)
            elseif duo_check or slot_check or options.common_upgrade_test or options.natural_party_test and options.expanded_spells then
                backend=require('mifa_natural_party_check').room_accounts()
                if event_pin_check then input_context.test_relic_quests=require('mifa_event_pin_check').prepare(backend,run_id,record) end
                if chest_pin_check then
                    input_context.test_relic_quests=require('mifa_chest_pin_rights_check').prepare(backend,run_id,record)
                    input_context.relic_account_backend=backend
                end
                if options.common_upgrade_test and (arg.lua_mifa_reroll=='yes' or arg.lua_mifa_chest_check=='omenpair' or luck_store_check or refine_check) then
                    local funded_seats=arg.lua_mifa_chest_check=='luckstorepair' and 2 or 1
                    for seat=1,funded_seats do
                        assert(require('mifa_account').seed_legacy(y3.player.get_by_id(seat),'T'..run_id,
                            {balance=250,rank=0,hunt_unlocked=false,paid={}},backend))
                    end
                end
                if options.common_upgrade_test and arg.lua_mifa_card_action then
                    local action=arg.lua_mifa_card_action
                    assert(action=='banish' or action=='pin')
                    assert(require('mifa_account').seed_legacy(y3.player.get_by_id(1),'T'..run_id,
                        {balance=action=='pin' and 550 or 300,rank=0,hunt_unlocked=false,paid={}},backend))
                end
                if options.common_upgrade_test and (arg.lua_mifa_chest_check=='chestrewards' or scroll_check) then
                    assert(require('mifa_account').seed_legacy(y3.player.get_by_id(1),'T'..run_id,
                        {balance=300,rank=0,hunt_unlocked=false,paid={}},backend))
                end
            end
            account=require('mifa_account_session').new{
                settlement_handoff=settlement_handoff,
                player=y3.player.get_by_id,roster=Arena.get_player_ids,online=online,
                backend=backend,relic_quests=input_context.test_relic_quests,
                round=input_context.round,phase=function() return training.phase() end,
                profile_key=guide_phase and arg.lua_mifa_guide_profile or isolated_account and ('T'..run_id) or options.meta_test and options.meta_profile or nil,
                first_move_guide=not scenario_test or options.input_pair_test,
                test_recovery=options.meta_test=='first' or options.meta_test=='edges',
                hero=combat.hero,stats=combat.spell_stats,health_changed=combat.health_changed,record=record,
            }
            if not scenario_test or options.input_pair_test then
                world.needs_move_guide=function(id)
                    return account.needs_first_move(id) and training and training.phase()=='battle'
                        and not growth.paused() and combat.alive(combat.hero(id))
                end
                move_guide=require('mifa_first_move').new{
                    round=input_context.round,tick=input_context.tick,active=world.needs_move_guide,
                    done=account.first_move_done,
                    complete=function(id,input)
                        if not account.complete_first_move(id) then return false end
                        record('FIRST_MOVE_DONE',('player=%d input=%s'):format(id,input))
                        growth_view.refresh_move_guide()
                        return true
                    end,
                }
                input_context.on_hardware_move_intent=move_guide.keyboard
                input_context.cancel_move_guide_intent=move_guide.clear
            end
        end
        if account then world.on_quest_event=account.quest_event end
        world.on_seal_success=function(fact) return Arena.seal_completed(growth,account,fact) end
        world.on_nightspores_success=growth.on_event_success
        world.on_fire_rite_success=growth.on_event_success
        world.on_chest_open=growth.on_chest_open
        local field={move_guide=move_guide,feedback=world.feedback,boss=boss,road=road,duo_stride=duo_stride,
            freeze_world=freeze_world,movement=movement,seal=seal,seal_view=seal_view,spores=spores,chest=world.chest,
            fire_rite=fire_rite,enemies=enemies,growth=growth,rescue=rescue,rescue_view=rescue_view,
            growth_view=growth_view,choice_view=choice_view,ghost=ghost,combat=combat,element_view=element_view,record=record}
        training=require('mifa_training').new{
            run=run_id,round=input_context.round,tick=input_context.tick,record=record,test=options.round_test or options.boss_test~=nil,
            trace_stale_ack=options.meta_test=='dropchoice' and arg.lua_mifa_peer_loss=='lateackretry',
            save_backend=short_spell_check and require(short_spell_check).save_backend or nil,
            player=y3.player.get_by_id,paused=growth.paused,growth=growth.state,
            last_choice_message=growth.last_choice_message,
            expedition=world.expedition,account=account,roles=roles,
            settlement_handoff=settlement_handoff,
            disconnected=function(id)
                local reason=combat.departure_reason(id)
                if reason then return reason=='native_disconnect' end
                local state=y3.player.get_by_id(id):get_state()
                return state==y3.const.RoleStatus.LOST or state==y3.const.RoleStatus.NONE
            end,
            retire_unresponsive=function(id) combat.leave_seat(id,'settlement_unresponsive') end,
            pending_rewards=growth.has_pending_rewards,
            end_field=function() Arena.end_expedition_field(field) end,
            enter_boss=function()
                local region=layout.regions.boss
                for _,slot in ipairs(players) do
                    local unit=Arena.get_hero(slot.id)
                    if unit then
                        local x=region.x-660-(slot.id%2)*120
                        local y=region.y+(slot.id-2.5)*185
                        unit:stop();unit:set_point(point(x,y),false)
                        select_hero(slot)
                    end
                end
                combat.reanchor_still_stride()
                boss.start()
                record('BOSS_REGION',('x=%d y=%d radius=%d'):format(region.x,region.y,region.radius))
            end,
            boss_defeated=function() return boss_won end,
            lock_scene=function()
                movement.set_paused(true)
                combat.refresh_armor_edges()
                for _,slot in ipairs(players) do
                    local unit=Arena.get_hero(slot.id)
                    if unit then unit:stop();unit:add_state('禁止移动') end
                end
            end,
            online=online,
            prepare=function() reset('manual') end,
            start=function()
                if world.expedition then
                    record('EXPEDITION_DRAW','map='..layout.map_id..' boss=BS_001')
                    local count=world.expedition.population()
                    spores.start_round(count)
                    fire_rite.start_round(count)
                    world.expedition.step(0)
                end
                for _,slot in ipairs(players) do
                    if not slot.departed and slot.unit:is_exist() then
                        slot.unit:remove_state('禁止移动')
                        slot.unit:remove_state('无法控制')
                    end
                end
                movement.set_paused(false)
                if move_guide then
                    for _,slot in ipairs(players) do
                        if not slot.departed and not account.first_move_done(slot.id) then
                            move_guide.watch(slot.id,slot.unit)
                        end
                    end
                end
                growth_view.reset(growth.state())
                rescue_view.update(rescue.state())
            end,
            clean=function() Arena.clean_round(field) end,
        }
        round_view=require('mifa_training_view').new{
            feedback=world.feedback,local_setting_keys=not camera.developer,
            snapshot=training.state,submit=training.request,record=record,test=scenario_test,roles=roles,
            meta_snapshot=account and account.snapshot,meta_request=account and account.request,hero=Arena.get_hero,
        }
    end

    local function launch(slot)
        if not slot.player:is_alive() or not slot.unit:is_alive() or target.locked then return end
        local start, goal = slot.unit:get_point(), target.unit:get_point()
        local x, y = start:get_x(), start:get_y()
        local tx, ty = goal:get_x(), goal:get_y()
        local distance = math.sqrt((tx-x)^2 + (ty-y)^2)
        if distance > CAST_RANGE then return end
        local travel_ticks = math.max(1, math.ceil(distance * HZ / SPEED))
        cast_no = cast_no + 1
        local shot = {id=cast_no, slot=slot, target=target, start=tick, duration=travel_ticks,
                      x=x, y=y, tx=tx, ty=ty, resolved=false}
        shot.effect = y3.particle.create {type=fx_key, target=start, height=78, scale=0.22,
            time=travel_ticks/HZ+0.25, immediate=true}
        shots[#shots + 1] = shot
        local moving = slot.unit:is_moving()
        if moving then slot.moving_casts = slot.moving_casts + 1 end
        record('CAST', ('cast=%d player=%d target=%d moving=%d x=%.2f y=%.2f arrival=%d')
            :format(cast_no, slot.id, target.id, moving and 1 or 0, x, y, tick+travel_ticks))
    end
    local function hit(shot)
        local t = shot.target
        if shot.resolved or t ~= target or t.locked or not t.unit:is_alive() then return end
        shot.resolved = true
        local before = t.unit:get_hp()
        local after = math.max(0, before - DAMAGE)
        local moving = shot.slot.unit:is_moving()
        t.hits = t.hits + 1
        if moving then t.moving_hits = t.moving_hits + 1 end
        -- Lock the last hit before the synchronous unit death event or another projectile can enter.
        t.locked = after == 0
        local pos = t.unit:get_point()
        if t.locked then
            t.unit:kill_by(shot.slot.unit)
            respawn_at = tick + 3*HZ
        else
            t.unit:set_hp(after)
        end
        y3.particle.create {type=fx_key, target=pos, scale=0.65, height=80, time=1.2, immediate=true}
        record('HIT', ('cast=%d player=%d target=%d before=%.2f after=%.2f actual=%.2f moving=%d hits=%d')
            :format(shot.id, shot.slot.id, t.id, before, after,
                t.unit:is_exist() and t.unit:get_hp() or 0, moving and 1 or 0, t.hits))
    end
    local function advance_shots()
        local active = {}
        for _, shot in ipairs(shots) do
            if shot.target ~= target or target.locked or not target.unit:is_alive() then
                release_shot(shot)
                record('CANCEL', ('cast=%d player=%d target=%d reason=target_dead')
                    :format(shot.id, shot.slot.id, shot.target.id))
            else
                local elapsed = tick - shot.start
                if elapsed >= shot.duration then
                    release_shot(shot)
                    hit(shot)
                else
                    local f = elapsed / shot.duration
                    shot.effect:set_point(y3.point.create(shot.x+(shot.tx-shot.x)*f, shot.y+(shot.ty-shot.y)*f))
                    active[#active+1] = shot
                end
            end
        end
        shots = active
    end
    local function snapshot()
        local hp = target.unit:is_exist() and target.unit:get_hp() or 0
        for _, slot in ipairs(players) do
            local pos = slot.unit:get_point()
            record('STATE', ('player=%d x=%.2f y=%.2f moving=%d target=%d hp=%.2f hits=%d deaths=%d')
                :format(slot.id, pos:get_x(), pos:get_y(), slot.unit:is_moving() and 1 or 0,
                    target.id, hp, target.hits, target.deaths))
        end
    end
    local function step()
        world.feedback.step()
        if world.beam_view then world.beam_view.refresh() end
        if world.orbit_view then world.orbit_view.refresh() end
        if world.wings_view then world.wings_view.refresh() end
        if world.returnblade_view then world.returnblade_view.refresh() end
        if combat.familiar then combat.familiar.refresh_view() end
        if combat.falling then combat.falling.refresh_view() end
        if combat.hexbomb then combat.hexbomb.refresh_view() end
        if world.phantom_view then world.phantom_view.refresh() end
        if combat.rockyroad then combat.rockyroad.refresh_view() end
        if combat.barrage then combat.barrage.refresh_view() end
        if combat.scepter then combat.scepter.refresh_view() end
        if world.slam_view then world.slam_view.refresh() end
        if world.swipe_view then world.swipe_view.refresh() end
        if combat.scythe then combat.scythe.refresh_view() end
        if combat.vine then combat.vine.refresh_view() end
        if combat.dice then combat.dice.refresh_view() end
        if combat.tremor then combat.tremor.refresh_view() end
        if combat.buzzsaw then combat.buzzsaw.refresh_view() end
        if training then
            if move_guide then account.retry_first_moves() end
            if account then account.retry_quest_events() end
            training.control_step()
            round_view.step()
            if boss and (training.phase()=='prepare' or training.phase()=='battle' and tick<48) then
                boss.prepare_intro()
            end
            if training.phase()=='prepare' and (not scenario_test or options.natural_party_test) then
                choice_view.prepare_step()
            end
            if not fighting() then return end
        end
        if not field_combat and not target then return end
        if field_combat then
            if ghost.ended() then return end
            local hold=Arena.update_choice_pause(growth,frozen,fixture_pause,freeze_world,ghost.finish_if_down)
            if hold=='defeat' then return end
            if hold then
                if seal and training.phase()=='battle' and (not world.expedition or tick<world.expedition.limit) then update_event_view() end
                rescue_view.update(rescue.state())
                choice_view.step()
                return
            end
        end
        if world.expedition and training.phase()=='battle' and tick>=world.expedition.limit then
            if not ghost.finish_if_down() and not training.at_deadline() then growth.activate_pending() end
            return
        end
        tick = tick + 1
        if mode == 'scripted' and tick == 9*HZ then
            reset('manual')
            return
        end
        if road then road.step() end
        combat.refresh_armor_edges()
        if duo_stride then duo_stride.step() end
        movement.step()
        if move_guide then move_guide.step() end
        if field_combat then
            rescue.expire_shields()
            local boss_fight=training and training.phase()=='boss'
            if boss_fight then
                if edge_action then
                    local action=edge_action
                    edge_action=nil
                    action()
                end
                boss.step()
            else
                if seal then seal.before_combat() end
                if spores then spores.before_combat() end
                if world.chest then world.chest.before_combat() end
                if fire_rite then fire_rite.before_combat() end
                enemies.step(tick)
            end
            combat.step()
            element_view.step(tick)
            -- Resolve all hits due this tick before testing the party's last life.
            if boss_fight and boss_won then
                training.finish('win',boss_death_message);return
            end
            if ghost.finish_if_down() then return end
            if seal and not boss_fight then
                seal.after_combat()
                if spores then spores.after_combat() end
                if world.chest then world.chest.after_combat() end
                if fire_rite then fire_rite.after_combat() end
                update_event_view()
            end
            growth.step(true)
            rescue.step()
            if training and training.at_deadline() then return end
            growth.activate_pending()
            growth_view.step(tick)
            rescue_view.update(rescue.state())
            world.feedback.flush_tracking()
            freeze_world(growth.paused())
            choice_view.step()
            return
        end
        if respawn_at and tick >= respawn_at then spawn_target() end
        if tick % HZ == 0 then
            for _, slot in ipairs(players) do launch(slot) end
        end
        advance_shots()
        if tick % (HZ/2) == 0 then snapshot() end
        if mode == 'scripted' and tick == 8*HZ then
            local t = first_target
            local moving_casters = 0
            for _, slot in ipairs(players) do
                if slot.moving_casts > 0 then moving_casters = moving_casters + 1 end
            end
            local pass = t.hits == 3 and t.deaths == 1 and t.moving_hits == 3
                and target_no >= 2 and moving_casters == #players
            record('RESULT', ('pass=%d players=%d hits=%d moving_hits=%d deaths=%d target=%d current_target=%d respawns=%d moving_casters=%d')
                :format(pass and 1 or 0, #players, t.hits, t.moving_hits, t.deaths, t.id, target_no, target_no-1, moving_casters))
        end
    end
    y3.sync.onSync('mifa_arena_peer', function(data, source)
        if slots_by_id[source:get_id()] and type(data) == 'table' and data.round == round
            and type(data.token) == 'string' and data.token:match('^[%d-]+$') then
            record('PEER', ('source=%d token=%s'):format(source:get_id(), data.token))
        end
    end)
    y3.game:event('玩家-发送消息', function(_, data)
        if not started then return end
        local slot = slots_by_id[data.player:get_id()]
        if not slot then return end
        if data.str1 == 'mifa test' and not training then reset('scripted')
        elseif data.str1 == 'mifa reset' and not training then reset('manual')
        elseif data.str1 == 'mifa aim' then select_hero(slot) end
    end)
    camera.install_keys(Arena.get_hero)
    y3.timer.wait(0.3, function()
        install_wall_collision()
        -- This editor-placed scenery unit shares a template with the playable hero.
        -- Address only its placement, before the expedition creates any player heroes.
        -- The SDK resolves a placement via get_by_id and raises if absent; other maps may omit it.
        local placed = y3.unit.get_by_id(1)
        if placed and placed:is_exist() and placed:get_id() == 1
            and placed:get_key() == 134218426 and placed:get_owner():get_id() == 1 then
            local already_banned = placed:has_state('禁止普攻')
            if not already_banned then
                placed:stop()
                placed:add_state('禁止普攻')
            end
            record('SCENE_PLACED_ATTACK', ('placement=1 native=%d template=%d owner=%d was_banned=%d attack_banned=%d')
                :format(placed:get_id(), placed:get_key(), placed:get_owner():get_id(),
                    already_banned and 1 or 0, placed:has_state('禁止普攻') and 1 or 0))
        end
        started = true
        if options.meta_test=='edges' then
            require('mifa_account_edge_check').seed(y3.player.get_by_id(1),options.meta_profile,record)
        end
        if options.meta_test=='restart10' or options.meta_test=='soak30' then
            input_context.restart_watch=require('mifa_restart_check').watch(input_context,training,options.meta_test=='soak30' and 'SOAK30' or nil)
        end
        if training then training.initialize() else reset(mode) end
        local game_step=step
        if (arg.lua_mifa_overlap=='yes' or arg.lua_mifa_choice_visibility=='yes' or arg.lua_mifa_choice_graphics=='yes') and options.boss_test==4 then
            local profile=require('mifa_frame_profile').new(input_context)
            input_context.frame_profile=profile
            profile.method(world.feedback,'step','feedback')
            profile.method(training,'control_step','control')
            profile.method(round_view,'step','roundui')
            profile.method(road,'step','road')
            profile.method(movement,'step','move')
            profile.method(enemies,'step','enemies')
            profile.method(boss,'step','boss')
            profile.method(combat,'step','combat')
            profile.method(element_view,'step','elements')
            profile.method(seal,'before_combat','sealpre')
            profile.method(seal,'after_combat','sealpost')
            profile.method(seal_view,'update','sealui')
            profile.method(growth,'step','growth')
            if arg.lua_mifa_choice_visibility=='yes' or arg.lua_mifa_choice_graphics=='yes' then
                profile.method(growth,'control_step','growthcontrol')
            end
            profile.method(rescue,'step','rescue')
            profile.method(growth_view,'step','growthui')
            profile.method(rescue_view,'update','rescueui')
            profile.method(choice_view,'step','choiceui')
            game_step=profile.callback('game',step)
        elseif options.natural_party_test and arg.lua_mifa_choice_wait=='yes' and arg.lua_mifa_choice_display~='yes' and arg.lua_mifa_choice_pose~='yes' then
            game_step=require('mifa_frame_profile').choice_boundary(input_context,step)
        end
        y3.timer.loop(1/HZ, game_step)
        if scenario_test then
            input_context.training,input_context.round_view=training,round_view
            input_context.combat,input_context.enemies,input_context.point=combat,enemies,point
            input_context.ghost,input_context.rescue=ghost,rescue
            input_context.growth,input_context.choice_view=growth,choice_view
            input_context.growth_view,input_context.rescue_view=growth_view,rescue_view
            input_context.set_local_key=movement.set_local_key
            input_context.seal,input_context.seal_view=seal,seal_view
            input_context.chest=world.chest
            input_context.element_view=element_view
            input_context.expedition,input_context.road=world.expedition,road
            input_context.duo_stride=duo_stride
            input_context.pace_profile=options.pace_profile or 'tuned'
            input_context.boss,input_context.boss_edges=boss,options.boss_edges
            input_context.feedback,input_context.art_test=world.feedback,options.art_test
            if options.art_test and options.boss_test==4 then
                input_context.seek_art_boss=function()
                    assert(training.phase()=='battle' and not growth.paused())
                    tick=world.expedition.limit-1
                end
            end
            input_context.account,input_context.meta_test=account,options.meta_test
            if options.boss_edges then
                input_context.next_boss_step=function(action)
                    assert(training.phase()=='boss' and not edge_action and type(action)=='function')
                    edge_action=action
                end
                input_context.seek_handoff=function()
                    assert(training.phase()=='battle' and tick<50 and not growth.paused())
                    tick=world.expedition.limit-3
                end
            end
            if options.boss_edges or options.cardinal_test or still_cast_check or short_spell_check=='mifa_wings_check'
                or short_spell_check=='mifa_falling_check' or short_spell_check=='mifa_returnblade_check'
                or short_spell_check=='mifa_familiar_check' or short_spell_check=='mifa_hexbomb_check'
                or short_spell_check=='mifa_phantom_check' or short_spell_check=='mifa_rockyroad_check'
                or short_spell_check=='mifa_scepter_check' or short_spell_check=='mifa_slam_check'
                or short_spell_check=='mifa_barrage_check' or short_spell_check=='mifa_scythe_check'
                or short_spell_check=='mifa_swipe_check' or short_spell_check=='mifa_vine_check'
                or short_spell_check=='mifa_dice_check' or short_spell_check=='mifa_tremor_check'
                or short_spell_check=='mifa_buzzsaw_check' then
                input_context.set_test_pause=function(value) fixture_pause=value==true;freeze_world(fixture_pause or growth.paused()) end
            end
            input_context.expected_players=options.cardinal_test and 2 or options.meta_test and 1 or options.boss_test or options.pace_test or options.element_test or options.build_test or options.imprint_test
            input_context.expanded_spells=options.expanded_spells
            input_context.area=combat.area
            local check=options.cardinal_test and 'mifa_cardinal_check' or options.meta_test=='edges' and 'mifa_account_edge_check' or options.meta_test and 'mifa_account_check' or options.boss_test and 'mifa_boss_check' or options.pace_test and 'mifa_expedition_check' or options.element_test and 'mifa_element_check' or options.build_test and 'mifa_build_check' or options.imprint_test and 'mifa_imprint_check' or options.seal_test and 'mifa_seal_check' or options.round_peer and 'mifa_round_pair_check' or 'mifa_round_check'
            if options.meta_test=='restart10' then check='mifa_restart_check' end
            if short_spell_check then check=short_spell_check end
            if short_spell_check=='mifa_nightspores_check' then
                input_context.spores=spores
                input_context.revisit_spore_window=function()
                    assert(round>1 and training.phase()=='battle' and tick<100 and spores.state().phase=='waiting')
                    record('SPORE_FIXTURE_REVISIT',('from=%d to=%d'):format(tick,world.expedition.spores_start-1))
                    tick=world.expedition.spores_start-1
                end
                input_context.finish_spore_field=function()
                    assert(training.phase()=='battle' and spores.state().phase=='success' and not growth.paused())
                    record('SPORE_FIXTURE_BOSS',('from=%d to=%d'):format(tick,world.expedition.limit-1))
                    tick=world.expedition.limit-1
                end
                input_context.seek_last_spore_deadline=function()
                    local s=spores.state()
                    assert(round==4 and s.phase=='active' and s.remaining==1 and tick<s.deadline-1)
                    record('SPORE_FIXTURE_DEADLINE',('from=%d to=%d'):format(tick,s.deadline-1))
                    tick=s.deadline-1
                end
            end
            local seal_probe=({
                mifa_sealrelease_check={'seek_seal_release','SEALRELEASE_SEEK',1},
                mifa_hexbomb_check={'seek_field_seal','HEXBOMB_SEEK',23},
                mifa_phantom_check={'seek_field_seal','PHANTOM_SEEK',23},
                mifa_stepmark_check={'seek_stepmark_seal','STEPMARK_SEEK',13},
                mifa_seeking_check={'seek_beam_seal','SEEKING_SEEK',14},
                mifa_forkbeam_check={'seek_beam_seal','FORKBEAM_SEEK',14},
                mifa_beamaura_check={'seek_beam_seal','BEAMAURA_SEEK',15},
            })[short_spell_check]
            if seal_probe then
                input_context[seal_probe[1]]=function()
                    local target=world.expedition.seal_start-1
                    assert(training.phase()=='battle' and not growth.paused() and growth.state().level==seal_probe[3] and tick<target)
                    record(seal_probe[2],('from=%d to=%d'):format(tick,target))
                    tick=target
                end
            end
            if options.meta_test=='soak30' then check='mifa_soak_check' end
            if options.meta_test=='resourceprobe' then check='mifa_resource_memory_check' end
            if fault_check then
                input_context.expected_players=fault_pair and 2 or 1
                check='mifa_fault_pair_check'
            end
            if options.mobload_test then
                assert(options.mobload_test==options.boss_test and (options.mobload_test==2 or options.mobload_test==4),
                    'mobload requires two or four matching boss scenario seats')
                check='mifa_mobload_check'
            end
            if arg.lua_mifa_overlap=='yes' then
                assert((options.boss_test==2 or options.boss_test==4) and not options.developer_camera,
                    'overlap requires two or four real seats and the game camera')
                input_context.seek_overlap=function(to_tick)
                    assert(training.phase()=='battle' and not growth.paused() and tick<to_tick
                        and (to_tick==7199 or to_tick==9599),'invalid overlap fixture seek')
                    record('OVERLAP_SEEK',('from=%d to=%d'):format(tick,to_tick))
                    tick=to_tick
                end
                check='mifa_overlap_check'
            end
            if options.camera_pair_test then
                assert(options.boss_test==2 and not options.developer_camera,'campair requires two seats and normal follow')
                check='mifa_camera_pair_check'
            end
            if options.input_pair_test then
                assert(options.boss_test==2 and not options.developer_camera,'input pair requires two seats and normal follow')
                check=guide_phase and 'mifa_first_move_check' or 'mifa_input_pair_check'
            end
            if options.identity_pair_test then
                assert(options.boss_test==2 and not options.developer_camera,'identity pair requires two seats and normal follow')
                check='mifa_identity_pair_check'
            end
            if duo_check or slot_check then
                assert(options.pace_test==2 and roles,'role check requires two expedition seats')
                input_context.expected_players=2
                input_context.role_selection=roles
                input_context.role_view={test_native_click=round_view.test_native_click,inspect=round_view.inspect_roles}
                check=slot_check and 'mifa_slot_gate_check' or 'mifa_duo_roles_check'
            end
            if options.common_upgrade_test then
                assert(roles and options.pace_test and not options.expanded_spells,'common upgrades require the ordinary expedition card pool')
                input_context.role_selection=roles
                check=options.pace_test==1 and 'mifa_common_upgrade_check' or 'mifa_common_party_check'
                if arg.lua_mifa_reroll=='yes' then check='mifa_reroll_check' end
                if arg.lua_mifa_chest_check then
                    assert(original_chest_check or scroll_check or stride_check or shard_heal_check or armor_check or omen_check or companion_check or still_check or backwater_check or crit_heal_check or attune_relic_check or still_cast_check or risk_stride_check or luck_store_check or potion_check or battle_relic_check or growth_relic_check or refine_check or chest_pin_check or event_pin_check)
                    if growth_relic_check or event_pin_check then
                        check=event_pin_check and 'mifa_event_pin_check' or 'mifa_growth_relic_check'
                        input_context.seek_echo_objective=function(event)
                            local first=({EV_002=world.expedition.seal_start,EV_001=world.expedition.spores_start})[event]
                            assert(first and training.phase()=='battle' and not growth.paused() and tick<first)
                            record('GROWTH_RELIC_TEST_SEEK',('event_id=%s from=%d to=%d'):format(event,tick,first-1))
                            tick=first-1
                            return first
                        end
                    elseif chest_pin_check then check='mifa_chest_pin_rights_check'
                    elseif refine_check then check='mifa_common_refine_check'
                    elseif battle_relic_check then check='mifa_battle_relic_check'
                    elseif potion_check then check='mifa_potion_check'
                    elseif luck_store_check then check='mifa_luck_store_check'
                    elseif risk_stride_check then check='mifa_risk_stride_check'
                    elseif still_cast_check then check='mifa_still_cast_check'
                    elseif attune_relic_check then check='mifa_attune_relic_check'
                    elseif crit_heal_check then check='mifa_crit_heal_check'
                    elseif backwater_check then check='mifa_backwater_check'
                    elseif still_check then check='mifa_still_check'
                    elseif companion_check then check='mifa_companion_check'
                    elseif omen_check then check='mifa_omen_check'
                    elseif armor_check then check='mifa_armor_edge_check'
                    elseif shard_heal_check then check='mifa_shard_heal_check'
                    elseif stride_check then check='mifa_stride_check'
                    elseif scroll_check then check='mifa_renewal_scroll_check'
                    else check='mifa_relic_chest_check' end
                    input_context.chest_spores=spores
                    input_context.seek_next_chest=function()
                        local state=input_context.chest.state()
                        assert(training.phase()=='battle' and not growth.paused() and not state.active and tick<state.next_tick)
                        record('CHEST_FIXTURE_SEEK',('from=%d to=%d'):format(tick,state.next_tick-1))
                        tick=state.next_tick-1
                    end
                end
                if arg.lua_mifa_card_action then
                    check='mifa_card_actions_check'
                    if arg.lua_mifa_card_action=='banish' then
                        input_context.seek_banish_seal=function()
                            assert(training.phase()=='battle' and not growth.paused() and tick<world.expedition.seal_start)
                            record('BANISH_FIXTURE',('stage=seek_seal from=%d to=%d'):format(tick,world.expedition.seal_start-1))
                            tick=world.expedition.seal_start-1
                        end
                    end
                end
            end
            observe=require(options.art_test and 'mifa_art_check' or check).start(input_context)
        elseif options.round_reader then
            require('mifa_round_read').start{writer_id=options.round_reader,rounds=options.read_rounds,record=record}
        elseif options.save_phase then
            local archives={yes='mifa_rights_archive_check',capacity='mifa_capacity_archive_check',receipts='mifa_receipt_archive_check'}
            local checker=archives[arg.lua_mifa_rights_archive] or 'mifa_test_save_check'
            require(checker).start {
                phase=options.save_phase, token=options.save_token, run=run_id, record=record,
            }
        elseif options.direction_test then
            input_context.set_local_key = movement.set_local_key
            require('mifa_direction_check').start(input_context)
        elseif options.combat_test or options.spitter_test or options.growth_test or options.choice_test or options.coop_test or options.rescue_test then
            input_context.set_local_key = movement.set_local_key
            input_context.combat, input_context.enemies, input_context.point = combat, enemies, point
            input_context.reset = function() reset('manual') end
            if options.rescue_test then
                input_context.growth, input_context.ghost = growth, ghost
                input_context.rescue, input_context.rescue_view = rescue, rescue_view
                observe = require('mifa_rescue_check').start(input_context)
            elseif options.coop_test then
                input_context.growth, input_context.ghost = growth, ghost
                observe = require('mifa_coop_check').start(input_context)
            elseif options.choice_test then
                input_context.growth, input_context.choice_view = growth, choice_view
                if seeded_choice_check then
                    observe=require('mifa_choice_replay_check').start(input_context,seeded_choice_check)
                else
                    observe=require('mifa_choice_check').start(input_context)
                end
            elseif options.growth_test then
                input_context.growth, input_context.growth_view = growth, growth_view
                observe = require('mifa_growth_check').start(input_context)
            elseif options.spitter_test then
                observe = require('mifa_spitter_check').start(input_context)
            else
                input_context.growth=growth
                require('mifa_combat_check').start(input_context)
            end
        elseif options.wasd_test == 'injected' then
            input_context.set_local_key = movement.set_local_key
            require('mifa_wasd_test').start(input_context)
        elseif options.field_test then
            input_context.set_local_key = movement.set_local_key
            require('mifa_field_check').start(input_context)
        elseif options.wall_test then
            input_context.set_local_key = movement.set_local_key
            require('mifa_wall_check').start(input_context)
        end
    end)
end
return Arena
