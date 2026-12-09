-- Native damage, cast receipts and simulation time share one combat instance per arena.
local Combat = {}
local Build = require 'mifa_spell_build'
local Trace = require 'mifa_event_trace'
local Relics = require 'mifa_relics'
local HealthReceipt = require 'mifa_health_receipt'
local StillStride=require 'mifa_still_stride'
local ShockStride=require 'mifa_shock_stride'
local Motion=require 'mifa_motion_sample'
local Area = require 'mifa_area_spells'
local Elements = require 'mifa_elements'
local Spitter=require 'mifa_spitter'
local first_terrain=Spitter.first_terrain
local SPELL = {speed_per_tick=60,lifetime=60,friendly_percent=10}
-- Reuse the short vanishing wisp from the ground-mark family. Only missed orbs use it.
local ORB_FADE_FX,ORB_FADE_TICKS=102724,12
local AREA_SPELLS={'SP_007','SP_013','SP_018'}
local EXPANDED_AUTO_SPELLS={'SP_007','SP_013','SP_006','SP_011','SP_018','SP_005','SP_002','SP_004',
    'SP_008','SP_012','SP_010','SP_009','SP_014','SP_015','SP_016','SP_017','SP_019','SP_020','SP_021','SP_022',
    'SP_023','SP_024','SP_025'}
local CONTACT_EPSILON=1e-7 -- centimetres; the wall sweep returns a fraction of the same segment.
-- Project combat baselines. The catalogue specifies the card increments only.
local BASE_CRIT_PERCENT, DAMAGE_RETAINED_PER_ARMOR = 150, .99

local function damage_after_armor(amount,armor)
    if armor>0 then return amount*DAMAGE_RETAINED_PER_ARMOR^armor end
    return amount
end

local function position(actor)
    local p = actor.unit:get_point()
    return p:get_x(), p:get_y()
end

-- Entry distance for the projectile center along this tick's segment. A circle already touching starts at zero.
local function entry_distance(dx, dy, ux, uy, length, radius)
    if dx*dx + dy*dy <= radius*radius then return 0 end
    local along = dx*ux + dy*uy
    if along <= 0 or along > length + radius then return nil end
    local across = dx*uy - dy*ux
    if math.abs(across) > radius then return nil end
    local entry = math.max(0, along - math.sqrt(math.max(0, radius*radius - across*across)))
    if entry <= length then return entry end
end

local function show_friendly_hit(source, target, loss)
    y3.player.with_local(function(viewer)
        local seat = viewer:get_id()
        local amount = ('%.2f'):format(loss):gsub('0+$',''):gsub('%.$','')
        if seat == source.id then
            y3.ui.display_message(viewer, ('误伤 P%d · %s 伤害'):format(target.id,amount), 1.5, false)
        elseif seat == target.id then
            y3.ui.display_message(viewer, ('被 P%d 误伤 · %s 伤害'):format(source.id,amount), 1.5, false)
        end
    end)
end

