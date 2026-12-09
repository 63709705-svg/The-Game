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

local function emit(message)
    -- The local role ID is a log label only. It never feeds simulation or scheduling.
    y3.player.with_local(function(client)
        log.info(('[MIFA] client=%d %s'):format(client:get_id(), message))
    end)
end

function Arena.start(options)
    if running then return end
    running = true
    options = options or {}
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
    local isolated_account=options.art_test or options.identity_pair_test or options.input_pair_test or options.natural_party_test or duo_check
    local account_enabled=expedition_enabled and (not scenario_test or options.meta_test~=nil or isolated_account)
    local short_spell_check=arg.lua_mifa_piercing=='yes' and 'mifa_piercing_check'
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
    local training, round_view, seal, seal_view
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
    local world = {point=point, tick=input_context.tick, round=input_context.round, record=record,
        roster=Arena.get_player_ids, hero=Arena.get_hero, layout=layout, fx=fx_key, managed_round=managed_round,meta_damage=account_enabled}
    world.feedback=require('mifa_feedback').new(world)
    local element_view = require('mifa_element_view').new(world)
    world.on_element_state,world.on_element_knock=element_view.state,element_view.knock
    world.element_projectile_type,world.element_layer=element_view.projectile_type,element_view.layer
    world.element_impact_type=element_view.impact_type
    world.expanded_spells=options.expanded_spells or options.cardinal_test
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
    local road=expedition_enabled and require('mifa_road').new(world,combat)
    local boss,boss_won,fixture_pause,edge_action=nil,false,false,nil
    local ghost = require('mifa_ghost').new(world,combat)
    local rescue = require('mifa_rescue').new(world,combat)
    local rescue_view = require('mifa_rescue_view').new(world)
    world.on_rescue = rescue_view.revived
    world.on_hero_death=function(h,...)
        if road then road.release(h,'death') end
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
    world.on_boss_defeated=function() boss_won=true end
    local growth = require('mifa_progression').new(world,combat,{
        pace=expedition_enabled and (options.pace_profile or 'tuned') or nil,
        choices=not (options.combat_test or options.spitter_test or options.mobload_test),
        legacy_choices=field_check or options.seal_test or options.round_test or options.imprint_test~=nil,
        debug_imprints=options.build_test~=nil and options.build_test>1,
        unlocked_imprint=account_enabled and function(id,option) return account.imprint(id,option) end or nil,
    })
    world.hero_build=function(id) return combat.spell_stats(combat.hero(id)) end
    world.choice_paused=growth.paused
    local growth_view = require('mifa_growth_view').new(world)
    local choice_view = require('mifa_choice_view').new {
        feedback=world.feedback,expanded_spells=options.expanded_spells,
        snapshot=growth.choice_state, submit=growth.submit, record=record, test=options.choice_test or scenario_test,
    }
    world.on_choice_award=function(seat,option,change)
        if option=='EL_1' or option=='EL_4' then element_view.attune(combat.hero(seat),option) end
        choice_view.on_award(seat,option,change)
        growth_view.build_changed(seat)
    end
    world.on_enemy_death = function(actor,x,y)
        if training then training.enemy_died(actor) end
        return growth.on_enemy_death(actor,x,y)
    end
    world.on_hero_left = function(id)
        local h=combat.hero(id)
        local slot=slots_by_id[id]
        if slot and slot.unit==h.unit then slot.departed=true; slot.control_unit=nil end
        if road then road.release(h,'left') end
        rescue.leave(id)
        ghost.release(h,'left')
        growth.leave_seat(id)
        if field_combat and not ghost.ended() and fighting() then
            rescue_view.update(rescue.state())
        end
    end
    world.on_orb_spawn = growth_view.drop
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
    world.on_defeat=function()
        if training then training.finish('loss'); return end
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
        world.feedback.clear('reset')
        if boss then boss.clear('reset') end
        boss_won,fixture_pause,edge_action=false,false,nil
        if road then road.clear('reset') end
        freeze_world(false)
        if seal then seal.reset('reset'); seal_view.reset() end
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
        seal=require('mifa_seal').new(world,combat,options.seal_test or options.boss_edges or fault_pair)
        seal_view=require('mifa_seal_view').new(world)
        world.on_objective_death=seal.on_death
        local function online(id)
            local slot=slots_by_id[id]
            return slot~=nil and not slot.departed and not combat.has_left(id) and slot.player:is_alive()
        end
        if account_enabled and (not scenario_test or duo_check) then
            local Roles=require 'mifa_roles'
            world.present_role=function(unit,role,id)
                unit:set_name(('P%d · %s'):format(id,Roles.catalog[role].name))
                unit:set_name_show_type('单位名')
                unit:set_outline_visible(role=='CH_002')
                if role=='CH_002' then
                    y3.game.set_object_color(unit,255,180,92,46,1)
                    unit:set_outlined_color(250,164,66)
                else
                    y3.game.set_object_color(unit,255,255,255,0,1)
                end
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
            elseif duo_check or options.natural_party_test and options.expanded_spells then
                backend=require('mifa_natural_party_check').room_accounts()
            end
            account=require('mifa_account_session').new{
                player=y3.player.get_by_id,roster=Arena.get_player_ids,online=online,
                backend=backend,
                round=input_context.round,phase=function() return training.phase() end,
                profile_key=isolated_account and ('T'..run_id) or options.meta_test and options.meta_profile or nil,
                test_recovery=options.meta_test=='first' or options.meta_test=='edges',
                hero=combat.hero,stats=combat.spell_stats,record=record,
            }
        end
        world.on_seal_success=function(fact)
            if account then account.seal_completed() end
            growth.on_seal_success(fact)
        end
        training=require('mifa_training').new{
            run=run_id,round=input_context.round,tick=input_context.tick,record=record,test=options.round_test or options.boss_test~=nil,
            save_backend=short_spell_check and require(short_spell_check).save_backend or nil,
            player=y3.player.get_by_id,paused=growth.paused,growth=growth.state,
            expedition=world.expedition,account=account,roles=roles,
            pending_rewards=function()
                if growth.paused() then return true end
                for id=1,4 do if #growth.queue(id)>0 then return true end end
                return false
            end,
            end_field=function()
                world.feedback.clear('field_end')
                local event=seal.state()
                local unclaimed=0
                for id=1,4 do unclaimed=unclaimed+#growth.queue(id) end
                road.clear('boss')
                seal.reset('boss'); seal_view.reset()
                enemies.reset(); enemies.set_ai(false); enemies.set_spawning(false)
                local old=combat.begin_boss()
                element_view.reset()
                local orbs=growth.clear_drops('boss')
                record('BOSS_FIELD_CLEARED',('enemies=%d objectives=%d orbs=%d projectiles=%d event=%s seals=%d pending=%d')
                    :format(old.enemies,old.objectives,orbs,old.projectiles,event.phase,event.remaining,unclaimed))
            end,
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
                boss.start()
                record('BOSS_REGION',('x=%d y=%d radius=%d'):format(region.x,region.y,region.radius))
            end,
            boss_defeated=function() return boss_won end,
            lock_scene=function()
                movement.set_paused(true)
                for _,slot in ipairs(players) do
                    local unit=Arena.get_hero(slot.id)
                    if unit then unit:stop();unit:add_state('禁止移动') end
                end
            end,
            online=online,
            prepare=function() reset('manual') end,
            start=function()
                if world.expedition then world.expedition.step(0) end
                for _,slot in ipairs(players) do
                    if not slot.departed and slot.unit:is_exist() then
                        slot.unit:remove_state('禁止移动')
                        slot.unit:remove_state('无法控制')
                    end
                end
                movement.set_paused(false)
                growth_view.reset(growth.state())
                rescue_view.update(rescue.state())
            end,
            clean=function()
                world.feedback.clear('round_ended')
                if boss then boss.clear('round_ended') end
                if road then road.clear('round_ended') end
                freeze_world(false)
                movement.set_paused(true)
                seal.reset('round_ended')
                seal_view.reset()
                enemies.reset()
                enemies.set_ai(false)
                enemies.set_spawning(false)
                growth.finish_round()
                rescue.finish()
                rescue_view.reset()
                growth_view.reset(nil)
                choice_view.reset()
                ghost.reset()
                combat.clear('round_ended')
                element_view.reset()
            end,
        }
        round_view=require('mifa_training_view').new{
            feedback=world.feedback,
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
            training.control_step()
            round_view.step()
            if training.phase()=='prepare' and (not scenario_test or options.natural_party_test) then
                choice_view.prepare_step()
            end
            if not fighting() then return end
        end
        if not field_combat and not target then return end
        if field_combat then
            if ghost.ended() then return end
            local waiting=frozen or growth.paused()
            if waiting and ghost.finish_if_down() then return end
            growth.control_step()
            freeze_world(growth.paused() or fixture_pause)
            if waiting or frozen then
                if seal and training.phase()=='battle' and (not world.expedition or tick<world.expedition.limit) then seal_view.update(seal.state()) end
                rescue_view.update(rescue.state())
                choice_view.step()
                return
            end
        end
        if world.expedition and training.phase()=='battle' and tick>=world.expedition.limit then
            training.at_deadline()
            return
        end
        tick = tick + 1
        if mode == 'scripted' and tick == 9*HZ then
            reset('manual')
            return
        end
        if road then road.step() end
        movement.step()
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
                enemies.step(tick)
            end
            combat.step()
            element_view.step(tick)
            -- Resolve all hits due this tick before testing the party's last life.
            if boss_fight and boss_won then training.finish('win');return end
            if ghost.finish_if_down() then return end
            if seal and not boss_fight then seal.after_combat(); seal_view.update(seal.state()) end
            growth.step(true)
            rescue.step()
            if training and training.at_deadline() then return end
            growth.activate_pending()
            growth_view.step(tick)
            rescue_view.update(rescue.state())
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
            input_context.element_view=element_view
            input_context.expedition,input_context.road=world.expedition,road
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
            if options.boss_edges or options.cardinal_test or short_spell_check=='mifa_wings_check'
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
            local seal_probe=({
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
                check='mifa_input_pair_check'
            end
            if options.identity_pair_test then
                assert(options.boss_test==2 and not options.developer_camera,'identity pair requires two seats and normal follow')
                check='mifa_identity_pair_check'
            end
            if duo_check then
                assert(options.pace_test==2 and roles,'role check requires two expedition seats')
                input_context.expected_players=2
                input_context.role_selection=roles
                input_context.role_view={test_native_click=round_view.test_native_click,inspect=round_view.inspect_roles}
                check='mifa_duo_roles_check'
            end
            observe=require(options.art_test and 'mifa_art_check' or check).start(input_context)
        elseif options.round_reader then
            require('mifa_round_read').start{writer_id=options.round_reader,rounds=options.read_rounds,record=record}
        elseif options.save_phase then
            require('mifa_test_save_check').start {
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
                observe = require('mifa_choice_check').start(input_context)
            elseif options.growth_test then
                input_context.growth, input_context.growth_view = growth, growth_view
                observe = require('mifa_growth_check').start(input_context)
            elseif options.spitter_test then
                observe = require('mifa_spitter_check').start(input_context)
            else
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
