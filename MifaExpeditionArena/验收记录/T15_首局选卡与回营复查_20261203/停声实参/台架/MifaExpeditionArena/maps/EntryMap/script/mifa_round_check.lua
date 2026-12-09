-- Exercise the playable flow through native buttons in a single Y3 client.
local Check = {}

function Check.start(ctx)
    local training, view = ctx.training, ctx.round_view
    local combat, enemies, growth = ctx.combat, ctx.enemies, ctx.growth
    local store = require 'mifa_training_save'
    local player = y3.player.get_by_id(1)
    local cases, failures = 0, 0
    local function state() return training.state(1) end
    local function wait(ticks)
        for _ = 1, ticks do coroutine.yield() end
    end
    local function await(predicate, limit, message)
        for _ = 1, limit do
            if predicate() then return end
            wait(1)
        end
        assert(predicate(), message)
    end
    local function check(name, ok, detail)
        cases = cases + 1
        ctx.record('ROUND_CASE', ('name=%s pass=%d %s'):format(name, ok and 1 or 0, detail or ''))
        assert(ok, name)
    end
    local function capture(name)
        if arg.lua_mifa_capture == 'yes' then
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures','round_'..ctx.run..'_'..name,1600,900)
        end
    end
    local function click(action)
        wait(3)
        local ok, path = view.test_native_click(action)
        assert(ok and path, 'missing native button '..action)
    end
    local function position(unit)
        local p = unit:get_point()
        return p:get_x(), p:get_y()
    end
    local function fixture(kind, x, y, hp)
        local opts = {kind=kind, fixture=true, stationary=true, hp=hp}
        for _,p in ipairs({{x,y},{500,-380},{-440,190},{100,-600},{550,480}}) do
            local a = enemies.spawn(p[1],p[2],opts)
            if a then
                a.unit:set_point(ctx.point(x,y),false)
                return a
            end
        end
        error('no navigable fixture spawn')
    end
    local function clean()
        local warns, bolts = enemies.ranged_counts()
        return #combat.enemies()==0 and #combat.projectiles()==0 and #growth.orbs()==0
            and not growth.paused() and not ctx.choice_view.inspect().visible and warns==0 and bolts==0
    end
    local function start(round)
        await(function() return state().phase=='prepare' and state().round==round end,45,'missing preparation')
        wait(5)
        local preview=ctx.hero(1)
        local ui=view.inspect()
        check('fresh_preparation',preview and preview:is_alive() and #ctx.roster()==1 and ctx.tick()==0
            and growth.state().level==1 and growth.state().xp==0 and clean()
            and ui.phase=='prepare' and ui.buttons.start.visible,'expected_round='..round)
        if round==1 then capture('prepare') end
        click('start')
        await(function() return state().phase=='battle' end,45,'native start did not open battle')
        local hero=assert(combat.hero(1))
        check('one_controlled_hero',hero.unit==ctx.hero(1) and hero.unit:is_alive() and #combat.heroes()==1
            and hero.deaths==0 and combat.spell_stats(hero).damage==10,'unit='..hero.unit:get_id())
        return hero
    end
    local function saved()
        return state().phase=='result' and state().save_status=='saved'
    end
    local function verify_receipt(s)
        local ok, receipt=store.read(player,s.match_id)
        local p=ok and store.decode(receipt)
        assert(p and p.ticks==s.result.ticks and p.reward==s.result.reward and p.outcome==s.result.outcome)
        local duplicate,status=store.submit(player,p)
        p.kills=p.kills+1
        local changed,why=store.submit(player,p)
        local again,actual=store.read(player,s.match_id)
        check('immutable_receipt',duplicate and status=='already_present' and not changed and why=='conflict'
            and again and actual==receipt,'match='..s.match_id)
    end
    local function ended(hero, outcome, round)
        await(saved,120,'no saved result')
        wait(4)
        local s, ui=state(),view.inspect()
        check('result_and_cleanup',s.result and s.result.outcome==outcome and clean()
            and not hero.unit:is_exist() and ui.phase=='result' and ui.buttons['return'].visible
            and ui.title==(outcome=='win' and '训练胜利' or '训练失败'),
            ('match=%s outcome=%s ticks=%d kills=%d level=%d reward=%d'):format(
                s.match_id,s.result.outcome,s.result.ticks,s.result.kills,s.result.level,s.result.reward))
        if round==1 or outcome=='win' then
            verify_receipt(s)
            capture(outcome=='win' and 'win' or 'defeat')
        end
        -- A previous round's packets must not be able to start or settle a new battle.
        local locked=ctx.tick()
        wait(8)
        check('terminal_quiet',ctx.tick()==locked and clean() and state().match_id==s.match_id)
        click('return')
        await(function() return state().phase=='prepare' and state().round==round+1 end,60,'return did not open preparation')
        if round==1 then
            assert(view.test_repeat(),'no previous return message')
            wait(8)
            check('stale_return_rejected',state().phase=='prepare' and state().round==round+1 and ctx.tick()==0)
        end
    end
    local function loss(round)
        local h=start(round)
        local x,y=position(h.unit)
        if round==1 then
            local dummy=fixture('EN_001',x+190,y,10)
            assert(combat.cast(h,dummy))
            await(function() return dummy.death_recorded end,15,'real spell kill missing')
        end
        local attacker=fixture('EN_001',x+80,y,100)
        local distant=fixture('EN_005',x,y+850,100)
        local shot=assert(combat.cast(h,distant))
        local fault=round==1 and 'write' or round==2 and 'upload' or nil
        if fault then training.test_fail_once(fault) end
        assert(combat.melee(attacker,h,200,260),'lethal melee rejected')
        if fault then
            await(function() return state().save_status=='failed' end,120,'injected save failure missing')
            wait(4)
            local s,ui=state(),view.inspect()
            local expected=fault=='write' and 'write_failed' or 'upload_failed'
            check('recoverable_save_failure',s.save_error==expected and ui.buttons.retry.visible
                and not ui.buttons['return'].visible,'fault='..fault..' status='..tostring(s.save_error))
            if round==1 then capture('failure') end
            click('retry')
        end
        ended(h,'loss',round)
        check('old_projectile_and_targets_gone',not shot.resolved and shot.cancel_reason=='round_ended'
            and shot.effect==nil and not attacker.unit:is_exist() and not distant.unit:is_exist())
    end
    local function choose()
        await(function() return ctx.choice_view.inspect().visible end,12,'choice panel missing')
        wait(4)
        assert(ctx.choice_view.test_native_click(1),'native choice click missing')
        await(function() return not growth.paused() end,36,'upgrade did not resume')
    end
    local function win()
        local h=start(11)
        local x,y=position(h.unit)
        -- Produce a real upgrade before measuring both clocks.
        for _,kind in ipairs({'EN_001','EN_005'}) do fixture(kind,x,y,10).unit:kill_by(h.unit) end
        await(growth.paused,12,'opening upgrade missing')
        local frozen=ctx.tick()
        local clock=growth.choice_state(1).clock
        wait(32)
        check('clock_frozen_for_choice',ctx.tick()==frozen and state().ticks==frozen
            and growth.choice_state(1).clock-clock==32 and view.inspect().clock_visible,
            ('battle_tick=%d control_elapsed=%d'):format(frozen,growth.choice_state(1).clock-clock))
        choose()
        local route={{-1150,870},{0,1350},{1250,900},{1440,0},{1020,-740},{0,-790},{-1130,-690}}
        local waypoint, pictured=1,false
        while ctx.tick()<2392 do
            assert(state().phase=='battle','lost on the timed route at '..ctx.tick())
            if growth.paused() then
                choose()
            elseif ctx.tick()%8==0 then
                local tx,ty=table.unpack(route[waypoint])
                x,y=position(h.unit)
                if (x-tx)^2+(y-ty)^2<140^2 then waypoint=waypoint%#route+1 end
                h.unit:move_to_pos(ctx.point(table.unpack(route[waypoint])))
                if not pictured and ctx.tick()>=400 then capture('battle'); pictured=true end
            end
            wait(1)
        end
        -- Arrange an XP threshold and an outstanding shot for the actual final battle tick.
        enemies.set_spawning(false); enemies.set_ai(false); combat.set_autocast(false)
        for _,mob in ipairs(combat.enemies()) do combat.remove(mob,'clock_fixture') end
        h.unit:stop(); h.unit:set_point(ctx.point(0,0),false)
        local far=fixture('EN_005',800,0,100)
        await(function() return ctx.tick()==2393 end,5,'missed final reward flight')
        local before=growth.state()
        for _=1,math.ceil((before.threshold-before.xp)/4) do
            fixture('EN_001',0,0,10).unit:kill_by(h.unit)
        end
        await(function() return ctx.tick()==2399 end,9,'missed end boundary')
        local shot=assert(combat.cast(h,far))
        ctx.record('ROUND_EDGE',('pending=%d prior_level=%d shards=%d'):format(#combat.projectiles(),before.level,#growth.orbs()))
        await(saved,125,'timed victory missing')
        local s=state()
        check('final_tick_priority',s.result.outcome=='win' and s.result.reason=='survived' and s.ticks==2400
            and s.result.level>before.level and not shot.resolved and shot.cancel_reason=='round_ended'
            and shot.effect==nil and not growth.paused() and clean())
        ended(h,'win',11)
        check('ready_after_ten_restarts',state().round==12 and ctx.hero(1):is_alive() and clean())
    end
    local runner=coroutine.create(function()
        for round=1,10 do loss(round) end
        win()
    end)
    local timer
    timer=y3.timer.loop(0.05,function()
        local ok,err=coroutine.resume(runner)
        if not ok then failures=1; ctx.record('ROUND_ERROR','detail='..tostring(err):gsub('%s','_')) end
        if not ok or coroutine.status(runner)=='dead' then
            timer:remove()
            ctx.record('ROUND_END',('cases=%d failures=%d'):format(cases,failures))
            y3.timer.wait(2,function() y3.player.get_by_id(1):exit_game() end)
        end
    end)
end

return Check