function Combat.new(ctx)
    local friendly_fire=ctx.friendly_fire~=false
    local api = {}
    local field_modules,field_cast={},{}
    local auto_spells=ctx.expanded_spells and EXPANDED_AUTO_SPELLS or AREA_SPELLS
    local actions=require('mifa_unit_actions').new(ctx)
    ctx.actions=actions
    local actors, guests, heroes, pending = {}, {}, {}, {}
    local objectives = {}
    local ranged_tickets, absent_roles = {}, {}
    local boss_actor
    local impacts = {}
    local next_enemy, next_cast = 10, 0
    local auto = true
    local bursts, finished, paused = {}, false, false
    local projectile_encounter,projectile_close_reason=0,nil
    local stepped_round,stepped_tick

    local function report_cancel(ticket,reason)
        ctx.record('BURST_CANCEL',('source=%d burst=%d shot=2 due=%d reason=%s')
            :format(ticket.source.id,ticket.first,ticket.due,reason))
    end
    local function cancel_bursts(source,reason)
        if source and source.area_credit then
            for _,module in ipairs(field_modules) do module.remove(source,reason) end
            for spell in pairs(field_cast) do source.area_credit[spell]=nil end
            if api.wings then
                api.wings.remove(source,reason)
                source.area_credit.SP_004=nil
            end
            if api.orbit then
                api.orbit.remove(source,reason)
                source.area_credit.SP_002=nil
            end
            if api.beam then
                api.beam.remove(source,reason)
                source.area_credit.SP_001=nil
            end
            if source.departed or source.solar_area or source.build.SP_005 then api.area.cancel_owned(source,reason) end
            source.area_credit.SP_018,source.area_credit.SP_005=nil,nil
        end
        if source and source.missile_epoch then source.missile_epoch=source.missile_epoch+1 end
        if not source then projectile_encounter,projectile_close_reason=projectile_encounter+1,reason end
        if api.cardinal then api.cardinal.cancel(source) end
        for i=#bursts,1,-1 do
            if not source or bursts[i].source==source then
                report_cancel(table.remove(bursts,i),reason)
            end
        end
    end
    function api.pending_bursts()
        return #bursts+(api.cardinal and api.cardinal.pending() or 0)
    end

    local function registered(actor)
        return actor and actor.round == ctx.round() and actors[actor.id] == actor
    end
    function api.alive(actor)
        return registered(actor) and not actor.locked and not actor.departed and not actor.ghost
            and actor.unit:is_exist() and actor.unit:is_alive()
            and (not actor.player or actor.player:is_alive())
    end
    function api.targetable(actor)
        return api.alive(actor) and not actor.unit:has_state('无敌')
    end
    -- Solar pulses are instantaneous; cover follows the holder between pulses as well.
    local function lamp_guard(build,x,y)
        local armor=Build.lamp_guard_armor(build)
        if armor==0 then return 0 end
        local radius=Build.radius(build,'SP_018')
        for _,enemy in ipairs(guests) do
            if api.alive(enemy) and Area.in_radius(x,y,enemy,radius) then return armor end
        end
        return 0
    end
    local function armor_edge_active(actor)
        return not finished and actor.build.relics and actor.build.relics.RL_019 and api.alive(actor)
    end
    local function companion_active(actor)
        return actor and actor.build and actor.build.relics and actor.build.relics.RL_021
            and not finished and api.alive(actor)
    end
    local function nearby_armor(actor,parts)
        if not companion_active(actor) then return 0 end
        local x,y=position(actor)
        local total=0
        for _,ally in ipairs(heroes) do
            if ally~=actor and api.alive(ally) then
                local ax,ay=position(ally)
                local contribution=Relics.companion_points(math.sqrt((ax-x)^2+(ay-y)^2))
                if parts then parts[ally.id]=contribution end
                total=total+contribution
            end
        end
        return total
    end
    function api.companion_armor(actor)
        local parts={0,0,0,0}
        return nearby_armor(actor,parts),parts
    end
    local function backwater_armor(actor)
        if not (actor.build.relics and actor.build.relics.RL_023) or finished or not api.alive(actor) then return nil end
        return Relics.backwater_points(actor.unit:get_hp(),actor.unit:get_attr('最大生命'))
    end
    local function current_armor(actor,companion,x,y,backwater)
        if companion==nil then companion=nearby_armor(actor) end
        if backwater==nil then backwater=backwater_armor(actor) or 0 end
        local guard=0
        if Build.lamp_guard_armor(actor.build)>0 then
            if not x then x,y=position(actor) end
            guard=lamp_guard(actor.build,x,y)
        end
        return math.max(0,Build.effective_bonus(actor.build,'UG_003',companion,backwater)+guard),guard,companion,backwater
    end
    function api.hero_armor(actor)
        if finished or not api.alive(actor) or actor.team~='hero' then return 0,0,0 end
        return current_armor(actor)
    end
    local nearby_parts={0,0,0,0}
    local function sync_companion(actor,clear)
        local active=not clear and companion_active(actor)
        local old=actor.companion_sources
        if not active and not old then return 0,false end
        for seat=1,4 do nearby_parts[seat]=0 end
        local total=active and nearby_armor(actor,nearby_parts) or 0
        if active and old and old[1]==nearby_parts[1] and old[2]==nearby_parts[2]
            and old[3]==nearby_parts[3] and old[4]==nearby_parts[4] then return total,false end
        actor.companion_sources=active and {table.unpack(nearby_parts)} or nil
        actor.build.companion_armor=active and total or nil
        ctx.record('COMPANION_ARMOR',('player=%d active=%d armor=%d p1=%d p2=%d p3=%d p4=%d')
            :format(actor.id,active and 1 or 0,total,table.unpack(nearby_parts)))
        return total,true
    end
    api.still_stride_state=StillStride.state
    api.shock_stride_state=ShockStride.state
    function api.reanchor_still_stride(hero)
        local tick=ctx.tick()
        local function reanchor(actor)
            StillStride.reanchor(actor,tick)
            Motion.reanchor(actor,actor.still_cast_motion,tick)
        end
        if hero then reanchor(hero) else for _,actor in ipairs(heroes) do reanchor(actor) end end
    end
    local function sync_still_cast(actor,active,tick)
        local rec=actor.still_cast_motion
        local pct
        if not active then
            actor.still_cast_motion=nil
        elseif not rec then
            actor.still_cast_motion={}
            Motion.reanchor(actor,actor.still_cast_motion,ctx.tick())
            return
        elseif tick then
            local moved=Motion.moved(actor,rec,tick)
            if moved==nil then return end
            if not moved then pct=Relics.cards.RL_002.stationary_cast_speed_pct end
        else
            return
        end
        if actor.build.stationary_cast_speed_pct~=pct then
            actor.build.stationary_cast_speed_pct=pct
            ctx.record('STATIONARY_CAST',('player=%d active=%d percent=%d'):format(actor.id,pct and 1 or 0,pct or 0))
            if ctx.on_still_cast_change then ctx.on_still_cast_change(actor.id) end
        end
    end
    local function sync_risk_stride(actor,clear)
        local owns=actor.build.relics and actor.build.relics.RL_003
        local prior=actor.risk_stride_bonus or 0
        local pct=not clear and owns and not finished and api.alive(actor)
            and not (ctx.round_ended and ctx.round_ended())
            and Relics.risk_stride_percent(actor.unit:get_hp(),actor.unit:get_attr('最大生命')) or 0
        local bonus=0
        if pct>0 then
            -- Remove all existing percentage layers before applying this one to native speed.
            local other=(actor.still_stride and actor.still_stride.bonus or 0)
                +(actor.armor_edge_speed_delta or 0)+(actor.duo_stride_speed_bonus or 0)
            bonus=math.max(0,actor.unit:get_attr('移动速度')-prior-other)*pct/100
        end
        local changed=math.abs(bonus-prior)>.001 or (bonus==0 and prior~=0)
        if changed then
            if actor.unit:is_exist() then actor.unit:add_attr('移动速度',bonus-prior,'增益') end
            actor.risk_stride_bonus=bonus~=0 and bonus or nil
        end
        local previous=actor.build.risk_stride_move_pct or 0
        actor.build.risk_stride_move_pct=pct~=0 and pct or nil
        if previous~=pct then
            ctx.record('RISK_STRIDE',('player=%d percent=%d previous=%d bonus=%.6f'):format(actor.id,pct,previous,bonus))
            if ctx.on_risk_stride_change then ctx.on_risk_stride_change(actor.id) end
        end
        return changed
    end
    local function sync_armor(actor,clear,tick)
        local held=actor.build.relics
        if (held and held.RL_002) or actor.still_cast_motion then
            local active=not clear and not finished and held and held.RL_002 and api.alive(actor)
                and not (ctx.round_ended and ctx.round_ended())
            sync_still_cast(actor,active,tick)
        end
        if (held and held.RL_022) or actor.still_stride then
            local active=not clear and not finished and held and held.RL_022 and api.alive(actor)
                and not (ctx.round_ended and ctx.round_ended())
            StillStride.sync(ctx,actor,active,tick)
        end
        local companion,changed=sync_companion(actor,clear)
        local backwater=not clear and backwater_armor(actor) or nil
        if actor.build.backwater_armor~=backwater then
            actor.build.backwater_armor=backwater
            changed=true
            ctx.record('BACKWATER_ARMOR',('player=%d active=%d armor=%d'):format(actor.id,backwater~=nil and 1 or 0,backwater or 0))
        end
        local active=not clear and armor_edge_active(actor)
        local previous=actor.armor_edge_amount
        if not active and previous==nil then
            if changed and ctx.on_armor_edge_change then ctx.on_armor_edge_change(actor.id) end
            return 0,0
        end
        local armor,guard=0,0
        if active then armor,guard=current_armor(actor,companion,nil,nil,backwater or 0) end
        local damage_pct,move_pct=Build.armor_edge_rates(armor)
        local unit=actor.unit
        local exists=unit:is_exist()
        local before=exists and unit:get_attr('移动速度') or 0
        local prior=actor.armor_edge_speed_delta or 0
        -- Remove both percentage modifiers before deriving the same build's unarmored speed.
        local base=math.max(0,before-prior-(actor.duo_stride_speed_bonus or 0))
        local delta=base*move_pct/100
        local speed_changed=math.abs(delta-prior)>.001 or not active and prior~=0
        if previous~=armor or (actor.build.armor_edge_guard or 0)~=guard or speed_changed or not active then
            if exists and speed_changed then unit:add_attr('移动速度',delta-prior,'增益') end
            actor.armor_edge_speed_delta=active and (speed_changed and delta or prior) or nil
            actor.armor_edge_amount=active and armor or nil
            actor.build.armor_edge_guard=active and guard or nil
            ctx.record('ARMOR_EDGE',('player=%d active=%d armor=%g lamp_guard=%g damage_pct=%g move_pct=%g base_speed=%.4f speed_delta=%.4f before=%.4f after=%.4f')
                :format(actor.id,active and 1 or 0,armor,guard,damage_pct,move_pct,base,delta,before,exists and unit:get_attr('移动速度') or 0))
            changed=true
        end
        if changed and ctx.on_armor_edge_change then ctx.on_armor_edge_change(actor.id) end
        return armor,guard
    end
    local function sync_edge(actor,clear,tick)
        local held=actor.build.relics
        local shock_changed=actor.shock_stride and ShockStride.sync(ctx,actor,clear or finished or not (held and held.RL_010)
            or ctx.round_ended and ctx.round_ended(),api.alive(actor))
        local changed=((held and held.RL_003) or actor.build.risk_stride_move_pct or actor.risk_stride_bonus)
            and sync_risk_stride(actor,clear)
        local armor,guard=sync_armor(actor,clear,tick)
        if (changed or shock_changed) and ctx.refresh_duo_speed then ctx.refresh_duo_speed(actor) end
        return armor,guard
    end
    function api.refresh_armor_edge(actor)
        if not actor or actor.team~='hero' then return 0,0 end
        return sync_edge(actor,false)
    end
    -- Re-read the native value after a health write, including its rounding.
    -- Refresh the matching damage and speed modifiers before the next action.
    function api.health_changed(actor)
        local held=actor.build and actor.build.relics
        if held and (held.RL_023 or held.RL_003) then sync_edge(actor,false) end
    end
    local edge_step_tick
    local function sync_hero_armor(tick)
        for _,actor in ipairs(heroes) do sync_edge(actor,false,tick) end
    end
    function api.refresh_armor_edges()
        edge_step_tick=ctx.tick()
        sync_hero_armor(not paused and edge_step_tick or nil)
    end
    local function died(actor, damage_message_id)
        if not registered(actor) or actor.death_recorded then return end
        actor.locked, actor.death_recorded, actor.deaths = true, true, actor.deaths+1
        actor.death_message_id=('death.%s.%d.l%d'):format(actor.team,actor.id,actor.life)
        actions.died(actor)
        if actor.team=='hero' then
            sync_hero_armor()
            actor.regen_ticks=0
            cancel_bursts(actor,'source_dead')
        end
        if actor.team=='objective' then
            if ctx.on_objective_death then ctx.on_objective_death(actor) end
            return
        end
        if actor.team == 'enemy' then
            actor.death_tick=ctx.tick()
            if api.beam then api.beam.remove(actor,'target_dead') end
            actor.retire_at = ctx.tick()+20
            api.elements.remove_target(actor,'target_dead')
        end
        ctx.record('UNIT_DIED', ('key=%s kind=%s source=%d target=%d team=%s deaths=%d hits=%d life=%d')
            :format(actor.last_key or 'native', actor.last_kind or 'native', actor.last_source or 0,
                actor.id, actor.team, actor.deaths, actor.hits, actor.life)
            ..Trace.fields(ctx,actor.death_message_id,damage_message_id))
        if actor==boss_actor then
            if ctx.boss_died then ctx.boss_died(actor) end
        elseif actor.team=='enemy' and ctx.on_enemy_death then
            local x,y=actor.death_x,actor.death_y
            if not x and actor.unit:is_exist() then x,y=position(actor) end
            if x then ctx.on_enemy_death(actor,x,y,actor.death_message_id) end
        elseif actor.team=='hero' and ctx.on_hero_death then
            ctx.on_hero_death(actor)
        end
    end
    local function register(unit, team, id, hp, kind, player)
        local actor = {unit=unit, team=team, id=id, round=ctx.round(), kind=kind, player=player,
            locked=false, hits=0, deaths=0, life=1, issued_melee=0, applied_melee=0, issued_ranged=0, extra_hits={}}
        actors[id] = actor
        -- All encounter XP comes from collected shards. The native enemy template
        -- otherwise also awards personal XP and the hero gains hidden HP per level.
        if ctx.expedition and team~='hero' then unit:set_reward_exp(0) end
        unit:set_attr('最大生命', hp)
        unit:set_attr('生命恢复', 0)
        unit:set_attr('百分比生命恢复', 0)
        unit:set_hp(hp)
        actor.listener = unit:event('单位-死亡', function(_,data)
            -- Lethal scripted damage reports the actual HP change before publishing the death.
            if actor.applying or actor.death_recorded or not registered(actor) then return end
            -- A delayed native notice can arrive after this hero's completed revive.
            if actor.life>1 and unit:is_exist() and unit:is_alive() and unit:get_hp()>0 then return end
            if actor.team=='enemy' and data and data.source_unit then
                for _,h in ipairs(heroes) do
                    if h.unit==data.source_unit then actor.last_source=h.id; break end
                end
            end
            died(actor)
        end)
        actions.register(actor)
        return actor
    end
    local function on_revive(actor)
        if not registered(actor) or not actor.death_recorded then return end
        if actor.departed or (ctx.round_ended and ctx.round_ended()) then
            actor.unit:stop()
            for _,flag in ipairs({'无法控制','禁止移动','无法被选中','隐藏'}) do actor.unit:add_state(flag) end
            ctx.record('HERO_REVIVE_IGNORED',('player=%d life=%d reason=%s')
                :format(actor.id,actor.life,actor.departed and 'left' or 'round_ended'))
            return
        end
        actor.locked, actor.death_recorded, actor.ghost = false, false, false
        actor.last_key, actor.last_kind, actor.last_source = nil, nil, nil
        actor.death_message_id=nil
        actor.life=actor.life+1
        actions.revive(actor)
        sync_hero_armor()
        if ctx.on_hero_revive then ctx.on_hero_revive(actor) end
        ctx.record('HERO_REVIVED', ('player=%d life=%d departed=%d'):format(actor.id,actor.life,actor.departed and 1 or 0))
    end
    function api.revive(actor, point)
        if not registered(actor) or actor.team ~= 'hero' or not actor.death_recorded
            or actor.departed or not actor.player:is_alive() or not actor.unit:is_exist()
            or (ctx.round_ended and ctx.round_ended()) then return false end
        actor.unit:reborn(point)
        if not actor.unit:is_alive() then return false end
        -- Complete within this battle tick even if the native event is dispatched later.
        on_revive(actor)
        return api.alive(actor)
    end
    function api.register_hero(slot)
        assert(math.type(slot.id)=='integer' and slot.id>=1 and slot.id<=4 and not actors[slot.id], 'invalid or occupied hero seat')
        local actor = register(slot.unit, 'hero', slot.id, 100, slot.role_id or 'CH_001', slot.player)
        actor.role_id=slot.role_id or 'CH_001'
        actor.build, actor.cast_credit, actor.area_credit = Build.new(nil,ctx.expanded_spells,slot.role_id), 0, {}
        actor.departed = absent_roles[slot.id] or false
        actor.revive_listener = slot.unit:event('单位-复活',function() on_revive(actor) end)
        heroes[#heroes+1] = actor
        table.sort(heroes,function(a,b) return a.id<b.id end)
        sync_hero_armor()
        return actor
    end
    function api.select_role(id,role)
        local actor=assert(api.hero(id))
        if actor.role_id==role then
            actor.build.role_id=role
            return
        end
        actions.remove(actor)
        sync_edge(actor,true)
        if actor.build.potion_max_bonus then require('mifa_potions').clear_bonus(actor) end
        local maximum=Build.bonus(actor.build,'UG_001')
        if maximum>0 then actor.unit:add_attr('最大生命',-maximum,'增益') end
        if actor.card_speed_bonus then actor.unit:add_attr('移动速度',-actor.card_speed_bonus,'增益') end
        actor.regen,actor.regen_ticks,actor.card_speed_bonus=nil,nil,nil
        actor.kind,actor.role_id=role,role
        actor.build=Build.new(actor.build.permanent_rank,ctx.expanded_spells,role)
        actor.cast_credit,actor.area_credit=0,{}
        if ctx.present_role then ctx.present_role(actor.unit,role,id) end
        actions.register(actor)
    end
    function api.register_enemy(unit, kind, hp)
        local actor = register(unit, 'enemy', next_enemy, hp or 30, kind or 'EN_001')
        next_enemy = next_enemy + 1
        guests[#guests+1] = actor
        return actor
    end
    function api.register_boss(unit,hp,kind)
        assert(not boss_actor,'boss already registered')
        boss_actor=api.register_enemy(unit,kind or 'BS_001',hp)
        boss_actor.is_boss=true
        return boss_actor
    end
    function api.register_objective(unit, kind, hp)
        local actor=register(unit,'objective',next_enemy,hp,kind)
        next_enemy=next_enemy+1
        objectives[#objectives+1]=actor
        return actor
    end
    function api.hero(id)
        local actor = actors[id]
        return actor and actor.team == 'hero' and actor or nil
    end
    function api.spell_stats(actor,spell)
        if not registered(actor) or actor.team~='hero' then return nil end
        local companion=nearby_armor(actor)
        local backwater=backwater_armor(actor) or 0
        local edge=armor_edge_active(actor) and current_armor(actor,companion,nil,nil,backwater) or 0
        return Build.stats(actor.build,spell or actor.build.starter_spell,edge,companion,backwater)
    end
    function api.element_snapshot(source,stats)
        local elements={table.unpack(stats.elements or {})}
        local p=source.unit:get_point()
        local facing=p:get_point_offset_vector(source.unit:get_facing(),100)
        return {spell=stats.spell_id,spell_level=stats.spell_level,source_id=source.id,armor_edge_armor=stats.armor_edge_armor,
            instance=('r%d.p%d.%s'):format(source.round,source.id,stats.spell_id),
            elements=elements,element1=elements[1],element2=elements[2],recipe=stats.reaction,reaction=stats.reaction,
            element_damage_bonus_pct=stats.element_damage_bonus_pct or 0,
            facing_dx=facing:get_x()-p:get_x(),facing_dy=facing:get_y()-p:get_y()}
    end
    function api.preview_upgrade(actor,option,tier,reward_level)
        if not registered(actor) or actor.team~='hero' then return nil end
        return Build.preview(actor.build,option,tier,reward_level)
    end
    function api.apply_upgrade(actor,option,tier,reward_level)
        if not registered(actor) or actor.team~='hero' or actor.departed or not actor.player:is_alive() then return false end
        local ok,change=Build.apply(actor.build,option,tier,reward_level)
        if not ok then return false end
        local unit=actor.unit
        if option=='UG_001' then
            local gain=change.after-change.before
            local hp,maximum=unit:get_hp(),unit:get_attr('最大生命')+gain
            local living=api.alive(actor)
            unit:add_attr('最大生命',gain,'增益')
            if living then unit:set_hp(math.min(maximum,hp+gain)) end
            api.health_changed(actor)
        elseif option=='UG_002' then
            actor.regen=Build.bonus(actor.build,option)
            actor.regen_ticks=actor.regen_ticks or 0
        elseif option=='UG_005' then
            local extra=unit:get_attr('移动速度','基础')*change.delta/100
            actor.card_speed_bonus=(actor.card_speed_bonus or 0)+extra
            unit:add_attr('移动速度',extra,'增益')
        end
        if option=='UG_003' or option=='UG_005' or option=='AU_044' then sync_edge(actor,false) end
        return true,change
    end
    function api.set_ghost(actor, value)
        if not registered(actor) or actor.team~='hero' or type(value)~='boolean' then return false end
        if not value and actor.ghost_unit then return false end
        actor.ghost=value
        sync_hero_armor()
        if value then cancel_bursts(actor,'source_dead') end
        ctx.record('HERO_GHOST',('player=%d active=%d'):format(actor.id,value and 1 or 0))
        return true
    end
    function api.leave_seat(id, reason)
        if not id or id<1 or id>4 then return false end
        if reason=='native_leave' or reason=='native_disconnect' then absent_roles[id]=true end
        local actor=api.hero(id)
        if not actor or actor.departed then return false end
        actor.departed=true
        sync_hero_armor()
        cancel_bursts(actor,'left')
        if actor.unit:is_exist() and actor.unit:is_alive() then actor.unit:stop() end
        ctx.record('HERO_LEFT',('player=%d reason=%s'):format(id,reason or 'left'))
        if ctx.on_hero_left then ctx.on_hero_left(actor.id) end
        return true
    end
    function api.has_left(id) return absent_roles[id]==true end
    y3.game:event('玩家-离开游戏',function(_,data) api.leave_seat(data.player:get_id(),'native_leave') end)
    y3.game:event('玩家-掉线',function(_,data) api.leave_seat(data.player:get_id(),'native_disconnect') end)
    local function live_list(list)
        local live = {}
        for _, actor in ipairs(list) do
            if api.alive(actor) then live[#live+1] = actor end
        end
        return live
    end
    function api.heroes()
        local available={}
        for _,actor in ipairs(heroes) do
            if api.targetable(actor) then available[#available+1]=actor end
        end
        return available
    end
    function api.enemies() return live_list(guests) end
    function api.spell_targets()
        local result={}
        for _,group in ipairs({heroes,guests,objectives}) do
            if group~=heroes or friendly_fire then
                for _,actor in ipairs(group) do
                    if api.targetable(actor) then result[#result+1]=actor end
                end
            end
        end
        table.sort(result,function(a,b) return a.id<b.id end)
        return result
    end
    function api.nearest(from, candidates, range, best)
        if not api.alive(from) then return nil end
        local x, y = position(from)
        local distance2 = (range or math.huge)^2
        if best then
            local bx,by=position(best)
            distance2=(bx-x)^2+(by-y)^2
        end
        for _, candidate in ipairs(candidates) do
            if api.targetable(candidate) and candidate.team ~= from.team then
                local tx, ty = position(candidate)
                local d2 = (tx-x)^2 + (ty-y)^2
                if d2 < distance2 or (d2 == distance2 and (not best or candidate.id < best.id)) then
                    best, distance2 = candidate, d2
                end
            end
        end
        return best
    end
    local function melee_blocked(x, y, tx, ty)
        local dx, dy = tx-x, ty-y
        local length2 = dx*dx + dy*dy
        for _, rock in ipairs(ctx.layout.obstacles) do
            local f = length2 == 0 and 0 or math.max(0, math.min(1, ((rock.x-x)*dx+(rock.y-y)*dy)/length2))
            if (rock.x-x-f*dx)^2 + (rock.y-y-f*dy)^2 <= rock.radius^2 then return true end
        end
        return false
    end
    local function heal_critical_hit(source,target,key,loss)
        local held=source.build.relics
        if not (held and held.RL_024) or loss<=0 or finished or paused or not api.alive(source)
            or (ctx.round_ended and ctx.round_ended()) then return end
        local unit=source.unit
        local before,maximum=unit:get_hp(),unit:get_attr('最大生命')
        if before<=0 or maximum<=0 then return end
        local rate=Relics.cards.RL_024.crit_damage_to_heal_pct
        local base=loss*rate/100
        local requested=Relics.heal_amount(source,base)
        local after=before
        if before<maximum then
            unit:set_hp(math.min(maximum,before+requested))
            after=unit:get_hp()
            if after>before then api.health_changed(source) end
        end
        ctx.record('RELIC_CRIT_HEAL',('player=%d target=%d key=%s loss=%.9f rate_pct=%g before=%.9f after=%.9f max=%.9f restored=%.9f')
            :format(source.id,target.id,key,loss,rate,before,after,maximum,after-before)
            ..HealthReceipt.heal_fields(base,1+Relics.healing_bonus(source.build)/100,requested,before,after,maximum))
    end
    local function heal_dodged_hit(source,target,key,amount,armor)
        local held=target.build.relics
        if source.team~='enemy' or not (held and held.RL_009) or paused or finished
            or (ctx.round_ended and ctx.round_ended()) then return end
        local unit=target.unit
        local before,maximum=unit:get_hp(),unit:get_attr('最大生命')
        local avoided=damage_after_armor(amount,armor)
        local rate=Relics.cards.RL_009.heal_of_dodged_damage_pct
        local base=avoided*rate/100
        local requested=Relics.heal_amount(target,base)
        local after=before
        if before<maximum then
            unit:set_hp(math.min(maximum,before+requested))
            after=unit:get_hp()
            if after>before then api.health_changed(target) end
        end
        ctx.record('RELIC_DODGE_HEAL',('player=%d source=%d key=%s raw=%.9f armor=%g avoided=%.9f rate_pct=%g before=%.9f after=%.9f max=%.9f restored=%.9f')
            :format(target.id,source.id,key,amount,armor,avoided,rate,before,after,maximum,after-before)
            ..HealthReceipt.heal_fields(base,1+Relics.healing_bonus(target.build)/100,requested,before,after,maximum))
    end
    -- Both neutral hazards and attacks must account for a native death inside either HP write.
    local function write_health(target,after,killer)
        target.applying=true
        if after==0 then target.locked=true;target.unit:kill_by(killer) else target.unit:set_hp(after) end
        local exists=target.unit:is_exist()
        local actual=exists and target.unit:get_hp() or 0
        target.applying=false
        local lethal=not exists or actual<=0 or not target.unit:is_alive()
        target.locked=lethal
        return actual,lethal
    end
    local function apply(key, kind, source, target, amount, radius, shot, status)
        local function reject(reason,detail)
            ctx.record('HIT_REJECTED', ('key=%s kind=%s source=%d target=%d reason=%s'):format(
                tostring(key), tostring(kind), source and source.id or 0, target and target.id or 0, reason)..(detail or ''))
            return false, reason
        end
        if type(key) ~= 'string' or key == '' or not key:match('^[%w_.:-]+$') then return reject('invalid_key') end
        local ranged = kind=='ranged' and source and ranged_tickets[key]==source
        if source and source==boss_actor and kind=='ranged' and
            (finished or paused or not ranged or not api.alive(source)) then return reject('closed_boss_projectile') end
        if not registered(target) or (not ranged and not status and not registered(source)) then return reject('stale_actor') end
        if kind=='status' or key:match('^r%d+%.e%d+%.p%d+$') then
            if not status or kind~='status' or finished or paused or source.team~='hero' or target.team~='enemy'
                or status.round~=ctx.round() or not api.elements.authorizes(status,target,amount,key) then return reject('closed_status') end
            if status.last_applied_key==key then return reject('duplicate') end
        end
        -- Projectiles own their one-shot receipt. Finalized cast IDs cannot be reopened via resolve().
        local spell_round, spell_no = key:match('^r(%d+)%.s(%d+)$')
        local melee_round, melee_owner, melee_no = key:match('^r(%d+)%.m(%d+)%.(%d+)$')
        local enemy = source.team == 'enemy' and source or target
        if spell_round then
            if tonumber(spell_round) ~= ctx.round() then return reject('stale_round') end
            if not shot then return reject(tonumber(spell_no) <= next_cast and 'duplicate' or 'unknown_cast') end
            if shot.resolved or shot.key ~= key then return reject('duplicate') end
        elseif key:match('^r%d+%.s%d+%.t%d+$') then
            if not shot or not shot.pierced or shot.key..'.t'..target.id~=key
                or shot.hit_actor~=target then return reject('closed_projectile') end
            if shot.pierced[target.id] then return reject('duplicate') end
        elseif melee_round then
            if tonumber(melee_round) ~= ctx.round() or tonumber(melee_owner) ~= source.id then return reject('stale_actor') end
            melee_no = tonumber(melee_no)
            if kind ~= 'melee' or melee_no > source.issued_melee then return reject('unknown_attack') end
            if melee_no <= source.applied_melee then return reject('duplicate') end
        elseif key:match('^r%d+%.f%d+%.t%d+$') or key:match('^r%d+%.rb%d+%.l%d+%.t%d+$')
            or key:match('^r%d+%.pet%d+%.a%d+%.t%d+$') or key:match('^r%d+%.hx%d+%.n%d+%.t%d+$')
            or key:match('^r%d+%.ph%d+%.b%d+%.t%d+$') or key:match('^r%d+%.road%d+%.a%d+%.t%d+$')
            or key:match('^r%d+%.sc%d+%.p%d+%.t%d+$') or key:match('^r%d+%.slam%d+%.t%d+$')
            or key:match('^r%d+%.barrage%d+%.r%d+%.t%d+$') or key:match('^r%d+%.sy%d+%.a%d+%.t%d+$')
            or key:match('^r%d+%.sw%d+%.t%d+$') or key:match('^r%d+%.vine%d+%.a%d+%.t%d+$')
            or key:match('^r%d+%.die%d+%.t%d+$') or key:match('^r%d+%.tr%d+%.q%d+%.t%d+$')
            or key:match('^r%d+%.buzz%d+%.t%d+$') then
            if kind~='spell' or not shot or not shot.instance or shot.instance.ended
                or shot.instance.source~=source or shot.hit_actor~=target or shot.key~=key or shot.resolved then
                return reject('closed_field_spell')
            end
        elseif key:match('^r%d+%.w%d+%.t%d+$') then
            if not shot or not shot.wing or shot.wing.ended or shot.wing.source~=source or shot.wing.target~=target
                or shot.key~=key or shot.hit_actor~=target or shot.resolved then return reject('closed_wings') end
        elseif key:match('^r%d+%.o%d+%.l%d+%.t%d+$') then
            if not shot or not shot.orbit or not api.orbit or api.orbit.current(source)~=shot.orbit
                or shot.key~=key or shot.hit_actor~=target or shot.resolved then return reject('closed_orbit') end
        elseif key:match('^r%d+%.b%d+%.p%d+%.a%.t%d+$') then
            if not shot or not shot.beam or not shot.aura or shot.aura~=shot.beam.aura
                or api.beam.current(source,shot.beam.slot)~=shot.beam or shot.aura.ended
                or shot.key~=key or shot.hit_actor~=target or shot.resolved then return reject('closed_aura') end
        elseif key:match('^r%d+%.b%d+%.p%d+$') then
            if not shot or not shot.beam or not api.beam or api.beam.current(source,shot.beam.slot)~=shot.beam or shot.key~=key
                or shot.hit_actor~=target or shot.resolved then return reject('closed_beam') end
        elseif key:match('^r%d+%.a%d+%.p%d+%.t%d+$') then
            if not shot or not shot.area or shot.key~=key then return reject('closed_area') end
        elseif kind=='ranged' or key:match('^r%d+%.v%d+%.%d+$') then
            if not ranged then return reject('closed_projectile') end
        elseif not status and enemy.extra_hits[key] then return reject('duplicate') end
        if not api.alive(target) then return reject('target_dead') end
        if kind ~= 'melee' and kind ~= 'spell' and kind ~= 'ranged' and kind~='status' then return reject('invalid_kind') end
        local friendly = friendly_fire and kind == 'spell' and shot and shot.hit_actor == target and source ~= target
            and source.team == 'hero' and target.team == 'hero'
        local objective = target.team=='objective' and kind=='spell' and shot and shot.hit_actor==target
        if (kind == 'melee' or kind=='ranged') and (source.team ~= 'enemy' or target.team ~= 'hero')
            or kind == 'spell' and (source.team ~= 'hero' or target.team ~= 'enemy' and not objective and not friendly) then
            return reject('faction')
        end
        if not shot and not ranged and not status and not api.alive(source) then return reject('source_dead') end
        if type(amount) ~= 'number' or amount ~= amount or amount <= 0 or amount == math.huge then return reject('invalid_damage') end
        local tx, ty = position(target)
        if kind == 'melee' then
            if type(radius) ~= 'number' or radius <= 0 or radius ~= radius or radius == math.huge then return reject('invalid_range') end
            local x, y = position(source)
            if (tx-x)^2+(ty-y)^2 > radius^2 then return reject('range') end
            if melee_blocked(x,y,tx,ty) then return reject('blocked') end
        end
        if status then status.last_applied_key=key
        elseif shot and shot.pierced then shot.pierced[target.id]=true
        elseif shot then shot.resolved = true
        elseif ranged then ranged_tickets[key] = nil
        elseif melee_no then source.applied_melee = melee_no
        else enemy.extra_hits[key] = true end
        -- A valid contact blocked by immunity is final even if its key arrives after the shield expires.
        -- Swept projectiles still use targetable() before creating a contact.
        if target.unit:has_state('无敌') then
            local hp=target.unit:get_hp()
            return reject('invulnerable',(' raw=%.9f invulnerable=1 hp_before=%.9f hp_after=%.9f hp_loss=0'):format(amount,hp,hp))
        end
        -- Roll only validated contacts on the synchronized battle thread. A dodge
        -- consumes the attack and its cooldown without firing any damage/element effects.
        local dodge_roll,crit_roll,critical
        local armor,guard,companion,backwater=0,0,0,0
        if target.team=='hero' then
            armor,guard,companion,backwater=current_armor(target,nil,tx,ty)
            local chance=Build.effective_bonus(target.build,'UG_004')
            if chance>0 then
                dodge_roll=GameAPI.get_random_int(1,100)
                if dodge_roll<=chance then
                    local hp=target.unit:get_hp()
                    ctx.record('HIT_DODGED',('key=%s kind=%s source=%d target=%d roll=%d chance=%g raw=%.9f armor=%g invulnerable=0 hp_before=%.9f hp_after=%.9f hp_loss=0')
                        :format(key,kind,source.id,target.id,dodge_roll,chance,amount,armor,hp,hp))
                    heal_dodged_hit(source,target,key,amount,armor)
                    return true,'dodged'
                end
            end
        end
        local source_moving=api.alive(source) and source.unit:is_moving()
        if shot and shot.orbit and not source_moving then amount=shot.orbit.stationary_damage end
        local edge=shot and shot.snapshot and shot.snapshot.armor_edge_armor or 0
        if not shot and kind=='spell' and armor_edge_active(source) then
            edge=current_armor(source)
            local damage_pct=Build.armor_edge_rates(edge)
            amount=amount*(1+damage_pct/100)
        end
        local direct_damage=amount
        if kind=='spell' and source.team=='hero' then
            -- Crit chance and multiplier are read at contact. Burn inherits the
            -- triggering hit's damage snapshot and does not roll a second crit.
            local chance=Build.bonus(source.build,'UG_009')
            if chance>0 then
                crit_roll=GameAPI.get_random_int(1,100)
                critical=crit_roll<=chance
                if critical then direct_damage=amount*(BASE_CRIT_PERCENT+Build.effective_bonus(source.build,'UG_010'))/100 end
            end
        end
        target.hits = target.hits + 1
        local before = target.unit:get_hp()
        local after_armor=damage_after_armor(direct_damage,armor)
        local damage=after_armor
        if friendly then damage=damage*SPELL.friendly_percent/100 end
        local after = math.max(0, before-damage)
        local cast = shot and shot.id or 0
        -- Unstructured resolve() keys are consumed per enemy. Engine-issued attack keys are match-wide.
        local receipt_key=key
        if not shot and not ranged and not status and not melee_no then
            receipt_key=('actor%d.l%d.%s'):format(enemy.id,enemy.life,key)
        end
        local hit_message_id,damage_message_id='hit.'..receipt_key,'damage.'..receipt_key
        local contact = ('key=%s kind=%s source=%d target=%d cast=%d source_life=%d target_life=%d')
            :format(key,kind,source.id,target.id,cast,shot and shot.source_life or source.life,target.life)
        contact=contact..(' raw=%.9f armor=%g'):format(amount,armor)
        if dodge_roll or crit_roll or armor>0 then
            contact=contact..(' dodge_roll=%d crit_roll=%d critical=%d')
                :format(dodge_roll or 0,crit_roll or 0,critical and 1 or 0)
        end
        if guard>0 then contact=contact..(' lamp_guard=%g'):format(guard) end
        if companion>0 then contact=contact..(' companion_armor=%g'):format(companion) end
        if backwater>0 then contact=contact..(' backwater_armor=%d'):format(backwater) end
        if edge>0 then contact=contact..(' armor_edge=%g'):format(edge) end
        if shot then
            contact = contact .. (' aim=%d relation=%s spell=%s'):format(shot.aim,shot.relation,shot.spell)
            if shot.snapshot and shot.snapshot.instance then contact=contact..' instance='..shot.snapshot.instance end
            if shot.orbit then contact=contact..(' lap=%d age=%d'):format(shot.orbit.lap,shot.orbit.age) end
            if shot.wing then contact=contact..(' visit=%d age=%d'):format(shot.wing.hits,shot.wing.age) end
            if shot.instance then
                contact=contact..(' age=%d'):format(shot.instance.age)
                if shot.instance.leg then contact=contact..(' leg=%d'):format(shot.instance.leg) end
            end
            if shot.aura then contact=contact..(' tag=AU_062 slot=%d center=%d'):format(shot.beam.slot,shot.beam.target.id) end
        elseif status then
            contact=contact..(' spell=%s instance=%s status=%d pulse=%d'):format(status.spell,status.instance,status.id,status.pulse)
        end
        ctx.record('HIT_RESOLVED', ('%s x=%.2f y=%.2f moving=%d target_moving=%d source_alive=%d'):format(
            contact, tx, ty, source_moving and 1 or 0, target.unit:is_moving() and 1 or 0, api.alive(source) and 1 or 0)
            ..Trace.fields(ctx,hit_message_id,shot and shot.cast_message_id))
        -- Y3 can round a small positive remainder to zero inside set_hp and
        -- dispatch death immediately. Both native writes belong to this hit.
        local killer=after==0 and (not ctx.enemy_lifetimes or registered(source)) and source.unit:is_exist() and source.unit or nil
        local actual,lethal=write_health(target,after,killer)
        if lethal then
            target.last_key, target.last_source, target.last_kind = key, source.id, kind
            if target.team=='enemy' then target.death_x,target.death_y=tx,ty end
        end
        ctx.record('DAMAGE_APPLIED', ('%s before=%.2f after=%.2f actual=%.2f amount=%.2f hits=%d')
            :format(contact, before, after, actual, before-actual, target.hits)
            ..(' direct=%.9f after_armor=%.9f friendly_multiplier=%g invulnerable=0 hp_before=%.9f hp_after=%.9f hp_loss=%.9f overkill=%.9f')
                :format(direct_damage,after_armor,friendly and SPELL.friendly_percent/100 or 1,before,actual,before-actual,math.max(0,damage-before))
            ..Trace.fields(ctx,damage_message_id,hit_message_id))
        if critical and target.team=='enemy' then heal_critical_hit(source,target,key,before-actual) end
        if target.team=='hero' and not lethal then
            local held=target.build.relics
            if source.team=='enemy' and actual<before and held and held.RL_010 and not finished and not paused
                and not (ctx.round_ended and ctx.round_ended()) and ShockStride.trigger(ctx,target,key) then
                sync_edge(target,false)
            else
                api.health_changed(target)
            end
        end
        if ctx.feedback and kind~='status' and actual<before then
            ctx.feedback.cue('hit',ctx.point(tx,ty),source.id,key)
            if target.team=='hero' then
                y3.player.with_local(function(viewer)
                    if viewer:get_id()==target.id then ctx.feedback.cue('hurt',nil,target.id,key) end
                end)
            end
        end
        if lethal then
            died(target,damage_message_id)
        else
            if target==boss_actor and ctx.boss_hp_changed then ctx.boss_hp_changed(target,actual,key) end
            if shot and shot.snapshot and shot.snapshot.element1 and target.team=='enemy' then
                local dx,dy=shot.dx,shot.dy
                if dx==0 and dy==0 then dx,dy=shot.snapshot.facing_dx,shot.snapshot.facing_dy end
                api.elements.direct(source,target,shot.snapshot,direct_damage,dx,dy,key)
            end
        end
        if friendly then
            local loss = before-actual
            ctx.record('FRIENDLY_FIRE', ('%s base=%.3f ratio=%.2f amount=%.3f procs=0')
                :format(contact,amount,SPELL.friendly_percent/100,loss))
            show_friendly_hit(source,target,loss)
            if ctx.on_friendly_fire then ctx.on_friendly_fire(source,target,loss,shot) end
        end
        return true, 'applied'
    end
    function api.resolve(key, kind, source, target, amount, radius)
        return apply(key, kind, source, target, amount, radius)
    end
    function api.spring_hit(zone,pulse,target)
        if finished or paused or (ctx.round_ended and ctx.round_ended()) or not ctx.frost_spring_open
            or not ctx.frost_spring_open(zone,pulse) or not api.targetable(target)
            or (target.team~='enemy' and target.team~='hero') or target.is_boss or target.kind:match('^BS_%d+$') then
            return false
        end
        local x,y=position(target)
        if (x-zone.x)^2+(y-zone.y)^2>zone.radius^2 then return false end
        local seen=target.spring_pulses or {}
        if (seen[zone.id] or 0)>=pulse then return false end
        target.spring_pulses=seen;seen[zone.id]=pulse
        local key=('r%d.%s.p%d.t%d.l%d'):format(ctx.round(),zone.id,pulse,target.id,target.life)
        local hp,max_hp=target.unit:get_hp(),target.unit:get_attr('最大生命')
        local amount=max_hp*require('mifa_frost_field').rules.spring_damage_pct/100
        local msg=('key=%s kind=spring source=0 target=%d target_life=%d'):format(key,target.id,target.life)
        local hit,damage='hit.'..key,'damage.'..key
        target.hits=target.hits+1
        ctx.record('HIT_RESOLVED',msg..Trace.fields(ctx,hit))
        local actual,lethal=write_health(target,math.max(0,hp-amount),nil)
        ctx.record('DAMAGE_APPLIED',msg..(' before=%.2f after=%.2f actual=%.2f amount=%.2f hits=%d')
            :format(hp,math.max(0,hp-amount),actual,hp-actual,target.hits)..Trace.fields(ctx,damage,hit))
        if lethal then
            target.last_source,target.last_kind,target.last_key=0,'spring',key
            if target.team=='enemy' then target.death_x,target.death_y=x,y end
            died(target,damage)
        elseif target.team=='hero' then api.health_changed(target) end
        return true,hp,actual,max_hp
    end
    function api.status_hit(status,target,amount,key)
        if type(status)~='table' or not status.source then return false,'closed_status' end
        return apply(key,'status',status.source,target,amount,nil,nil,status)
    end
    function api.area_hit(zone,pulse,target,damage)
        if finished or paused or not zone or zone.ended or zone.round~=ctx.round() or not registered(zone.source)
            or zone.source.team~='hero' or zone.source.departed or not zone.source.player:is_alive()
            or zone.source==target or not api.targetable(target) or (not friendly_fire and target.team=='hero')
            or math.type(pulse)~='integer'
            or pulse<1 or zone.pulse~=pulse or damage~=zone.damage or type(damage)~='number' or damage<=0
            or (zone.spell~='SP_005' and zone.spell~='SP_007' and zone.spell~='SP_013' and zone.spell~='SP_018') then return false,'ineligible' end
        if (zone.spell=='SP_005' or zone.spell=='SP_018') and (not zone.firing or zone.interrupted or not api.alive(zone.source)
            or ctx.round_ended and ctx.round_ended()) then return false,'closed_area' end
        local active=false
        for _,live in ipairs(api.area.instances()) do if live==zone then active=true;break end end
        if not active then return false,'closed_area' end
        local x,y=position(target)
        if (x-zone.x)^2+(y-zone.y)^2>zone.radius^2 then return false,'range' end
        zone.hit_pulses=zone.hit_pulses or {}
        if (zone.hit_pulses[target.id] or 0)>=pulse then return false,'duplicate' end
        if not zone.firing then return false,'closed_area' end
        zone.hit_pulses[target.id]=pulse
        local key=('r%d.a%d.p%d.t%d'):format(zone.round,zone.id,pulse,target.id)
        local relation=target.team=='hero' and 'ally' or target.team
        local contact={key=key,id=zone.id,aim=target.id,spell=zone.spell,area=true,hit_actor=target,relation=relation,
            source=zone.source,target=target,can_proc=false,snapshot=zone.snapshot,dx=x-zone.x,dy=y-zone.y}
        return apply(key,'spell',zone.source,target,damage,nil,contact)
    end
    function api.open_ranged(source,key)
        if not api.alive(source) or type(key)~='string' or
            (source~=boss_actor and not Spitter.styles[source.kind]) or source==boss_actor and (paused or finished) then return false end
        local round,id,seq=key:match('^r(%d+)%.v(%d+)%.(%d+)$')
        seq=tonumber(seq)
        if tonumber(round)~=ctx.round() or tonumber(id)~=source.id or not seq or seq<=source.issued_ranged then return false end
        source.issued_ranged=seq
        ranged_tickets[key]=source
        return true
    end
    function api.close_ranged(source,key)
        if ranged_tickets[key]~=source or not source then return false end
        ranged_tickets[key]=nil
        return true
    end
    function api.ranged(source,target,amount,key)
        return apply(key,'ranged',source,target,amount)
    end
    function api.melee(source, target, amount, radius, key)
        if not key then
            if not registered(source) then return false, 'stale_actor' end
            source.issued_melee = source.issued_melee + 1
            key = ('r%d.m%d.%d'):format(ctx.round(), source.id, source.issued_melee)
        end
        local ok, reason = apply(key, 'melee', source, target, amount, radius)
        return ok, reason, key
    end
    local function ranked_targets(x,y,range,hunt,exclude,enemies_only,visited)
        local options={}
        for group_index=1,(enemies_only and 1 or 2) do
            local group=group_index==1 and guests or objectives
            for _,a in ipairs(group) do
                if a~=exclude and not (visited and visited[a.id]) and api.targetable(a) then
                    local tx,ty=position(a)
                    local d2=(tx-x)^2+(ty-y)^2
                    if d2<=range^2 then options[#options+1]={actor=a,d2=d2,hp=a.unit:get_hp()} end
                end
            end
        end
        table.sort(options,function(a,b)
            if hunt then
                if a.hp~=b.hp then return a.hp>b.hp end
            elseif a.d2~=b.d2 then return a.d2<b.d2 end
            return a.actor.id<b.actor.id
        end)
        return options
    end
    function api.ranked_spell_enemies(source,range,hunt)
        if not api.alive(source) then return {} end
        local x,y=position(source)
        return ranked_targets(x,y,range,hunt,nil,true)
    end
    api.ranked_beam_enemies=api.ranked_spell_enemies
    function api.highest_hp_enemy(source,range)
        local first=api.ranked_beam_enemies(source,range,true)[1]
        if first then return first.actor,first.hp end
    end
    local function launch(shot,tx,ty)
        local stats=shot.stats
        next_cast = next_cast + 1
        shot.id,shot.round=next_cast,ctx.round()
        shot.encounter=projectile_encounter
        shot.spell,shot.key=shot.spell or 'SP_003',('r%d.s%d'):format(shot.round,next_cast)
        shot.cast_message_id='cast.'..shot.key
        shot.source_life=shot.source_life or shot.source.life
        local prior_cast=shot.parent or (shot.spell=='SP_003' and shot.ordinal==2 and shot.burst)
        local parent_message_id=prior_cast and ('cast.r%d.s%d'):format(shot.round,prior_cast)
        shot.burst=shot.burst or next_cast
        local base_fx=shot.fx or ctx.fx
        shot.fx=ctx.element_projectile_type and ctx.element_projectile_type(shot.snapshot,base_fx) or base_fx
        shot.expires=ctx.tick()+(shot.lifetime or SPELL.lifetime)
        -- Logical expiry and release own this effect, even across a 20-second selection pause.
        local socket=shot.generation==0 and not shot.direction and actions.socket(shot.source) or nil
        shot.effect = y3.particle.create {type=shot.fx, target=socket and shot.source.unit or ctx.point(shot.x,shot.y),
            socket=socket,detach=socket~=nil,height=78,scale=shot.scale,time=-1,immediate=true,
            angle=shot.pierced and math.deg(math.atan(shot.dy,shot.dx)) or nil}
        shot.release_socket=socket
        if ctx.feedback and shot.effect then ctx.feedback.projectile(shot.effect,shot.source.id,shot.generation) end
        if shot.generation==0 and (not shot.direction or shot.direction==1) then
            actions.hero_cast(shot.source,shot.spell,shot.key,shot.fx)
            if ctx.feedback then ctx.feedback.cue('orb_cast',shot.source.unit:get_point(),shot.source.id,shot.key) end
        end
        pending[#pending+1] = shot
        ctx.record('CAST_COMMITTED', ('key=%s kind=spell source=%d target=%d cast=%d x=%.2f y=%.2f tx=%.2f ty=%.2f moving=%d expires=%d damage=%.3f radius=%.3f frequency=%.4f scale=%.5f burst=%d shot=%d shots=%d fx=%s spell=%s generation=%d parent=%d instance=%s element1=%s element2=%s recipe=%s level=%d')
            :format(shot.key,shot.source.id,shot.aim,shot.id,shot.x,shot.y,tx,ty,
                api.alive(shot.source) and shot.source.unit:is_moving() and 1 or 0,shot.expires,
                shot.damage,shot.radius,stats.frequency,shot.scale,shot.burst,shot.ordinal,stats.burst_count,tostring(shot.fx),shot.spell,shot.generation,shot.parent or 0,
                shot.snapshot.instance,shot.snapshot.element1 or 'none',shot.snapshot.element2 or 'none',shot.snapshot.recipe or 'none',shot.snapshot.spell_level)
            ..(' source_life=%d target_life=%d'):format(shot.source_life,shot.target and shot.target.life or 0)
            ..Trace.fields(ctx,shot.cast_message_id,parent_message_id))
        return shot
    end
    local function emit(source,target,ticket,spell)
        if finished or paused or (ctx.round_ended and ctx.round_ended())
            or not api.alive(source) or source.team ~= 'hero' then return nil end
        local x,y=position(source)
        local stats=ticket and ticket.stats or api.spell_stats(source,spell or 'SP_003')
        if not stats or stats.spell_level<1 then return nil end
        if not target then
            local hunt=stats.hunt_rank>0
            if hunt then
                local ranked=ranked_targets(x,y,stats.cast_range,true)
                target=ranked[1] and ranked[1].actor
            else
                target=api.nearest(source,guests,stats.cast_range)
                if #objectives>0 then target=api.nearest(source,objectives,stats.cast_range,target) end
            end
        end
        if not api.targetable(target) or (target.team ~= 'enemy' and target.team ~= 'objective') then return nil end
        local tx,ty=position(target)
        local dx,dy=tx-x,ty-y
        if dx*dx+dy*dy > stats.cast_range^2 then return nil end
        local shot={source=source,target=target,aim=target.id,x=x,y=y,stats=stats,snapshot=api.element_snapshot(source,stats),damage=stats.damage,radius=stats.radius,
            scale=stats.projectile_scale,impact_scale=stats.impact_scale,generation=0,ordinal=ticket and 2 or 1,
            burst=ticket and ticket.first}
        if spell=='SP_011' then
            if dx==0 and dy==0 then dx,dy=shot.snapshot.facing_dx,shot.snapshot.facing_dy end
            if dx==0 and dy==0 then dx=1 end
            local distance=math.sqrt(dx*dx+dy*dy)
            shot.dx,shot.dy=dx/distance,dy/distance
            shot.spell,shot.pierced,shot.contacts=spell,{},{}
            shot.remaining,shot.speed_per_tick,shot.fx=stats.cast_range,Build.missile.speed,Build.missile.fx
            shot.lifetime=math.ceil(shot.remaining/shot.speed_per_tick)+1
            source.missile_epoch=source.missile_epoch or 1
            shot.source_epoch=source.missile_epoch
            tx,ty=x+shot.dx*shot.remaining,y+shot.dy*shot.remaining
        end
        return launch(shot,tx,ty)
    end
    function api.cast(source,target)
        local shot=emit(source,target)
        if shot and shot.stats.burst_count==2 then
            local due=ctx.tick()+shot.stats.burst_gap_ticks
            bursts[#bursts+1]={source=source,life=source.life,round=shot.round,first=shot.id,due=due,stats=shot.stats}
            ctx.record('BURST_QUEUED',('source=%d burst=%d shot=2 due=%d life=%d')
                :format(source.id,shot.id,due,source.life))
        end
        return shot
    end
    function api.cast_spell(source,spell,target)
        if field_cast[spell] then return field_cast[spell].cast(source,target) end
        if spell=='SP_003' then return api.cast(source,target) end
        if spell=='SP_006' then return api.cardinal and api.cardinal.cast(source) end
        if spell=='SP_011' and ctx.expanded_spells then return emit(source,target,nil,spell) end
        if spell=='SP_001' then return api.beam and api.beam.cast(source) end
        if spell=='SP_002' then return api.orbit and api.orbit.cast(source) end
        if spell=='SP_004' then return api.wings and api.wings.cast(source) end
        if (spell~='SP_005' and spell~='SP_007' and spell~='SP_013' and spell~='SP_018') or finished or paused or not api.alive(source) or source.team~='hero'
            or (ctx.round_ended and ctx.round_ended()) or Build.spell_level(source.build,spell)==0 then return nil end
        local zone=api.area.cast(source,spell,target)
        if zone then
            actions.hero_cast(source,spell,('r%d.a%d'):format(zone.round,zone.id),ctx.fx)
            if spell=='SP_018' then api.area.fire_solar(zone) end
        end
        return zone
    end
    local function fire_due_bursts()
        -- Casts are appended in battle order. A delayed shot cannot enqueue another.
        while bursts[1] and bursts[1].due<=ctx.tick() do
            local ticket=table.remove(bursts,1)
            local source=ticket.source
            if finished or ticket.round~=ctx.round() or (ctx.round_ended and ctx.round_ended()) then
                report_cancel(ticket,'round_ended')
            elseif source.departed or not source.player:is_alive() then
                report_cancel(ticket,'left')
            elseif source.life~=ticket.life or not api.alive(source) then
                report_cancel(ticket,'source_dead')
            elseif not emit(source,nil,ticket) then
                report_cancel(ticket,'no_target')
            end
        end
    end
    local function release(shot, reason)
        if shot.effect then shot.effect:remove(); shot.effect=nil end
        if reason then
            shot.cancel_reason=reason
            local detail=('key=%s kind=spell source=%d target=%d cast=%d reason=%s')
                :format(shot.key,shot.source.id,shot.aim,shot.id,reason)
            if shot.spell=='SP_003' and (reason=='target_dead' or reason=='expired' or reason=='target_invulnerable') then
                local scale=shot.scale*(reason=='expired' and 1.5 or 2)
                local fx=y3.particle.create{type=ORB_FADE_FX,target=ctx.point(shot.x,shot.y),
                    height=78,scale=scale,time=-1,immediate=true}
                if ctx.feedback then ctx.feedback.projectile(fx,shot.source.id,shot.generation) end
                impacts[#impacts+1]={fx=fx,expires=ctx.tick()+ORB_FADE_TICKS}
                detail=detail..(' fade=%d x=%.3f y=%.3f height=78 scale=%.3f ticks=%d')
                    :format(ORB_FADE_FX,shot.x,shot.y,scale,ORB_FADE_TICKS)
            end
            ctx.record('SHOT_CANCEL',detail)
        end
    end
    local function split(shot,reason)
        if shot.spell~='SP_003' then return end
        local rank=shot.stats.ranks.AU_008 or 0
        if rank==0 or shot.generation>=Build.split.max_generation then return end
        local cfg=Build.split
        local count=cfg.count+rank-1
        local options=ranked_targets(shot.x,shot.y,cfg.range,(shot.stats.ranks.AU_009 or 0)>0,shot.hit_actor)
        local heading=math.atan(shot.dy or 0,shot.dx or 1)
        ctx.record('ORB_SPLIT',('parent=%d source=%d generation=%d count=%d reason=%s x=%.2f y=%.2f')
            :format(shot.id,shot.source.id,shot.generation,count,reason,shot.x,shot.y))
        for i=1,count do
            local target=options[i] and options[i].actor
            local tx,ty,dx,dy
            if target then
                tx,ty=position(target)
                -- Converting this vector to an angle and back can move a grazing shot off its target.
                local vx,vy=tx-shot.x,ty-shot.y
                local length=math.sqrt(vx*vx+vy*vy)
                if length>0 then dx,dy=vx/length,vy/length end
            end
            if not dx then
                local angle=heading+math.rad(cfg.fan_degrees)*((i-1)/(count-1)-.5)
                dx,dy=math.cos(angle),math.sin(angle)
                if not target then tx,ty=shot.x+cfg.range*dx,shot.y+cfg.range*dy end
            end
            launch({source=shot.source,source_life=shot.source_life,target=target,aim=target and target.id or 0,
                x=shot.x,y=shot.y,dx=dx,dy=dy,exclude=shot.hit_actor,
                generation=shot.generation+1,parent=shot.id,burst=shot.burst,ordinal=0,stats=shot.stats,snapshot=shot.snapshot,
                damage=shot.damage*cfg.damage_ratio,radius=shot.radius*cfg.size_ratio,
                scale=shot.scale*cfg.size_ratio,impact_scale=shot.impact_scale*cfg.size_ratio},tx,ty)
        end
    end
    local function contacts_in_segment(shot, ux, uy, length)
        local first, travel, hit_x, hit_y
        local function consider(actor)
            if actor==shot.source or actor==shot.exclude or shot.pierced and shot.pierced[actor.id] or not api.targetable(actor) then return end
            local x, y = position(actor)
            local entry = entry_distance(x-shot.x,y-shot.y,ux,uy,length,shot.radius)
            if entry and shot.contacts then
                shot.contacts[#shot.contacts+1]={actor=actor,travel=entry,x=x,y=y}
            elseif entry and (not first or entry < travel or entry == travel and actor.id < first.id) then
                first, travel, hit_x, hit_y = actor, entry, x, y
            end
        end
        if friendly_fire then
            for _,hero in ipairs(heroes) do consider(hero) end
        end
        for _, enemy in ipairs(guests) do consider(enemy) end
        for _, objective in ipairs(objectives) do consider(objective) end
        return first, travel, hit_x, hit_y
    end
    local function resolve_contact(shot,hit,travel,hit_x,hit_y)
        shot.hit_actor=hit
        shot.relation=hit.team=='hero' and 'ally' or hit.team
        shot.can_proc=shot.relation=='enemy'
        ctx.record('SPELL_CONTACT',('cast=%d source=%d target=%d aim=%d relation=%s radius=%.3f travel=%.3f x=%.3f y=%.3f tx=%.3f ty=%.3f')
            :format(shot.id,shot.source.id,hit.id,shot.aim,shot.relation,shot.radius,travel,shot.x,shot.y,hit_x,hit_y))
        local key=shot.pierced and shot.key..'.t'..hit.id or shot.key
        if not shot.pierced then release(shot) end
        if apply(key,'spell',shot.source,hit,shot.damage,nil,shot) then
            if shot.encounter~=projectile_encounter then return end
            local impact_type=ctx.element_impact_type and ctx.element_impact_type(shot.snapshot,ctx.fx) or ctx.fx
            local fx=y3.particle.create {type=impact_type,target=ctx.point(shot.x,shot.y),scale=shot.impact_scale,height=80,time=-1,immediate=true}
            impacts[#impacts+1]={fx=fx,expires=ctx.tick()+24}
            if shot.relation~='ally' then split(shot,'hit') end
        end
    end
    local function nearer_contact(a,b)
        if a.travel==b.travel then return a.actor.id<b.actor.id end
        return a.travel<b.travel
    end
    local function missile_cancelled(shot)
        if shot.encounter~=projectile_encounter then return projectile_close_reason end
        if shot.source_epoch~=shot.source.missile_epoch or not api.alive(shot.source) then
            return shot.source.departed and 'left' or 'source_dead'
        end
    end
    local function advance(shot)
        local homing=shot.generation==0 and not shot.direction and not shot.pierced
        if shot.pierced then
            local reason=missile_cancelled(shot)
            if reason then release(shot,reason);return end
        end
        if homing and not api.alive(shot.target) then release(shot,'target_dead'); return end
        if ctx.tick()>=shot.expires then
            release(shot,'expired')
            split(shot,'expired')
            return
        end
        local ux,uy,length,distance=shot.dx,shot.dy,shot.speed_per_tick or SPELL.speed_per_tick,math.huge
        if shot.remaining then length=math.min(length,shot.remaining) end
        if homing then
            local tx,ty=position(shot.target)
            local dx,dy=tx-shot.x,ty-shot.y
            distance=math.sqrt(dx*dx+dy*dy)
            ux,uy=0,0
            if distance>0 then ux,uy=dx/distance,dy/distance end
            shot.dx,shot.dy=ux,uy
            length=math.min(distance,SPELL.speed_per_tick)
        end
        local terrain
        if shot.pierced then
            local fraction
            fraction,terrain=first_terrain(ctx.layout,shot.x,shot.y,ux*length,uy*length,shot.radius)
            if terrain then length=length*fraction end
        end
        local hit, travel, hit_x, hit_y = contacts_in_segment(shot,ux,uy,length)
        if hit then
            shot.x, shot.y = shot.x+ux*travel, shot.y+uy*travel
            resolve_contact(shot,hit,travel,hit_x,hit_y)
            return
        end
        if shot.pierced then
            local ox,oy=shot.x,shot.y
            local contacts=shot.contacts
            if #contacts>1 then table.sort(contacts,nearer_contact) end
            for i,encounter in ipairs(contacts) do
                if (not terrain or encounter.travel<length-CONTACT_EPSILON) and api.targetable(encounter.actor) then
                    shot.x,shot.y=ox+ux*encounter.travel,oy+uy*encounter.travel
                    resolve_contact(shot,encounter.actor,encounter.travel,encounter.x,encounter.y)
                    local reason=missile_cancelled(shot)
                    if reason then release(shot,reason);return end
                end
                contacts[i]=nil
            end
            shot.x,shot.y=ox,oy
            if terrain then
                shot.x,shot.y=ox+ux*length,oy+uy*length
                release(shot,terrain);return
            end
        end
        if length == distance then release(shot,'target_invulnerable'); return end
        shot.x, shot.y = shot.x+ux*length, shot.y+uy*length
        if shot.remaining then
            shot.remaining=shot.remaining-length
            if shot.remaining<=0 then release(shot,'range'); return end
        end
        if shot.effect then
            shot.effect:set_point(ctx.point(shot.x,shot.y))
            if shot.release_socket and not shot.in_flight then shot.effect:set_height(78);shot.in_flight=true end
        end
        return true
    end
    function api.projectiles() return pending end
    local function clear_impacts(all)
        for i=#impacts,1,-1 do
            if all or ctx.tick()>=impacts[i].expires then
                impacts[i].fx:remove()
                table.remove(impacts,i)
            end
        end
    end
    local function clear_encounter(reason)
        actions.clear_flashes()
        if api.beam then api.beam.clear(reason) end
        if api.orbit then api.orbit.clear(reason) end
        if api.wings then api.wings.clear(reason) end
        for _,module in ipairs(field_modules) do module.clear(reason) end
        api.elements.clear(reason)
        api.area.clear(reason)
        if ctx.expanded_spells then
            for _,hero in ipairs(heroes) do
                hero.area_credit.SP_018,hero.area_credit.SP_005,hero.area_credit.SP_001,hero.area_credit.SP_002=nil,nil,nil,nil
                hero.area_credit.SP_004=nil
                for spell in pairs(field_cast) do hero.area_credit[spell]=nil end
            end
        end
        clear_impacts(true)
        cancel_bursts(nil,reason)
        for _,shot in ipairs(pending) do release(shot,reason) end
        pending,ranged_tickets={},{}
        for i=#guests,1,-1 do api.remove(guests[i],reason) end
        for i=#objectives,1,-1 do api.remove(objectives[i],reason) end
        if ctx.enemy_lifetimes then ctx.enemy_lifetimes.clear(reason) end
    end
    function api.begin_boss()
        local ranged=0
        for _ in pairs(ranged_tickets) do ranged=ranged+1 end
        local previous={enemies=#guests,objectives=#objectives,projectiles=#pending,areas=#api.area.instances(),
            bursts=#bursts,impacts=#impacts,ranged=ranged}
        clear_encounter('boss_entry')
        return previous
    end
    function api.finish_round()
        auto,finished=false,true
        api.refresh_armor_edges()
        clear_encounter('round_ended')
    end
    function api.set_autocast(on) auto = on == true end
    function api.step()
        if finished or paused then return end
        local round,tick=ctx.round(),ctx.tick()
        if stepped_round==round and stepped_tick==tick then return end
        stepped_round,stepped_tick=round,tick
        -- A synchronous HP/death callback can replace the field before the next controller runs.
        local encounter=projectile_encounter
        if edge_step_tick~=ctx.tick() then api.refresh_armor_edges() end
        actions.step()
        if api.orbit then api.orbit.step() end
        if encounter~=projectile_encounter then return end
        if api.wings then api.wings.step() end
        if encounter~=projectile_encounter then return end
        for _,module in ipairs(field_modules) do
            module.step()
            if encounter~=projectile_encounter then return end
        end
        if api.cardinal then api.cardinal.step() end
        clear_impacts(false)
        fire_due_bursts()
        for _,hero in ipairs(heroes) do
            if hero.regen and api.alive(hero) then
                hero.regen_ticks=hero.regen_ticks+1
                if hero.regen_ticks>=Build.hz then
                    hero.regen_ticks=0
                    local hp,maximum=hero.unit:get_hp(),hero.unit:get_attr('最大生命')
                    if hp<maximum then
                        local requested=Relics.heal_amount(hero,hero.regen)
                        hero.unit:set_hp(math.min(maximum,hp+requested))
                        api.health_changed(hero)
                        local after=hero.unit:get_hp()
                        ctx.record('HERO_REGEN',('player=%d rate=%g before=%.3f after=%.3f')
                            :format(hero.id,hero.regen,hp,after)
                            ..HealthReceipt.heal_fields(hero.regen,1+Relics.healing_bonus(hero.build)/100,requested,hp,after,maximum))
                    end
                end
            end
            local credit=hero.cast_credit+Build.rate_units(hero.build)
            local due=credit//(Build.hz*100)
            hero.cast_credit=credit%(Build.hz*100)
            if auto then for i=1,due do api.cast(hero) end end
            if api.beam then api.beam.step(hero,auto) end
            if encounter~=projectile_encounter then return end
            if auto and api.alive(hero) then
                for _,spell in ipairs(auto_spells) do
                    if Build.spell_level(hero.build,spell)>0 then
                        local balance=Build.advance_credit(hero.build,spell,hero.area_credit[spell])
                        local period=Build.cast_period
                        hero.area_credit[spell]=balance%period
                        for _=1,balance//period do
                            api.cast_spell(hero,spell)
                            if encounter~=projectile_encounter then return end
                        end
                    end
                end
            end
        end
        -- Children start moving on the next battle tick. Existing projectiles
        -- resolve first in their original cast order even when a hit splits.
        local current=pending
        pending={}
        local active = {}
        for index, shot in ipairs(current) do
            if advance(shot) then active[#active+1] = shot end
            if encounter~=projectile_encounter then
                -- Synchronous damage callbacks may close the field while these shots are outside pending.
                for _,live in ipairs(active) do release(live,projectile_close_reason) end
                for i=index+1,#current do release(current[i],projectile_close_reason) end
                -- pending already belongs to the new encounter. Its controllers start on their own tick.
                return
            end
        end
        for _,child in ipairs(pending) do active[#active+1]=child end
        pending = active
        api.area.step()
        if encounter~=projectile_encounter then return end
        api.elements.step()
        if encounter~=projectile_encounter then return end
        -- Keep one second of death animation, then release the unit, event and targeting entry.
        for i=#guests,1,-1 do
            local actor = guests[i]
            if not actor.unit:is_exist() or (actor.retire_at and ctx.tick() >= actor.retire_at) then
                api.remove(actor, 'retired')
            elseif not actor.locked and not actor.unit:is_alive() then
                died(actor)
            end
            if encounter~=projectile_encounter then return end
        end
    end
    function api.remove(actor, reason)
        if not registered(actor) then return end
        if api.beam and actor.team=='enemy' then api.beam.remove(actor,'target_removed') end
        actions.remove(actor)
        if actor==boss_actor then boss_actor=nil end
        if actor.team=='enemy' then api.elements.remove_target(actor,reason or 'removed') end
        if actor.team=='hero' then cancel_bursts(actor,reason or 'removed') end
        if actor.listener then actor.listener:remove(); actor.listener=nil end
        if actor.revive_listener then actor.revive_listener:remove(); actor.revive_listener=nil end
        actors[actor.id] = nil
        actor.locked = true
        if actor.team=='hero' then sync_hero_armor() end
        actor.extra_hits = nil
        local kept=false
        if ctx.enemy_lifetimes and actor.team=='enemy' then
            local pending_shot=false
            if Spitter.styles[actor.kind] then
                for _,owner in pairs(ranged_tickets) do if owner==actor then pending_shot=true;break end end
            end
            kept=ctx.enemy_lifetimes.retire(actor,reason,pending_shot)
        end
        if not kept and actor.unit:is_exist() then actor.unit:remove() end
        if actor.team == 'enemy' or actor.team=='objective' then
            local list=actor.team=='enemy' and guests or objectives
            for i, guest in ipairs(list) do
                if guest == actor then table.remove(list,i); break end
            end
        end
        local detail=('target=%d team=%s reason=%s'):format(actor.id,actor.team,reason or 'removed')
        if ctx.enemy_lifetimes and actor.team=='enemy' then detail=detail..(' unit=%d retained=%d'):format(actor.unit:get_id(),kept and 1 or 0) end
        ctx.record(actor.team=='objective' and 'SEAL_REMOVED' or 'ACTOR_REMOVED',detail)
    end
    function api.clear(reason)
        reason=reason or 'reset'
        if api.beam then api.beam.clear(reason) end
        if api.orbit then api.orbit.clear(reason) end
        if api.wings then api.wings.clear(reason) end
        for _,module in ipairs(field_modules) do module.clear(reason) end
        if api.cardinal then api.cardinal.reset() end
        api.elements.clear(reason)
        api.area.clear(reason)
        clear_impacts(true)
        cancel_bursts(nil,reason)
        for _, shot in ipairs(pending) do release(shot, reason) end
        -- Unsubscribe every actor before removing units. Only scripted damage publishes rewards/deaths.
        for _, hero in ipairs(heroes) do api.remove(hero,reason) end
        for i=#guests,1,-1 do api.remove(guests[i],reason) end
        for i=#objectives,1,-1 do api.remove(objectives[i],reason) end
        if ctx.enemy_lifetimes then ctx.enemy_lifetimes.clear(reason) end
        actors, guests, heroes, pending = {}, {}, {}, {}
        ranged_tickets = {}
        next_enemy, next_cast, auto, finished, paused = 10, 0, true, false, false
        edge_step_tick=nil
        stepped_round,stepped_tick=nil,nil
    end
    if ctx.expanded_spells then
        local controllers = ctx.spell_controllers or require('mifa_spell_controllers').load()
        local function can_cast(source)
            return not paused and not finished and not (ctx.round_ended and ctx.round_ended())
                and api.alive(source) and source.team=='hero'
        end
        api.cardinal=controllers.cardinal.new(ctx,api,launch,can_cast)
        local function field_hit(spell)
            return function(instance,key,target,dx,dy)
                local contact={instance=instance,key=key,id=instance.id,aim=instance.target and instance.target.id or target.id,
                    spell=spell,hit_actor=target,relation=target.team=='hero' and 'ally' or target.team,
                    source=instance.source,target=target,snapshot=instance.snapshot,dx=dx or instance.dx,dy=dy or instance.dy}
                return apply(key,'spell',instance.source,target,instance.damage,nil,contact)
            end
        end
        api.falling=controllers.falling.new(ctx,api,can_cast,field_hit('SP_008'))
        api.returnblade=controllers.returnblade.new(ctx,api,can_cast,field_hit('SP_012'),entry_distance,SPELL.speed_per_tick)
        local function nearest_enemy(x,y,range)
            local first=ranked_targets(x,y,range,false,nil,true)[1]
            return first and first.actor
        end
        api.familiar=controllers.familiar.new(ctx,api,can_cast,nearest_enemy,field_hit('SP_010'))
        api.hexbomb=controllers.hexbomb.new(ctx,api,can_cast,field_hit('SP_009'))
        api.phantom=controllers.phantom.new(ctx,api,can_cast,field_hit('SP_014'),entry_distance,SPELL.speed_per_tick)
        api.rockyroad=controllers.rockyroad.new(ctx,api,can_cast,field_hit('SP_015'))
        api.scepter=controllers.scepter.new(ctx,api,can_cast,field_hit('SP_016'))
        api.slam=controllers.slam.new(ctx,api,can_cast,field_hit('SP_017'))
        api.barrage=controllers.barrage.new(ctx,api,can_cast,field_hit('SP_019'))
        api.scythe=controllers.scythe.new(ctx,api,can_cast,field_hit('SP_020'))
        api.swipe=controllers.swipe.new(ctx,api,can_cast,field_hit('SP_021'))
        api.vine=controllers.vine.new(ctx,api,can_cast,nearest_enemy,field_hit('SP_022'))
        api.dice=controllers.dice.new(ctx,api,can_cast,field_hit('SP_023'))
        api.tremor=controllers.tremor.new(ctx,api,can_cast,field_hit('SP_024'))
        api.buzzsaw=controllers.buzzsaw.new(ctx,api,can_cast,nearest_enemy,field_hit('SP_025'),entry_distance)
        field_modules={api.falling,api.returnblade,api.familiar,api.hexbomb,api.phantom,api.rockyroad,
            api.scepter,api.slam,api.barrage,api.scythe,api.swipe,api.vine,api.dice,api.tremor,api.buzzsaw}
        field_cast={SP_008=api.falling,SP_012=api.returnblade,SP_010=api.familiar,
            SP_009=api.hexbomb,SP_014=api.phantom,SP_015=api.rockyroad,
            SP_016=api.scepter,SP_017=api.slam,SP_019=api.barrage,SP_020=api.scythe,SP_021=api.swipe,SP_022=api.vine,
            SP_023=api.dice,SP_024=api.tremor,SP_025=api.buzzsaw}
        api.wings=controllers.wings.new(ctx,api,can_cast,function(x,y,range,visited)
            local first=ranked_targets(x,y,range,false,nil,true,visited)[1]
            return first and first.actor
        end,function(wing,key,target)
            local contact={wing=wing,key=key,id=wing.id,aim=target.id,spell='SP_004',hit_actor=target,relation='enemy',
                source=wing.source,target=target,snapshot=wing.snapshot,dx=wing.dx,dy=wing.dy}
            return apply(key,'spell',wing.source,target,wing.damage,nil,contact)
        end,SPELL.speed_per_tick)
        api.orbit=controllers.orbit.new(ctx,api,can_cast,function(orbit,key,target,dx,dy)
            local relation=target.team=='hero' and 'ally' or target.team
            local contact={orbit=orbit,key=key,id=orbit.id,aim=target.id,spell='SP_002',hit_actor=target,
                source=orbit.source,target=target,relation=relation,snapshot=orbit.snapshot,dx=dx,dy=dy}
            return apply(key,'spell',orbit.source,target,orbit.damage,nil,contact)
        end)
        api.beam=controllers.beam.new(ctx,api,can_cast,function(lock,key,stats)
            local source,target=lock.source,lock.target
            local contact={beam=lock,key=key,id=lock.id,aim=target.id,spell='SP_001',hit_actor=target,
                source=source,target=target,relation='enemy',snapshot=api.element_snapshot(source,stats),
                dx=lock.tx-lock.x,dy=lock.ty-lock.y}
            return apply(key,'spell',source,target,stats.damage,nil,contact)
        end,function(lock,key,target,damage)
            -- Field hits keep the parent spell's identity but cannot reapply its elements or create a field.
            local contact={beam=lock,aura=lock.aura,key=key,id=lock.id,aim=lock.target.id,spell='SP_001',
                hit_actor=target,source=lock.source,target=target,relation='enemy'}
            return apply(key,'spell',lock.source,target,damage,nil,contact)
        end)
    end
    api.area=Area.new(ctx,api)
    api.elements=Elements.new(ctx,api)
    api.area_instances=api.area.instances
    api.area_fx_count=api.area.fx_count
    function api.set_paused(value)
        if paused==value then return end
        paused=value
        if not value then api.reanchor_still_stride() end
        actions.pause(value)
        if api.beam then api.beam.pause(value) end
        if api.orbit then api.orbit.pause(value) end
        if api.wings then api.wings.pause(value) end
        for _,module in ipairs(field_modules) do module.pause(value) end
        api.area.set_paused(value)
        api.elements.set_paused(value)
        for _,impact in ipairs(impacts) do impact.fx:set_animation_speed(value and 0 or 1) end
    end
    return api
end
return Combat
