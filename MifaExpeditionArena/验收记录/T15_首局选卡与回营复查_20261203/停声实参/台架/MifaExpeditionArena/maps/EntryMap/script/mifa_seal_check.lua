-- Three independent event activations on the normal Y3 battle clock.
local Check={}
function Check.start(ctx)
    local seals,view=ctx.seal,ctx.seal_view
    local combat,enemies,growth=ctx.combat,ctx.enemies,ctx.growth
    local tests,errors,rejected=0,0,{}
    local function wait(n) for _=1,n do coroutine.yield() end end
    local function await(f,limit,msg)
        for _=1,limit do if f() then return end;wait(1) end
        assert(f(),msg)
    end
    local function check(name,ok,detail)
        tests=tests+1
        ctx.record('SEAL_CASE',('name=%s pass=%d %s'):format(name,ok and 1 or 0,detail or ''))
        assert(ok,name)
    end
    local function capture(name)
        if arg.lua_mifa_capture=='yes' then
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures','seal_'..ctx.run..'_'..name,1600,900)
        end
    end
    local function native(action)
        wait(3)
        assert(ctx.round_view.test_native_click(action),'missing '..action..' button')
    end
    local function state() return ctx.training.state(1) end
    local function invalid(reason)
        local layout=ctx.layout
        if reason=='rock' then return {id='probe_rock',x=layout.obstacles[1].x,y=layout.obstacles[1].y} end
        if reason=='passage' then
            local cross=layout.roads[1][1]
            return {id='probe_passage',x=cross[1],y=cross[2]}
        end
        local b=layout.bounds
        -- Pick a cut-back corner inside the former bounding rectangle.
        for x=b.min_x+150,b.max_x-150,100 do
            for y=b.min_y+150,b.max_y-150,100 do
                if not layout.contains(x,y,0) then return {id='probe_boundary',x=x,y=y} end
            end
        end
        error('no irregular corner fixture')
    end
    local function mob(kind,x,y,hp)
        for _,p in ipairs({{x,y},{500,-380},{-440,190},{100,-600},{550,480}}) do
            local a=enemies.spawn(p[1],p[2],{kind=kind,hp=hp,fixture=true,stationary=true})
            if a then a.unit:set_point(ctx.point(x,y),false); return a end
        end
        error('no valid native mob fixture')
    end
    local function begin(round,reason)
        await(function() return state().phase=='prepare' and state().round==round end,150,'prepare')
        check('prepare_clean_'..round,not view.inspect().visible and not next(seals.state().targets))
        seals.test_candidates({invalid(reason)})
        native('start')
        await(function() return state().phase=='battle' end,80,'start')
        enemies.set_spawning(false);enemies.set_ai(false);combat.set_autocast(false)
        await(function() return ctx.tick()==399 end,420,'tick 399')
        check('before_activation_'..round,seals.state().phase=='waiting' and not view.inspect().visible)
        wait(1)
        local s=seals.state()
        local h=combat.hero(1)
        local ids={}
        for _,m in ipairs(s.targets) do
            local u=m.actor.unit
            local p=u:get_point()
            local spawn=ctx.layout.regions.spawn
            local model,hp,unit=u:get_model(),u:get_hp(),u:get_id()
            local reachable=h.unit:can_walk_to(ctx.point(spawn.x,spawn.y),p)
            check('native_site_'..round..'_'..m.slot,m.actor.kind=='OB_009' and m.actor.team=='objective'
                and model==100065 and hp==30 and not ids[unit]
                and math.abs(p:get_x()-m.x)<3 and math.abs(p:get_y()-m.y)<3
                and ctx.layout.contains(m.x,m.y,135) and reachable,
                ('site=%s unit=%d model=%d hp=%.0f x=%.1f y=%.1f reachable=%d')
                    :format(m.site,unit,model,hp,p:get_x(),p:get_y(),reachable and 1 or 0))
            ids[unit]=true
        end
        check('three_at_20s_'..round,ctx.tick()==400 and s.phase=='active' and s.remaining==3 and #s.targets==3
            and view.inspect().markers==3 and view.inspect().seconds==90 and #combat.enemies()==0,
            ('markers=%d seconds=%d remaining=%d enemies=%d'):format(view.inspect().markers,view.inspect().seconds,s.remaining,#combat.enemies()))
        check('reject_'..reason,rejected[reason]==round,'round='..round)
        return h
    end
    local function approach(h,m)
        h.unit:stop()
        h.unit:set_point(ctx.point(m.x-108,m.y),false)
    end
    local function frame(h,m,label,settle)
        h.unit:stop()
        h.unit:set_point(ctx.point(m.x+150,m.y-380),false)
        wait(settle)
        capture(label)
        wait(4)
    end
    local function destroy(h,m)
        local actor=m.actor
        approach(h,m)
        for i=1,3 do
            local shot=assert(combat.cast(h),'no automatic seal target')
            assert(shot.target==actor,'seal is not nearest target')
            await(function() return shot.resolved end,16,'seal contact')
            if i<3 then assert(actor.unit:get_hp()==30-10*i,'seal HP mismatch') end
        end
        check('destroy_'..ctx.round()..'_'..m.slot,actor.death_recorded and not actor.unit:is_exist() and not m.actor)
    end
    local function contested(h,m)
        local actor=m.actor
        local p=ctx.point(m.x+84,m.y)
        local u=assert(y3.unit.create_unit(h.player,h.unit:get_key(),p,0))
        u:set_point(p,false)
        u:add_state('禁止普攻');u:add_state('禁止施法')
        local mate=combat.register_hero({id=2,player=h.player,unit=u})
        h.unit:set_point(ctx.point(m.x-84,m.y),false)
        local hp,left=actor.unit:get_hp(),seals.state().remaining
        -- Commit P2 first so the receipt must name the actual lethal cast.
        local first,second=assert(combat.cast(mate)),assert(combat.cast(h))
        assert(first.target==actor and second.target==actor and first.damage>=hp and second.damage>=hp)
        ctx.record('SEAL_CONTEST',('slot=%d actor=%d hp=%.0f left=%d first=%s second=%s unit1=%d unit2=%d')
            :format(m.slot,actor.id,hp,left,first.key,second.key,h.unit:get_id(),u:get_id()))
        wait(1)
        check('two_roles_one_break',first.resolved and second.cancel_reason=='target_dead' and actor.deaths==1
            and first.source==mate and second.source==h and u~=h.unit and h.unit:get_id()~=u:get_id()
            and seals.state().remaining==left-1 and not m.actor and not actor.unit:is_exist())
        combat.remove(mate,'fixture')
    end
    local function exit_battle(h)
        local p=h.unit:get_point()
        local a=mob('EN_001',p:get_x()+100,p:get_y(),30)
        assert(combat.melee(a,h,200,1600),'defeat fixture')
        await(function() return state().phase=='result' and state().can_return end,150,'result')
        check('terminal_clean_'..ctx.round(),not view.inspect().visible and not next(seals.state().targets))
        native('return')
    end
    local function success()
        local h=begin(1,'rock')
        local s=seals.state()
        local first=s.targets[1]
        -- Frame the two east-side statues at once, separate from the hero.
        local east=s.targets[2]
        h.unit:stop()
        h.unit:set_point(ctx.point(east.x+150,east.y-380),false)
        wait(16)
        capture('active')
        -- The native capture is deferred to its next rendered frame.
        wait(4)
        check('intact_art',first.appearance=='intact' and first.actor.unit:get_model()==100065)
        frame(h,first,'intact',12)
        approach(h,first);wait(2)
        local why=mob('EN_001',first.x-200,first.y,30)
        check('enemy_hit_rejected',not combat.melee(why,first.actor,300,1500) and first.actor.unit:get_hp()==30)
        combat.remove(why,'fixture')
        for _,kind in ipairs({'EN_001','EN_005'}) do
            local pos=h.unit:get_point()
            mob(kind,pos:get_x(),pos:get_y(),10).unit:kill_by(h.unit)
        end
        await(growth.paused,16,'choose pause')
        local t=ctx.tick()
        local prior,clock=view.inspect().seconds,growth.choice_state(1).clock
        wait(27)
        local elapsed=growth.choice_state(1).clock-clock
        check('event_frozen_for_choice',ctx.tick()==t and elapsed==27 and view.inspect().seconds==prior and seals.state().remaining==3,
            ('control_ticks=%d seconds=%d remaining=%d'):format(elapsed,view.inspect().seconds,seals.state().remaining))
        assert(ctx.choice_view.test_native_click(1))
        await(function() return not growth.paused() end,60,'choice resume')
        -- Use the actual upgraded damage for all three shots below.
        local before=growth.state().total
        for _,m in ipairs(s.targets) do
            local a=m.actor
            approach(h,m)
            for i=1,2 do
                local shot=assert(combat.cast(h));assert(shot.target==a)
                await(function() return shot.resolved end,15,'upgraded hit')
                if i==1 then
                    check('damage_'..m.slot,a.unit:get_hp()==19 and m.hp==19)
                    if m.slot==1 then
                        check('damaged_art',m.appearance=='damaged' and a.unit:get_name():find('受损',1,true))
                        frame(h,m,'damaged',8)
                        approach(h,m)
                    end
                end
            end
            if m.slot==1 then
                contested(h,m)
                check('destroyed_art',m.appearance=='destroyed' and not a.unit:is_exist() and view.inspect().markers==2)
                frame(h,m,'destroyed',4)
            else
                if m.slot==3 then
                    await(function() return ctx.tick()==seals.state().deadline-1 end,1810,'deadline minus one')
                    h.unit:set_point(ctx.point(m.x-84,m.y),false)
                    check('last_alive_before_deadline',a.unit:is_alive() and a.unit:get_hp()==8
                        and seals.state().phase=='active' and seals.state().remaining==1)
                end
                local shot=assert(combat.cast(h));assert(shot.target==a)
                await(function() return shot.resolved end,16,'finishing contact')
                if m.slot==3 then
                    check('last_hit_wins_deadline',ctx.tick()==2200 and seals.state().ended==ctx.tick()
                        and seals.state().phase=='success' and view.inspect().markers==0 and state().phase=='battle')
                end
            end
            check('broken_'..m.slot,not a.unit:is_exist() and a.deaths==1)
        end
        check('three_broken_success',seals.state().phase=='success' and seals.state().remaining==0
            and view.inspect().markers==0 and #growth.orbs()==0 and growth.state().total==before)
        if growth.paused() then
            await(function() return ctx.choice_view.inspect().visible end,20,'seal reward view')
            local buttons=ctx.choice_view.inspect().buttons
            check('seal_reward_single_confirmation',#buttons==1 and buttons[1].id=='AU_007')
            -- A newly created native button receives its touch listener on a render frame.
            wait(4)
            assert(ctx.choice_view.test_native_click(1),'seal reward confirmation')
            await(function() return not growth.paused() end,60,'seal reward resume')
        end
        exit_battle(h)
    end
    local function interrupted()
        local h=begin(2,'boundary')
        local keep={}
        for _,m in ipairs(seals.state().targets) do keep[#keep+1]=m.actor.unit end
        exit_battle(h)
        check('interrupted_objects_removed',not keep[1]:is_exist() and not keep[2]:is_exist() and not keep[3]:is_exist())
    end
    local function timeout()
        local h=begin(3,'passage')
        local s=seals.state()
        local last=s.targets[3].actor.unit
        destroy(h,s.targets[1]);destroy(h,s.targets[2])
        await(function() return ctx.tick()==2199 end,1810,'tick 2199')
        check('one_left_before_timeout',seals.state().remaining==1 and view.inspect().markers==1 and last:is_exist())
        local m=s.targets[3]
        h.unit:set_point(ctx.point(m.x-150,m.y),false)
        local late=assert(combat.cast(h));assert(late.target==m.actor)
        wait(1)
        check('timeout_at_110s',ctx.tick()==2200 and seals.state().phase=='timeout' and view.inspect().visible
            and view.inspect().markers==0 and not last:is_exist() and state().phase=='battle')
        wait(1)
        check('late_spell_cannot_reopen',late.cancel_reason=='target_dead' and not late.resolved and seals.state().phase=='timeout'
            and seals.state().ended==2200 and seals.state().remaining==1 and state().phase=='battle')
        wait(3);capture('timeout')
        exit_battle(h)
        await(function() return state().phase=='prepare' and state().round==4 end,120,'final prepare')
        check('restart_ready',not view.inspect().visible and not next(seals.state().targets))
    end
    local run=coroutine.create(function() success();interrupted();timeout() end)
    local timer
    timer=y3.timer.loop(.05,function()
        local ok,err=coroutine.resume(run)
        if not ok then errors=1;ctx.record('SEAL_CHECK_ERROR','detail='..tostring(err):gsub('%s','_')) end
        if not ok or coroutine.status(run)=='dead' then
            timer:remove()
            ctx.record('SEAL_CHECK_END',('cases=%d failures=%d'):format(tests,errors))
            y3.timer.wait(2,function() y3.player.get_by_id(1):exit_game() end)
        end
    end)
    return function(kind,detail,round)
        if kind=='SEAL_REJECT' then
            local site,why=detail:match('site=probe_(%w+).-reason=(%w+)')
            if site and site==why then rejected[why]=round end
        end
    end
end
return Check
