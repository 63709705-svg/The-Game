-- Only launched by -CheckCombat. Fixtures exercise the same actors, AI, spawn director,
-- projectile simulation and damage entry points as a regular MP_001 round.
local Check = {}

function Check.start(ctx)
    local c, enemies, hero
    local failures, cases = 0, 0
    local function wait(n)
        for _ = 1, n do coroutine.yield() end
    end
    local function check(name, passed, details)
        cases = cases + 1
        if not passed then failures = failures + 1 end
        ctx.record('COMBAT_CHECK', ('name=%s pass=%d %s'):format(name, passed and 1 or 0, details or ''))
    end
    local function phase(name, reset)
        if reset then ctx.reset() end
        c, enemies = ctx.combat, ctx.enemies
        enemies.set_spawning(false)
        enemies.set_ai(false)
        c.set_autocast(false)
        hero = assert(c.hero(1), 'missing hero')
        ctx.record('COMBAT_PHASE', 'name='..name)
    end
    local function place(actor, x, y)
        actor.unit:stop()
        actor.unit:set_point(ctx.point(x, y), false)
    end
    local function spawn(x, y, stationary)
        local actor, reason = enemies.spawn(x, y, {fixture=true, stationary=stationary == true})
        assert(actor, ('fixture rejected at %.2f,%.2f: %s'):format(x,y,tostring(reason)))
        return actor
    end
    local function picture(name)
        if arg.lua_mifa_capture == 'yes' then
            local file='combat_'..ctx.run..'_'..name
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',file,1600,900)
            return file..'.png'
        end
    end
    local function dist(a, b)
        return math.sqrt((a:get_x()-b:get_x())^2 + (a:get_y()-b:get_y())^2)
    end
    local function targeting()
        phase('targeting', false)
        place(hero, 0, 0)
        wait(2)
        check('hero_100', hero.unit:get_hp()==100)
        check('no_target', not c.cast(hero) and #c.projectiles()==0)
        local far = spawn(720,0,true)
        local first = spawn(0,-320,true)
        local second = spawn(0,320,true)
        local shot = assert(c.cast(hero))
        check('nearest_tie', shot.target==first and first.id<second.id and far.id<first.id,
            ('selected=%d far=%d first=%d second=%d'):format(shot.target.id,far.id,first.id,second.id))
        c.resolve('qa-die-in-flight','spell',hero,first,30)
        wait(24)
        check('cancel_dead_target', #c.projectiles()==0 and second.unit:get_hp()==30 and far.unit:get_hp()==30)
        local next_shot = assert(c.cast(hero))
        check('new_cast_reselects', next_shot.target==second)
        wait(22)
        check('reselected_hit', second.unit:get_hp()==20)
        place(second,0,1350)
        place(far,1300,0)
        check('range_limit',not c.cast(hero) and #c.projectiles()==0)
        place(far,1200,0)
        local moving = assert(c.cast(hero))
        wait(3)
        local travel = dist(ctx.point(moving.x,moving.y),hero.unit:get_point())
        check('flight_speed',math.abs(travel-180)<3,('distance=%.1f ticks=3'):format(travel))
        place(far,1000,300)
        wait(24)
        check('tracks_new_position',far.unit:get_hp()==20 and #c.projectiles()==0)
    end
    local function damage()
        phase('damage', true)
        place(hero,0,0)
        local first, second = spawn(600,0,true), spawn(760,0,true)
        local ok = c.resolve('qa-ally','melee',second,first,6,240)
        check('friendly_rejected', not ok and first.unit:get_hp()==30)
        first.unit:add_state('无敌')
        local blocked = c.resolve('qa-invulnerable','spell',hero,first,10)
        check('invulnerable_rejected', not blocked and first.unit:get_hp()==30)
        first.unit:remove_state('无敌')
        local one = c.resolve('qa-duplicate','spell',hero,first,10)
        local twice = c.resolve('qa-duplicate','spell',hero,first,10)
        check('duplicate_once',one and not twice and first.unit:get_hp()==20)
        local last = c.resolve('qa-lethal-a','spell',hero,first,20)
        local late = c.resolve('qa-lethal-b','spell',hero,first,20)
        check('death_once',last and not late and first.deaths==1)
        local out = c.resolve('qa-range','melee',second,hero,6,150)
        check('melee_out_of_range',not out and hero.unit:get_hp()==100)

        -- Keep this a mid-round death so a committed shot can finish after its caster falls.
        local survivor = assert(y3.unit.create_unit(hero.player, hero.unit:get_key(), ctx.point(-800, 650), 0))
        survivor:add_state('禁止普攻')
        survivor:add_state('禁止施法')
        c.register_hero({id=2, unit=survivor, player=hero.player})
        local shot = assert(c.cast(hero,second))
        local one_enemy, other_enemy = spawn(0,110,true), spawn(0,-110,true)
        hero.unit:set_hp(6)
        c.resolve('qa-two-a','melee',one_enemy,hero,6,150)
        c.resolve('qa-two-b','melee',other_enemy,hero,6,150)
        check('two_attackers_one_death',not hero.unit:is_alive() and hero.deaths==1)
        check('dead_caster_stops',not c.cast(hero))
        wait(32)
        check('old_shot_survives_caster',second.unit:get_hp()==20 and #c.projectiles()==0,'cast='..shot.id)
    end
    local function lifetime()
        phase('lifetime', true)
        place(hero,0,0)
        local target = spawn(850,0,true)
        assert(c.cast(hero,target))
        place(target,-5000,-3000)
        wait(100)
        check('expiry', #c.projectiles()==0 and target.unit:get_hp()==30)
        place(target,850,0)
        local shot = assert(c.cast(hero,target))
        local old_hero, old_target = hero, target
        phase('restart',true)
        place(hero,0,0)
        local fresh = spawn(850,0,true)
        local stale = c.resolve('qa-stale','spell',old_hero,fresh,10)
        wait(32)
        check('round_cleanup', not stale and #c.projectiles()==0 and fresh.unit:get_hp()==30
            and not old_target.unit:is_exist() and not old_hero.unit:is_exist(), 'old_cast='..shot.id)
    end
    local function contact_edge()
        phase('contact_edge',true)
        place(hero,0,0)
        local mob=assert(enemies.spawn(111,0,{fixture=true,kind='EN_001',pack_slot=1}))
        mob.unit:add_state('禁止移动')
        enemies.set_ai(true)
        local function gap() return dist(hero.unit:get_point(),mob.unit:get_point()) end
        wait(20)
        check('crawler_111cm_safe',math.abs(gap()-111)<0.05 and hero.unit:get_hp()==100,
            ('gap=%.9f hp=%.0f'):format(gap(),hero.unit:get_hp()))
        place(hero,1,0)
        wait(6) -- At least one AI pass, still inside its ten-tick windup.
        place(hero,0,0)
        wait(16)
        check('crawler_can_dodge_windup',math.abs(gap()-111)<0.05 and hero.unit:get_hp()==100,
            ('gap=%.9f hp=%.0f'):format(gap(),hero.unit:get_hp()))
        place(hero,1,0)
        for _=1,35 do
            if hero.unit:get_hp()<100 then break end
            wait(1)
        end
        check('crawler_110cm_hits',math.abs(gap()-110)<0.05 and hero.unit:get_hp()==94,
            ('gap=%.9f hp=%.0f'):format(gap(),hero.unit:get_hp()))
        wait(40)
        check('crawler_held_contact',hero.unit:get_hp()==88,('hp=%.0f'):format(hero.unit:get_hp()))
    end
    local function chase()
        phase('chase',true)
        local rock = ctx.layout.obstacles[1]
        place(hero,rock.x+rock.radius+150,rock.y)
        local mob = spawn(rock.x-rock.radius-150,rock.y,false)
        local applied, reason=c.resolve('qa-rock','melee',mob,hero,6,1000)
        check('blocks_across_rock',not applied and reason=='blocked' and hero.unit:get_hp()==100)
        enemies.set_ai(true)
        local min_radius, max_side = math.huge, 0
        local center=ctx.point(rock.x,rock.y)
        for i=1,300 do
            wait(1)
            local p=mob.unit:get_point()
            min_radius=math.min(min_radius,dist(p,center))
            max_side=math.max(max_side,math.abs(p:get_y()-rock.y))
            if i==24 then
                check('no_distant_damage',hero.unit:get_hp()==100)
                picture('chase')
            end
            if hero.unit:get_hp()<100 then break end
        end
        check('navigates_rock', min_radius>=rock.radius-35 and max_side>=rock.radius-45 and hero.unit:get_hp()==94,
            ('min_radius=%.1f side=%.1f radius=%.1f hp=%.0f'):format(min_radius,max_side,rock.radius,hero.unit:get_hp()))
        local at=hero.unit:get_point()
        local other=spawn(at:get_x(),at:get_y()+110,false)
        wait(65)
        check('two_melee_timers', hero.unit:get_hp()<=76 and hero.unit:get_hp()>0,'hp='..hero.unit:get_hp())
        c.remove(other,'qa-end-pair')
        c.set_autocast(true)
        ctx.set_local_key('W',true,'injected')
        local initial = hero.unit:get_point()
        wait(27)
        picture('moving_cast')
        wait(46)
        ctx.set_local_key('W',false,'injected')
        check('moving_engagement',dist(initial,hero.unit:get_point())>400 and mob.deaths==1,
            ('displacement=%.1f alive=%d'):format(dist(initial,hero.unit:get_point()),#c.enemies()))
        wait(2)
    end
    local function kite_rock()
        phase('kite_rock',true)
        local rock=ctx.layout.obstacles[1]
        local center=ctx.point(rock.x,rock.y)
        local start_x=rock.x-rock.radius-230
        place(hero,start_x,rock.y)
        local mob=spawn(start_x-200,rock.y,false)
        local start_enemy=mob.unit:get_point()
        local goal=ctx.point(rock.x+rock.radius+220,rock.y)
        enemies.set_ai(true)
        hero.unit:move_to_pos(goal)
        local lateral, min_radius, separation=0,math.huge,0
        for i=1,220 do
            wait(1)
            local here=hero.unit:get_point()
            lateral=math.max(lateral,math.abs(here:get_y()-rock.y))
            min_radius=math.min(min_radius,dist(here,center))
            separation=math.max(separation,dist(here,mob.unit:get_point()))
            if i==65 then picture('kite_rock') end
            if dist(here,goal)<75 then break end
        end
        local remaining=dist(hero.unit:get_point(),goal)
        check('kites_rock',remaining<75 and min_radius>=rock.radius-35 and lateral>=rock.radius*0.80 and
            dist(start_enemy,mob.unit:get_point())>350 and separation>260,
            ('remaining=%.1f lateral=%.1f nearest_rock=%.1f gap=%.1f pursuit=%.1f'):format(
                remaining,lateral,min_radius,separation,dist(start_enemy,mob.unit:get_point())))
    end
    local function spawning()
        phase('spawn_director',true)
        local rock, bounds=ctx.layout.obstacles[1], ctx.layout.bounds
        place(hero,0,0)
        local walkable=0
        for _, point in ipairs(ctx.layout.enemy_spawn_points) do
            local ok,why=enemies.valid(point.x,point.y)
            if ok then walkable=walkable+1 end
            ctx.record('SPAWN_POINT_CHECK',('id=%s x=%d y=%d valid=%d reason=%s'):format(
                point.id,point.x,point.y,ok and 1 or 0,why))
        end
        check('candidate_paths',walkable==#ctx.layout.enemy_spawn_points and walkable>0,
            ('walkable=%d total=%d'):format(walkable,#ctx.layout.enemy_spawn_points))
        place(hero,1700,0)
        for _, case in ipairs({
            {'wall',bounds.max_x+400,0}, {'rock',rock.x,rock.y},
            {'safe_zone',0,0}, {'near_player',1700,0},
        }) do
            local ok, why=enemies.valid(case[2],case[3])
            check('reject_'..case[1],not ok and why==case[1], 'reason='..tostring(why))
        end
        enemies.set_spawning(true)
        local cap=enemies.cap()
        local peak, previous, last_added = 0,0,nil
        for _=1,450 do
            wait(1)
            local count=#c.enemies()
            peak=math.max(peak,count)
            if count>previous then last_added=ctx.tick() end
            previous=count
            if count==cap then break end
        end
        check('reaches_cap', peak==cap and cap>1, ('peak=%d cap=%d'):format(peak,cap))
        assert(last_added and #c.enemies()==cap, 'no capped population')
        wait(85)
        check('holds_cap',#c.enemies()==cap)
        local before=#c.enemies()
        c.remove(c.enemies()[1], 'qa-slot')
        local freed=ctx.tick()
        local regained
        for _=1,80 do
            wait(1)
            if #c.enemies()==cap then regained=ctx.tick(); break end
        end
        check('refill_on_schedule',regained and regained-freed>1 and (regained-last_added)%40==0
            and #c.enemies()==before, ('freed=%d last=%d next=%d cap=%d'):format(freed,last_added,regained or -1,cap))
        picture('spawn_points')
    end
    local function regular_opening()
        phase('normal_opening',true)
        enemies.set_ai(true)
        enemies.set_spawning(true)
        c.set_autocast(true)
        wait(140)
        check('normal_opening',#c.enemies()>0 and hero.unit:is_alive(),'alive='..#c.enemies())
        picture('opening')
    end
    local suite = coroutine.create(function()
        local geometry=require 'mifa_geometry_check'
        local method=geometry.preflight{hero=assert(ctx.combat.hero(1)),wait=wait,record=ctx.record}
        targeting()
        damage()
        lifetime()
        contact_edge()
        chase()
        kite_rock()
        spawning()
        regular_opening()
        phase('geometry',true)
        geometry.run{combat=c,enemies=enemies,growth=ctx.growth,hero=hero,method=method,
            point=ctx.point,wait=wait,check=check,record=ctx.record,picture=picture}
    end)
    local timer
    timer = y3.timer.loop(0.05,function()
        local ok, err = coroutine.resume(suite)
        if not ok then
            failures = failures + 1
            ctx.record('COMBAT_ERROR','detail='..tostring(err):gsub('%s','_'))
        end
        if not ok or coroutine.status(suite)=='dead' then
            timer:remove()
            ctx.record('COMBAT_END',('cases=%d failures=%d'):format(cases,failures))
            y3.timer.wait(1.0,function() GameAPI.lobby_exit_game(y3.player.get_by_id(1).handle) end)
        end
    end)
end

return Check
