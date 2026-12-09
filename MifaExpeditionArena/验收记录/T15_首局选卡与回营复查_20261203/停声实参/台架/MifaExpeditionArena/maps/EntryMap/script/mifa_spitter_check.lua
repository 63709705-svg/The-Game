-- Single-client Y3 acceptance checks. The second registered actor is a native
-- test unit owned by P1; it does not add another network player or accept input.
local Check = {}

function Check.start(ctx)
    local c, enemies = ctx.combat, ctx.enemies
    local hero, history
    local cases, failures = 0, 0
    local function wait(n)
        for _=1,n do coroutine.yield() end
    end
    local function observe(kind, detail, round, tick)
        if not history or not (kind:match('^SPIT_') or kind=='ENEMY_CREATED' or kind=='ENEMY_MELEE') then return end
        local row={event=kind,round=round,tick=tick}
        for key,value in (detail or ''):gmatch('([%w_]+)=([^%s]+)') do row[key]=value end
        history[#history+1]=row
    end
    local function phase(name)
        if history then ctx.reset() end
        hero=assert(c.hero(1))
        history={}
        ctx.record('SPITTER_PHASE','name='..name)
    end
    local function check(name, ok, notes)
        cases=cases+1
        if not ok then failures=failures+1 end
        ctx.record('SPITTER_CASE',('name=%s pass=%d %s'):format(name,ok and 1 or 0,notes or ''))
    end
    local function until_true(fn,limit)
        for _=1,limit do
            local v=fn()
            if v then return v end
            wait(1)
        end
        return fn()
    end
    local function event(kind,key,limit)
        return assert(until_true(function()
            for _,r in ipairs(history) do
                if r.event==kind and (not key or r.key==key) then return r end
            end
        end,limit), 'missing '..kind..' '..tostring(key))
    end
    local function count(kind)
        local n=0
        for _,row in ipairs(history) do if row.event==kind then n=n+1 end end
        return n
    end
    local function place(actor,x,y)
        actor.unit:stop()
        actor.unit:set_point(ctx.point(x,y),false)
    end
    local function spawn(kind,x,y)
        local actor,reason=enemies.spawn(x,y,{kind=kind,fixture=true})
        assert(actor,('spawn %s at %.0f,%.0f: %s'):format(kind,x,y,tostring(reason)))
        return actor
    end
    local function shot(name)
        if arg.lua_mifa_capture=='yes' then
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures','spitter_'..ctx.run..'_'..name,1600,900)
        end
    end
    local function actors_at(hx,hy,sx,sy)
        place(hero,hx,hy)
        local mob=spawn('EN_005',sx,sy)
        enemies.set_ai(true)
        return mob
    end
    local function alternate(x,y)
        local owner=y3.player.get_by_id(1)
        local unit=assert(y3.unit.create_unit(owner,hero.unit:get_key(),ctx.point(x,y),0))
        unit:add_state('禁止普攻')
        unit:add_state('禁止施法')
        return c.register_hero({id=2,unit=unit,player=owner})
    end
    local function center_combat(dodge)
        phase(dodge and 'sidestep' or 'standing')
        local mob=actors_at(0,0,0,dodge and -515 or -1050)
        if dodge then
            enemies.set_ai(false)
            wait(14)
            shot('dodge_before')
            wait(18)
            enemies.set_ai(true)
        end
        local warn=event('SPIT_WARN',nil,140)
        if not dodge then
            local at=mob.unit:get_point()
            check('approaches_to_range',at:get_y()>-980 and at:get_y()<-250 and hero.unit:get_hp()==100,
                ('caster_y=%.1f'):format(at:get_y()))
        end
        local from=mob.unit:get_point()
        wait(4)
        shot(dodge and 'dodge_warning' or 'stand_warning')
        if dodge then ctx.set_local_key('W',true,'injected') end
        local fired=event('SPIT_FIRE',warn.key,32)
        local now=mob.unit:get_point()
        local drift=math.sqrt((from:get_x()-now:get_x())^2+(from:get_y()-now:get_y())^2)
        check(dodge and 'holds_direction_on_dodge' or 'stops_to_aim',drift<12 and fired.tick>warn.tick
            and fired.dx==warn.dx and fired.dy==warn.dy,('drift=%.1f warning_ticks=%d'):format(drift,fired.tick-warn.tick))
        wait(7)
        shot(dodge and 'dodge_flight' or 'stand_flight')
        if dodge then
            ctx.set_local_key('W',false,'injected')
            wait(3)
            local moved=hero.unit:get_point():get_x()
            local over=event('SPIT_END',warn.key,75)
            check('sidestep_avoids_damage',moved>100 and hero.unit:get_hp()==100 and over.reason=='timeout',
                ('lateral=%.1f hp=%.0f end_reason=%s'):format(moved,hero.unit:get_hp(),over.reason))
        else
            local over=event('SPIT_END',warn.key,65)
            check('standing_hit_once',over.reason=='hit' and hero.unit:get_hp()==92 and hero.hits==1,
                ('hp=%.0f hits=%d'):format(hero.unit:get_hp(),hero.hits))
        end
    end
    local function diagonal()
        phase('diagonal')
        actors_at(0,0,-420,-450)
        local warn=event('SPIT_WARN',nil,40)
        wait(6)
        local function project(x,y)
            local point=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(ctx.point(x,y).handle))
            return point:get_x()/y3.ui.get_window_width(),1-point:get_y()/y3.ui.get_window_height()
        end
        local ax,ay=project(-420,-450)
        local bx,by=project(0,0)
        ctx.record('SPIT_SCREEN_RAY',('start_x=%.6f start_y=%.6f target_x=%.6f target_y=%.6f'):format(ax,ay,bx,by))
        shot('diagonal_warning')
        local fire=event('SPIT_FIRE',warn.key,25)
        wait(10)
        shot('diagonal_flight')
        local impact=event('SPIT_END',warn.key,55)
        check('diagonal_aim_and_hit',impact.reason=='hit' and hero.unit:get_hp()==92 and
            math.abs(tonumber(fire.dx))>0.55 and math.abs(tonumber(fire.dy))>0.55)
    end
    local function cover()
        local r=ctx.layout.obstacles[1]
        phase('cover')
        local mob=actors_at(r.x+r.radius+110,r.y,r.x-r.radius-110,r.y)
        wait(15)
        check('no_firing_from_cover',count('SPIT_FIRE')==0 and count('SPIT_WARN')==0 and hero.unit:get_hp()==100)
        phase('rock_impact')
        -- Aim at a hero on the near side. After lock the clear ray continues into the outcrop.
        mob=actors_at(r.x-r.radius-95,r.y,r.x-r.radius-570,r.y)
        local w=event('SPIT_WARN',nil,40)
        place(hero,r.x+r.radius+120,r.y)
        local f=event('SPIT_FIRE',w.key,40)
        local over=event('SPIT_END',w.key,75)
        check('rock_stops_live_projectile',over.reason=='rock' and hero.unit:get_hp()==100)
        phase('wall_impact')
        local north=ctx.layout.wall_probes()[1]
        local x,y=north[6]-170,north[5]
        actors_at(x,y,x-390,y)
        w=event('SPIT_WARN',nil,40)
        event('SPIT_FIRE',w.key,40)
        place(hero,x,y+300)
        over=event('SPIT_END',w.key,75)
        check('boundary_stops_live_projectile',over.reason=='wall' and hero.unit:get_hp()==100)
    end
    local function cleanup()
        phase('caster_dies')
        local mob=actors_at(0,0,0,-500)
        local w=event('SPIT_WARN',nil,40)
        mob.unit:kill_by(hero.unit)
        wait(32)
        local warnings,shots=enemies.ranged_counts()
        check('caster_death_cancels_warning',warnings==0 and shots==0 and count('SPIT_FIRE')==0 and count('SPIT_WARN_CANCEL')==1)
        phase('in_flight')
        mob=actors_at(0,0,0,-700)
        w=event('SPIT_WARN',nil,40)
        event('SPIT_FIRE',w.key,40)
        mob.unit:kill_by(hero.unit)
        local over=event('SPIT_END',w.key,65)
        check('committed_shot_after_caster_death',over.reason=='hit' and hero.unit:get_hp()==92)
        phase('before_restart')
        actors_at(0,0,0,-660)
        w=event('SPIT_WARN',nil,40)
        event('SPIT_FIRE',w.key,40)
        phase('after_restart')
        wait(65)
        warnings,shots=enemies.ranged_counts()
        check('round_clears_old_shot',warnings==0 and shots==0 and hero.unit:get_hp()==100 and count('SPIT_FIRE')==0)
    end
    local function retarget()
        phase('ghost_in_flight')
        actors_at(0,0,0,-500)
        local backup=alternate(0,260)
        local aim=event('SPIT_WARN',nil,40)
        event('SPIT_FIRE',aim.key,40)
        c.set_ghost(hero,true)
        local impact=event('SPIT_END',aim.key,65)
        check('shot_passes_through_ghost',impact.reason=='hit' and tonumber(impact.hit)==backup.id and
            hero.unit:get_hp()==100 and backup.unit:get_hp()==92)
        phase('retarget')
        place(hero,0,0)
        local second=alternate(0,420)
        local melee=spawn('EN_001',250,0)
        local ranged=spawn('EN_005',0,-380)
        enemies.set_ai(true)
        local function both(target)
            return enemies.target(melee)==target and enemies.target(ranged)==target
        end
        local w=event('SPIT_WARN',nil,80)
        check('both_choose_live_nearest',both(hero) and #ctx.roster()==1)
        hero.unit:kill_by(melee.unit)
        local switched=until_true(function() return both(second) end,12)
        check('both_reselect_after_death',switched and not c.alive(hero))
        local cancelled=event('SPIT_WARN_CANCEL',w.key,10)
        check('lost_lock_cancelled',cancelled~=nil)
        hero.unit:reborn(ctx.point(0,0))
        wait(2)
        c.set_ghost(hero,true)
        wait(8)
        check('living_ghost_excluded',hero.unit:is_alive() and not c.alive(hero) and both(second))
        c.set_ghost(hero,false)
        place(hero,0,680)
        -- With the nearest candidate removed by the production leave handler, both switch to P1.
        c.leave_seat(2,'fixture_leave')
        local back=until_true(function() return both(hero) end,12)
        check('both_reselect_after_leave',back and second.unit:is_alive() and not c.alive(second))
        c.set_ghost(hero,true)
        local idle=until_true(function() return both(nil) end,12)
        local before=count('SPIT_FIRE')+count('ENEMY_MELEE')
        local start=melee.unit:get_point()
        wait(80)
        local now=melee.unit:get_point()
        check('no_targets_idle',idle and before==count('SPIT_FIRE')+count('ENEMY_MELEE') and
            math.abs(now:get_x()-start:get_x())+math.abs(now:get_y()-start:get_y())<30)
        c.set_ghost(hero,false)
        check('reacquire_on_return',until_true(function() return both(hero) end,12) and c.alive(hero))
    end
    local function opening()
        phase('normal_opening')
        enemies.set_spawning(true)
        enemies.set_ai(true)
        c.set_autocast(true)
        local warning=event('SPIT_WARN',nil,420)
        local fire=event('SPIT_FIRE',warning.key,45)
        check('normal_mixed_encounter',fire~=nil and hero.unit:is_alive())
        shot('opening')
    end
    local suite=coroutine.create(function()
        center_combat(false)
        center_combat(true)
        diagonal()
        cover()
        cleanup()
        retarget()
        opening()
    end)
    local timer
    timer=y3.timer.loop(0.05,function()
        local ok,err=coroutine.resume(suite)
        if not ok then
            failures=failures+1
            ctx.record('SPITTER_ERROR','detail='..tostring(err):gsub('%s','_'))
        end
        if not ok or coroutine.status(suite)=='dead' then
            timer:remove()
            ctx.record('SPITTER_END',('cases=%d failures=%d'):format(cases,failures))
            enemies.set_spawning(false)
            enemies.set_ai(false)
            c.set_autocast(false)
            y3.timer.wait(1,function() GameAPI.lobby_exit_game(y3.player.get_by_id(1).handle) end)
        end
    end)
    return observe
end
return Check
