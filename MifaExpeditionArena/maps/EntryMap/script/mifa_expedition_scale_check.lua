-- Four real native seats. P4's disconnect uses the production leave handler while
-- its client stays in the room as an independent witness of the remaining seats.
local Check={}

function Check.run(ctx,wait,await,check)
    local c,enemies,d=ctx.combat,ctx.enemies,assert(ctx.expedition)
    assert(ctx.expected_players==4 and ctx.training.phase()=='battle','four_player_expedition_required')
    local p4=assert(c.hero(4))
    assert(c.alive(p4),'P4 must be alive before the scaling scenario')
    enemies.set_ai(false);enemies.set_spawning(true);c.set_autocast(false)
    -- Native heroes remain on the starting pad and keep one passable escape lane.
    for id=1,4 do
        local h=assert(c.hero(id))
        h.unit:stop();h.unit:set_point(ctx.point(-180,id*100-250),false)
    end
    await(function() return d.state().stage>=2 end,2450,'missing_second_director_stage')
    assert(d.state().stage==2,'run scale fixture in the first mixed wave')
    local function next_beat()
        local prior=d.state().last
        await(function() return d.state().last and d.state().last~=prior end,100,'missing_spawn_decision')
        return d.state().last
    end
    -- A wound distinguishes existing live HP from a refill to the same max HP.
    local list=enemies.targets()
    if #list<2 then
        await(function() return #enemies.targets()>=2 end,180,'missing_incumbents')
        list=enemies.targets()
    end
    local sentinel=list[1]
    for i=#list,3,-1 do c.remove(list[i],'scale_fixture_space') end
    sentinel.unit:set_hp(math.max(1,sentinel.unit:get_hp()-7))
    local function snapshot(label)
        local result={}
        for _,a in ipairs(enemies.targets()) do
            local hp,max=a.unit:get_hp(),a.unit:get_attr('最大生命')
            result[a.id]={hp,max}
            ctx.record('SCALE_HEALTH',('stage=%s target=%d hp=%.2f max_hp=%.2f'):format(label,a.id,hp,max))
        end
        return result
    end
    local function preserved(before,after)
        for id,v in pairs(before) do
            if not after[id] or v[1]~=after[id][1] or v[2]~=after[id][2] then return false end
        end
        return true
    end
    local function observe(label,beat,online,living,why)
        ctx.record('SCALE_DECISION',('stage=%s at=%d online=%d living=%d interval=%d cap=%d ranged=%d actual=%s actor=%d')
            :format(label,beat.tick,beat.online,beat.living,beat.interval,beat.cap,beat.ranged,beat.result,beat.actor_id))
        return beat.online==online and beat.living==living and beat.result==why
    end
    local base=next_beat()
    check('scale_four_live_spawns',observe('base',base,4,4,'ok') and base.stage==2 and base.actor_id>0)
    local before=snapshot('before_ghost')
    p4.unit:kill_by(sentinel.unit)
    await(function() return p4.death_recorded and not c.alive(p4) end,4,'missing_native_ghost')
    local down=next_beat()
    check('scale_ghost_updates_next_spawn',observe('ghost',down,4,3,'ok') and down.tick==base.next_tick
        and down.interval>base.interval and down.cap<base.cap and down.ranged<base.ranged
        and preserved(before,snapshot('ghost')))
    assert(c.revive(p4,ctx.point(-180,150)))
    local back=next_beat()
    check('scale_revive_restores_next_spawn',observe('revived',back,4,4,'ok') and back.tick==down.next_tick
        and back.interval==base.interval and back.cap==base.cap and back.ranged==base.ranged
        and preserved(before,snapshot('revived')))
    await(function() return #enemies.targets()==back.cap end,500,'natural_spawn_cap_was_not_reached')
    local at_cap=d.state().last
    local road=assert(ctx.road)
    local site
    for _,p in ipairs(ctx.layout.roads[2]) do
        if road.contains(p[1],p[2]) and p4.unit:can_walk_to(p4.unit:get_point(),ctx.point(p[1],p[2])) then
            site=ctx.point(p[1],p[2]);break
        end
    end
    assert(site,'no_walkable_painted_road_sample')
    p4.unit:stop();p4.unit:set_point(site,false)
    await(function() local r=road.state(p4);return r.inside and r.phase=='road' and r.bonus>0 end,4,'no_active_P4_road_bonus')
    local function road_sample(label)
        local r=road.state(p4)
        ctx.record('SCALE_ROAD',('stage=%s player=4 phase=%s painted=%d base=%.2f bonus=%.2f actual=%.2f x=%.2f y=%.2f')
            :format(label,r.phase,r.inside and 1 or 0,r.base,r.bonus,r.speed,r.x,r.y))
        return r
    end
    local with_road=road_sample('before_leave')
    local full=snapshot('before_leave')
    ctx.record('SCALE_DISCONNECT',('player=4 origin=production_handler occupied=%d'):format(#enemies.targets()))
    assert(c.leave_seat(4,'native_disconnect'))
    local without_road=road_sample('left')
    check('scale_disconnect_clears_road_bonus',without_road.inside and without_road.phase=='off' and without_road.bonus==0
        and math.abs(with_road.speed-with_road.bonus-without_road.speed)<.01)
    local fewer=next_beat()
    check('scale_departure_keeps_overcap_enemies',observe('left_cap',fewer,3,3,'cap') and fewer.tick==at_cap.next_tick
        and fewer.interval>back.interval and fewer.ranged<back.ranged and fewer.cap<back.cap and fewer.actor_id==0
        and #enemies.targets()==back.cap and preserved(full,snapshot('left_cap')))
    list=enemies.targets()
    for i=#list,fewer.cap,-1 do c.remove(list[i],'scale_fixture_space') end
    local retained=snapshot('before_replacement')
    local replacement=next_beat()
    check('scale_departed_next_actual_spawn',observe('left_spawn',replacement,3,3,'ok') and replacement.tick==fewer.next_tick
        and replacement.actor_id>0 and #enemies.targets()==fewer.cap and preserved(retained,snapshot('left_spawn'))
        and sentinel.unit:get_hp()<sentinel.unit:get_attr('最大生命'))
    ctx.record('SCALE_END',('sentinel=%d hp=%.2f max_hp=%.2f native_clients=4'):format(sentinel.id,sentinel.unit:get_hp(),sentinel.unit:get_attr('最大生命')))
end
return Check
