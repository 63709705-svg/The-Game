-- A dedicated four-seat battle. The two edge crossings and speed samples use native movement orders.
local Road=require 'mifa_road'
local Layout=require 'mifa_map_layout'
local Check={}

function Check.run(ctx,wait,await,check)
    local road,combat,growth=ctx.road,ctx.combat,ctx.growth
    local h={}
    for id=1,4 do h[id]=assert(combat.hero(id),'road test requires four players') end
    ctx.enemies.set_spawning(false)
    ctx.enemies.set_ai(false)
    combat.set_autocast(false)
    local function place(actor,x,y)
        actor.unit:stop()
        actor.unit:set_point(ctx.point(x,y),false)
    end
    local function move(actor,x,y) actor.unit:move_to_pos(ctx.point(x,y)) end
    local function close(a,b) return math.abs(a-b)<.11 end
    local function probe(stage,actor)
        local s=road.state(actor)
        local distance,branches=Layout.road_distance(s.x,s.y)
        ctx.record('ROAD_PROBE',('stage=%s player=%d life=%d unit=%d phase=%s x=%.2f y=%.2f painted=%d branches=%d centre_cm=%.2f base=%.2f road=%.2f state=%.2f actual=%.2f expires=%d')
            :format(stage,actor.id,actor.life,actor.unit:get_id(),s.phase,s.x,s.y,s.inside and 1 or 0,
                branches,distance,s.base,s.bonus,s.state_speed,s.speed,s.expires))
        y3.player.with_local(function(viewer)
            if viewer:get_id()~=actor.id then return end
            local ui=road.inspect()
            ctx.record('ROAD_UI',('stage=%s player=%d visible=%d text=%s'):format(stage,
                actor.id,ui.visible and 1 or 0,(ui.text~='' and ui.text or '-'):gsub('%s+','_')))
        end)
        return s
    end
    local function spawn(kind)
        for _,p in ipairs({{550,-380},{-440,190},{100,-600},{550,480},{650,0},{-600,-450}}) do
            local a=ctx.enemies.spawn(p[1],p[2],{kind=kind,fixture=true,stationary=true,hp=80})
            if a then return a end
        end
        error('no_native_enemy_for_roads')
    end
    local function position(actor)
        local p=actor.unit:get_point()
        return p:get_x(),p:get_y()
    end
    local function capture()
        if arg.lua_mifa_capture~='yes' then return end
        y3.player.with_local(function(p)
            if p:get_id()==1 then GameAPI.screenshot_func_for_lua('MifaArenaCaptures','expedition_'..ctx.run..'_road',1600,900) end
        end)
    end
    ctx.record('ROAD_BEGIN',('material=%d terrain=%s rate=%.2f linger=%d'):format(Road.material,
        require('mifa_road_surface').terrain_sha256,Road.rate,Road.linger))
    place(h[1],1000,-350);place(h[2],1000,450);place(h[3],-1650,1100);place(h[4],100,240)
    wait(Road.linger+3)
    local off,on=probe('pace_off',h[1]),probe('pace_on',h[2])
    local cross=probe('junction',h[4])
    local _,branches=Layout.road_distance(cross.x,cross.y)
    check('road_one_bonus_at_junction',branches>=2 and close(cross.bonus,cross.base*Road.rate))
    check('road_native_base_and_bonus',off.phase=='off' and on.phase=='road' and close(off.speed,off.base)
        and close(on.speed,on.base*(1+Road.rate)))
    h[1].unit:set_facing(0,0);h[2].unit:set_facing(0,0)
    move(h[1],1800,-350);move(h[2],1800,450)
    wait(5)
    local x1,y1=position(h[1]);local x2,y2=position(h[2]);local from=ctx.tick()
    wait(14)
    local x3,y3pos=position(h[1]);local x4,y4=position(h[2])
    local walk1=math.sqrt((x3-x1)^2+(y3pos-y1)^2)
    local walk2=math.sqrt((x4-x2)^2+(y4-y2)^2)
    ctx.record('ROAD_DISTANCE',('start=%d ticks=%d off=%.2f on=%.2f off_x1=%.2f off_y1=%.2f off_x2=%.2f off_y2=%.2f on_x1=%.2f on_y1=%.2f on_x2=%.2f on_y2=%.2f')
        :format(from,ctx.tick()-from,walk1,walk2,x1,y1,x3,y3pos,x2,y2,x4,y4))
    check('road_actual_movement',walk1>70 and walk2/walk1>1.12 and walk2/walk1<1.39)

    place(h[1],1000,0);place(h[2],1400,1030)
    wait(Road.linger+3)
    probe('lower_outside',h[1]);probe('upper_outside',h[2])
    move(h[1],1000,260);move(h[2],1400,755)
    await(function() return road.state(h[1]).phase=='road' and road.state(h[2]).phase=='road' end,85,'both road edges')
    local low,high=probe('lower_inside',h[1]),probe('upper_inside',h[2])
    check('road_enter_both_shoulders',low.inside and high.inside and close(low.bonus,high.bonus))
    capture()
    local slow=-60
    local slow_ends=ctx.tick()+110
    h[1].unit:add_attr('移动速度',slow,'增益')
    ctx.record('ROAD_STATUS',('action=apply player=1 delta=%d due=%d'):format(slow,slow_ends))
    local slow_timer,slow_expired
    slow_timer=y3.timer.loop(.05,function()
        if ctx.tick()<slow_ends then return end
        slow_timer:remove()
        h[1].unit:add_attr('移动速度',-slow,'增益')
        slow_expired=true
        ctx.record('ROAD_STATUS',('action=expire player=1 delta=%d due=%d'):format(-slow,slow_ends))
    end)
    local overlap=probe('slow_over_road',h[1])
    check('road_native_status_coexists',close(overlap.state_speed,slow) and close(overlap.speed,overlap.base+overlap.bonus+slow))
    move(h[2],1400,1030)
    await(function() return road.state(h[2]).phase=='linger' end,70,'upper exit')
    local exit=probe('upper_exit',h[2])
    move(h[2],1400,755)
    await(function() return road.state(h[2]).phase=='road' end,18,'re-enter before expiry')
    local back=probe('upper_reenter',h[2])
    check('road_refresh_on_reentry',back.expires==0 and ctx.tick()<exit.expires and close(back.bonus,exit.bonus))

    move(h[1],1000,-160);move(h[2],1400,1070)
    await(function() return road.state(h[1]).phase=='linger' end,85,'lower exit')
    local lower=probe('lower_exit',h[1])
    check('road_both_sides_exit',lower.expires==ctx.tick()+Road.linger and not lower.inside and not exit.inside)
    -- Put drops at a stationary participant. Opening this real upgrade must stop the road timer too.
    local team=growth.state()
    for _=1,math.ceil((team.threshold-team.xp)/6) do
        local mob=spawn('EN_005')
        local x,y=position(h[4]);place(mob,x,y)
        mob.unit:kill_by(h[4].unit)
    end
    await(growth.paused,15,'road linger did not overlap upgrade')
    local frozen=ctx.tick();local clock=growth.choice_state(1).clock
    wait(12)
    local during=probe('pause_linger',h[1])
    local control=growth.choice_state(1).clock
    ctx.record('ROAD_CLOCK',('start=%d finish=%d control_start=%d control_finish=%d expires=%d')
        :format(frozen,ctx.tick(),clock,control,during.expires))
    check('road_linger_pauses',frozen==ctx.tick() and control>=clock+10 and during.phase=='linger'
        and during.expires==lower.expires and close(during.bonus,lower.bonus))
    for id=1,4 do
        local s=growth.choice_state(id)
        assert(growth.submit(id,s.round,s.batch_id,s.reward_id,s.choices[1].id,'local_test'))
    end
    await(function() return road.state(h[1]).phase=='off' and road.state(h[2]).phase=='off' end,42,'road expiry')
    local remaining=probe('expired_with_slow',h[1])
    check('road_expiry_preserves_slow',close(remaining.bonus,0) and close(remaining.state_speed,slow)
        and close(remaining.speed,remaining.base+slow))
    await(function() return slow_expired end,110,'native independent slow expiry')
    local restored=probe('status_expired',h[1])
    check('road_normal_speed_restored',close(restored.speed,restored.base) and close(restored.state_speed,0))

    place(h[3],950,410)
    local mob=spawn('EN_001')
    local enemy_base=mob.unit:get_attr('移动速度')
    place(mob,1020,410)
    wait(3)
    local before=probe('before_death',h[3])
    local enemy_speed=mob.unit:get_attr('移动速度')
    local ex,ey=position(mob)
    ctx.record('ROAD_ENEMY',('target=%d x=%.2f y=%.2f base=%.2f actual=%.2f'):format(mob.id,ex,ey,enemy_base,enemy_speed))
    check('road_excludes_crawler',Road.contains(ex,ey) and close(enemy_speed,enemy_base))
    assert(combat.melee(mob,h[3],1000,250))
    await(function() return h[3].ghost_unit~=nil end,10,'missing ghost')
    local dead=probe('ghost',h[3])
    local avatar=h[3].ghost_unit
    local ghost_speed=avatar:get_attr('移动速度')
    ctx.record('ROAD_GHOST',('player=3 body=%d avatar=%d base=%.2f actual=%.2f')
        :format(h[3].unit:get_id(),avatar:get_id(),before.base,ghost_speed))
    check('road_death_clears_before_ghost',before.phase=='road' and dead.phase=='off'
        and close(ghost_speed,before.base) and close(dead.bonus,0))
    assert(combat.revive(h[3],ctx.point(1450,1460)))
    wait(3)
    local reborn=probe('revive_off',h[3])
    check('road_revive_uses_current_surface',reborn.phase=='off' and not reborn.inside and close(reborn.speed,reborn.base))
    place(h[3],950,410);wait(3)
    local reapply=probe('revive_on',h[3])
    check('road_revive_can_reacquire',reapply.phase=='road' and close(reapply.bonus,reapply.base*Road.rate))
    combat.remove(mob,'road_probe_done')
    ctx.record('ROAD_END','players=4')
end
return Check
