-- Single native player. Additional actors below exercise seat arbitration on the same client.
local Check = {}

function Check.start(ctx)
    local combat, enemies, growth = ctx.combat, ctx.enemies, ctx.growth
    local rounds, cases, failures, last_pickup = 0, 0, 0, nil
    local filmed_id, filmed_lock
    local hero
    local function wait(ticks)
        for _=1,ticks do coroutine.yield() end
    end
    local function until_true(predicate, limit, description)
        for _=1,limit do
            if predicate() then return end
            wait(1)
        end
        assert(predicate(),description)
    end
    local function phase(name)
        if rounds>0 then ctx.reset() end
        rounds=rounds+1
        hero=assert(combat.hero(1))
        last_pickup=nil
        ctx.record('GROWTH_PHASE','name='..name)
    end
    local function check(name,ok,detail)
        cases=cases+1
        if not ok then failures=failures+1 end
        ctx.record('GROWTH_CASE',('name=%s pass=%d %s'):format(name,ok and 1 or 0,detail or ''))
    end
    local function place(actor,x,y)
        actor.unit:stop()
        actor.unit:set_point(ctx.point(x,y),false)
    end
    local function spawn(kind,x,y)
        return assert(enemies.spawn(x,y,{kind=kind,fixture=true,stationary=true}))
    end
    local function shot(label)
        if arg.lua_mifa_capture=='yes' then
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures','growth_'..ctx.run..'_'..label,1600,900)
        end
    end
    local function hud(label,expected_orbs)
        y3.player.with_local(function()
            local v,s=ctx.growth_view.inspect(),growth.state()
            local expected=s.xp/s.threshold
            local level_text=tostring(v.level_text):gsub('%s+','')
            local xp_text=tostring(v.xp_text):gsub('%s+','')
            local matches=level_text:find(tostring(s.level),1,true) and xp_text:find(s.xp..'/'..s.threshold,1,true)
            check('hud_'..label,matches and v.label_visible and math.abs(v.ratio-expected)<0.015
                and v.orb_count==expected_orbs and v.visible_orbs==expected_orbs,
                ('level_text=%s xp_text=%s ratio=%.4f orbs=%d visible=%d'):format(level_text,xp_text,v.ratio,v.orb_count,v.visible_orbs))
        end)
        shot(label)
    end
    local function solo_frame(label,original)
        if arg.lua_mifa_capture~='yes' then return end
        local current=growth.orbs()[1]
        if current and current.id~=original.id then current=nil end
        local receipt=last_pickup and last_pickup.id==original.id and last_pickup
        local position=hero.unit:get_point()
        y3.player.with_local(function()
            local visible,x,y=ctx.growth_view.inspect_orb(original.id)
            local file=('shardsolo_%s_%s'):format(ctx.run,label)
            ctx.record('SHARDSOLO_FRAME',('stage=%s id=%s player=1 x=%.3f y=%.3f target_x=%.3f target_y=%.3f collector=%d visible=%d screen_x=%.3f screen_y=%.3f width=%.1f height=%.1f wall_ns=%s total=%d file=%s.png')
                :format(label,original.id,current and current.x or receipt and tonumber(receipt.x) or original.x,
                    current and current.y or receipt and tonumber(receipt.y) or original.y,
                    position:get_x(),position:get_y(),current and current.collector or receipt and tonumber(receipt.player) or 0,
                    visible and 1 or 0,x,y,y3.ui.get_window_width(),y3.ui.get_window_height(),
                    tostring(python.debug_ns_timestamp()),growth.state().total,file))
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',file,1280,720)
        end)
    end
    local function playthrough()
        phase('solo_combat')
        combat.set_autocast(true)
        for i,kind in ipairs({'EN_001','EN_005'}) do
            local start=hero.unit:get_point()
            local live=i==2 and arg.lua_mifa_capture=='yes'
            local function live_frame(stage,orb)
                if not live then return end
                local current=growth.orbs()[1]
                local receipt=orb and last_pickup and last_pickup.id==orb.id and last_pickup
                local pos=hero.unit:get_point()
                y3.player.with_local(function()
                    local visible,sx,sy=ctx.growth_view.inspect_orb(orb and orb.id or '')
                    ctx.record('SHARDSOLO_LIVE',('stage=%s id=%s counter_ns=%s total=%d collector=%d x=%.3f y=%.3f target_x=%.3f target_y=%.3f visible=%d screen_x=%.3f screen_y=%.3f width=%d height=%d')
                        :format(stage,orb and orb.id or 'none',tostring(python.debug_ns_timestamp()),growth.state().total,
                            current and current.collector or receipt and tonumber(receipt.player) or 0,
                            current and current.x or receipt and tonumber(receipt.x) or 0,
                            current and current.y or receipt and tonumber(receipt.y) or 0,
                            pos:get_x(),pos:get_y(),visible and 1 or 0,sx,sy,y3.ui.get_window_width(),y3.ui.get_window_height()))
                    if stage~='arm' and (stage~='walk' or current and current.collector or ctx.tick()%4==0) then
                        local name=('shardsolo_live_%s_%s_%04d'):format(ctx.run,stage,ctx.tick())
                        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',name,1280,720)
                    end
                end)
            end
            if live then live_frame('arm');wait(25) end
            local mob=spawn(kind,start:get_x()+510,start:get_y())
            until_true(function() return #growth.orbs()==1 end,180,'missing real drop '..kind)
            local orb=growth.orbs()[1]
            live_frame('drop',orb)
            local previous=i==1 and 0 or 4
            wait(24)
            check('distant_'..kind,not combat.alive(mob) and growth.state().total==previous and #growth.orbs()==1)
            if i==1 then
                hud('drop',1)
                filmed_id=orb.id
                if arg.lua_mifa_capture=='yes' then
                    y3.game.set_game_speed(.125)
                    ctx.record('SHARDSOLO_CAPTURE_RATE','wall_scale=0.125 simulation_hz=20')
                    wait(3)
                end
                solo_frame('drop',orb)
            end
            ctx.set_local_key('W',true,'injected')
            for _=1,140 do
                if i==1 and filmed_lock then
                    solo_frame(('f%02d'):format(ctx.tick()-filmed_lock),orb)
                end
                if growth.state().total>previous then live_frame('arrival',orb);break end
                live_frame('walk',orb)
                wait(1)
            end
            assert(growth.state().total>previous,'W did not reach '..kind)
            ctx.set_local_key('W',false,'injected')
            for _=1,3 do
                wait(1)
                if i==1 and filmed_lock then solo_frame(('f%02d'):format(ctx.tick()-filmed_lock),orb) end
            end
            if live then
                live_frame('post',orb)
                wait(12) -- Retain the native receipt onscreen after arrival for the normal-speed window capture.
            end
            filmed_id,filmed_lock=nil,nil
            if i==1 and arg.lua_mifa_capture=='yes' then wait(2);y3.game.set_game_speed(1) end
            local stop=hero.unit:get_point()
            check('walk_pickup_'..kind,stop:get_x()-start:get_x()>150 and #growth.orbs()==0
                and not growth.try_pickup(orb.id,1),('moved_cm=%.2f'):format(stop:get_x()-start:get_x()))
            hud(i==1 and 'progress' or 'level',0)
        end
        local state=growth.state()
        check('solo_level',state.level==2 and state.total==10 and state.xp==0 and state.threshold==15
            and #growth.queue(1)==1 and #growth.queue(2)==0)
    end
    local function boundary()
        phase('pickup_boundary')
        local mob=spawn('EN_001',610,0)
        mob.unit:kill_by(hero.unit)
        wait(3)
        local orb=assert(growth.orbs()[1])
        local function distance()
            local actual=hero.unit:get_point()
            return math.sqrt((orb.x-actual:get_x())^2+(orb.y-actual:get_y())^2)
        end
        local expected_radius=240
        place(hero,orb.x+expected_radius+1,orb.y)
        wait(5)
        check('outside_radius',growth.state().total==0 and not growth.try_pickup(orb.id,1),
            ('distance=%.6f'):format(distance()))
        place(hero,orb.x+expected_radius+0.001,orb.y)
        wait(4)
        check('just_outside_radius',growth.state().total==0 and not growth.try_pickup(orb.id,1),
            ('distance=%.6f'):format(distance()))
        place(hero,orb.x+180,orb.y+180)
        wait(4)
        check('square_corner_excluded',growth.state().total==0 and not growth.try_pickup(orb.id,1),
            ('distance=%.6f'):format(distance()))
        place(hero,orb.x+expected_radius,orb.y)
        wait(10)
        if growth.state().total==0 then
            local actual=hero.unit:get_point()
            local dx,dy=actual:get_x()-orb.x,actual:get_y()-orb.y
            local ok,reason=growth.try_pickup(orb.id,1)
            local target=ctx.point(orb.x,orb.y)
            ctx.record('EDGE_GEOMETRY',('x=%.12f y=%.12f ox=%.12f oy=%.12f squared=%.12f mul=%.12f limit=%.12f native=%.12f ideal=%.12f manual=%s reason=%s')
                :format(actual:get_x(),actual:get_y(),orb.x,orb.y,dx^2+dy^2,dx*dx+dy*dy,expected_radius^2,
                    actual:get_distance_with(target),ctx.point(orb.x+expected_radius,orb.y):get_distance_with(target),tostring(ok),tostring(reason)))
            -- The automatic scan is independently required even when the manual lookup succeeded.
            check('automatic_edge_scan',false)
        end
        check('inclusive_edge',growth.state().total==4 and #growth.orbs()==0,
            ('distance=%.6f'):format(distance()))
    end
    local function auxiliary_seats()
        local seats={hero}
        local owner=y3.player.get_by_id(1)
        for id=2,4 do
            local unit=assert(y3.unit.create_unit(owner,hero.unit:get_key(),ctx.point(-700,id*110),0))
            unit:add_state('禁止普攻')
            unit:add_state('禁止施法')
            seats[id]=combat.register_hero({id=id,player=owner,unit=unit})
        end
        return seats
    end
    local function obstacle_edges()
        phase('drop_geometry')
        local north,rock=ctx.layout.wall_probes()[1],ctx.layout.obstacles[1]
        -- Select the first reachable navigation cell beside the mesh. The native
        -- cell containing an exact geometric offset can belong to the blocker.
        local rock_x
        for offset=80,180,25 do
            local x=rock.x-rock.radius-offset
            if enemies.valid(x,rock.y,{fixture=true}) then rock_x=x; break end
        end
        assert(rock_x,'no reachable cell beside the rock')
        for _,p in ipairs({{north[6]-100,north[5]},{rock_x,rock.y}}) do
            local mob=spawn('EN_001',p[1],p[2])
            mob.unit:kill_by(hero.unit)
        end
        wait(4)
        local orbs=growth.orbs()
        local legal=#orbs==2
        for _,orb in ipairs(orbs) do
            legal=legal and ctx.layout.contains(orb.x,orb.y,0)
                and (orb.x-rock.x)^2+(orb.y-rock.y)^2>rock.radius^2
                and hero.unit:can_walk_to(hero.unit:get_point(),ctx.point(orb.x,orb.y))
        end
        check('wall_and_rock_drops_reachable',legal)
    end
    local function burst()
        phase('four_seat_fixture')
        local seats=auxiliary_seats()
        for i=1,5 do
            local mob=spawn(i==1 and 'EN_001' or 'EN_005',750,0)
            mob.unit:kill_by(hero.unit)
        end
        wait(5)
        local orbs=growth.orbs()
        check('five_distinct',#orbs==5 and growth.state().total==0)
        for _,actor in ipairs(seats) do place(actor,750,0) end
        wait(10)
        local state=growth.state()
        check('two_level_burst',state.level==3 and state.xp==3 and state.total==28 and state.threshold==20)
        check('shared_contention',last_pickup and last_pickup.count=='4' and last_pickup.contenders=='1,2,3,4'
            and #ctx.roster()==1 and #growth.orbs()==0)
        local queues_ok=true
        for id=1,4 do
            local q=growth.queue(id)
            queues_ok=queues_ok and #q==2 and q[1].level==2 and q[2].level==3
                and q[1].player_id==id and q[2].player_id==id
        end
        check('four_reward_queues',queues_ok)
        combat.leave_seat(4,'fixture_leave')
        wait(4)
        check('left_queue_cleared',#growth.queue(4)==0 and #growth.queue(1)==2)
        -- Finish both batches before the next pickups; the combat clock is paused during selection.
        for batch=1,2 do
            for seat=1,3 do
                local state=growth.choice_state(seat)
                assert(growth.submit(seat,state.round,state.batch_id,state.reward_id,'UG_006','ui'))
            end
            wait(2)
        end
        local contested=spawn('EN_001',1270,0)
        contested.unit:kill_by(hero.unit)
        wait(4)
        local nearest=assert(growth.orbs()[1])
        place(seats[1],nearest.x-80,nearest.y)
        place(seats[3],nearest.x+15,nearest.y)
        wait(10)
        check('nearest_seat_wins',last_pickup and last_pickup.player=='3' and last_pickup.contenders=='1,3'
            and growth.state().total==32)
        place(seats[1],750,0)
        place(seats[3],750,0)
        local mob=spawn('EN_001',1600,0)
        mob.unit:kill_by(hero.unit)
        wait(4)
        local orb=assert(growth.orbs()[1])
        place(seats[4],orb.x,orb.y)
        wait(4)
        check('left_cannot_pick',growth.state().total==32 and not growth.try_pickup(orb.id,4))
        place(hero,orb.x,orb.y)
        combat.set_ghost(hero,true)
        wait(4)
        check('ghost_can_pick',growth.state().total==36 and #growth.orbs()==0)
        local survivor=spawn('EN_001',2500,0)
        survivor.unit:kill_by(seats[2].unit)
        wait(4)
        local stale=assert(growth.orbs()[1]).id
        phase('restart')
        wait(4)
        check('clean_restart',growth.state().level==1 and growth.state().total==0 and #growth.orbs()==0
            and #growth.queue(1)==0 and not growth.try_pickup(stale,1))
        hud('reset',0)
    end
    local function opening()
        phase('normal_opening')
        enemies.set_spawning(true)
        enemies.set_ai(true)
        combat.set_autocast(true)
        for i=1,1150 do
            if growth.state().level>=2 then break end
            if i%5==0 then
                local orb=growth.orbs()[1]
                if orb and hero.unit:is_alive() then hero.unit:move_to_pos(ctx.point(orb.x,orb.y)) end
            end
            wait(1)
        end
        local s=growth.state()
        check('normal_director_to_level',hero.unit:is_alive() and s.level>=2 and #ctx.roster()==1,
            ('level=%d xp=%d threshold=%d hp=%.0f'):format(s.level,s.xp,s.threshold,hero.unit:get_hp()))
        shot('opening')
    end
    local suite=coroutine.create(function()
        playthrough()
        boundary()
        burst()
        obstacle_edges()
        opening()
    end)
    local timer
    timer=y3.timer.loop(0.05,function()
        local ok,err=coroutine.resume(suite)
        if not ok then
            failures=failures+1
            ctx.record('GROWTH_ERROR','detail='..tostring(err):gsub('%s','_'))
        end
        if not ok or coroutine.status(suite)=='dead' then
            timer:remove()
            enemies.set_spawning(false)
            enemies.set_ai(false)
            combat.set_autocast(false)
            ctx.record('GROWTH_END',('cases=%d failures=%d'):format(cases,failures))
            y3.timer.wait(1,function() GameAPI.lobby_exit_game(y3.player.get_by_id(1).handle) end)
        end
    end)
    return function(kind,detail)
        if kind=='XP_ATTRACT' and filmed_id and detail:match('^id=(%S+)')==filmed_id then
            filmed_lock=ctx.tick()
        elseif kind=='XP_PICKUP' then
            last_pickup={}
            for k,v in detail:gmatch('([%w_]+)=([^%s]+)') do last_pickup[k]=v end
        end
    end
end
return Check
