-- Ten ordinary expedition settlements on a fresh, run-specific native account.
local Check={}
local timer_kinds={'timer','ctimer','ltimer'}

function Check.watch(ctx,training,prefix)
    local particles,units={},{}
    local timer_round=setmetatable({}, {__mode='k'})
    local original,stale={},0
    local function replace(api,name,wrap)
        local fn=api[name]
        if not fn then return end
        original[#original+1]={api,name,fn}
        api[name]=wrap(fn)
    end
    replace(y3.unit,'create_unit',function(create)
        return function(...)
            local unit=create(...)
            if unit then units[unit]=ctx.round() end
            return unit
        end
    end)
    replace(y3.particle,'create',function(create)
        return function(...)
            local effect=create(...)
            local handle=effect and effect:get_handle()
            if handle then particles[handle]=ctx.round() end
            return effect
        end
    end)
    for _,kind in ipairs(timer_kinds) do
        for _,name in ipairs({'wait','wait_frame','loop','loop_frame','count_loop','count_loop_frame','loop_count','loop_count_frame'}) do
            replace(y3[kind],name,function(create)
                return function(...)
                    local round=training.phase()=='battle' and ctx.round()
                    local timer=create(...)
                    if round and timer and not timer_round[timer] then
                        timer_round[timer]=round
                        local callback=timer.on_timer
                        timer.on_timer=function(...)
                            if ctx.round()~=round then
                                stale=stale+1
                                ctx.record((prefix or 'RESTART_TEN')..'_STALE_CALLBACK',('kind=%s id=%d born=%d'):format(kind,timer.id,round))
                            end
                            return callback(...)
                        end
                    end
                    return timer
                end
            end)
        end
    end
    local function live(objects,exists)
        local total,old=0,0
        for object,round in pairs(objects) do
            if exists(object) then
                total=total+1
                if round<ctx.round() then old=old+1 end
            else
                objects[object]=nil
            end
        end
        return total,old
    end
    local function measure()
        local s={old_timers=0,round_timers=0,stale_callbacks=stale}
        s.particles,s.old_particles=live(particles,function(h) return GameAPI.sfx_is_exist(h) end)
        s.tracked_units,s.old_units=live(units,function(u) return u:is_exist() end)
        for _,kind in ipairs(timer_kinds) do
            local ids={}
            for timer in y3[kind].pairs() do
                local valid
                if kind=='timer' then valid=not timer:is_removed() and timer:is_running()
                else valid=not timer.removed end
                if valid then
                    ids[#ids+1]=timer.id
                    local born=timer_round[timer]
                    if born and born<ctx.round() then s.old_timers=s.old_timers+1 end
                    if born==ctx.round() then s.round_timers=s.round_timers+1 end
                end
            end
            table.sort(ids)
            s[kind..'s']=#ids
            s[kind..'_ids']=#ids==0 and '-' or table.concat(ids,',')
        end
        return s
    end
    local function retained()
        local function size(t)
            local n=0
            for _ in pairs(t) do n=n+1 end
            return n
        end
        return size(units),size(particles),size(timer_round)
    end
    return {measure=measure,retained=retained,restore=function()
        for _,saved in ipairs(original) do saved[1][saved[2]]=saved[3] end
    end}
end

local function capture(ctx,label)
    if arg.lua_mifa_capture=='yes' then
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures','restart10_'..ctx.run..'_'..label,1280,720)
    end
end

local function sample(ctx,stage)
    local s=ctx.restart_watch.measure()
    local hero=ctx.hero(1)
    local profile=ctx.account.snapshot(1).profile
    s.stage,s.match=stage,ctx.training.state(1).match_id
    s.unit=hero and hero:is_exist() and hero:get_id() or 0
    s.heroes,s.enemies=#ctx.combat.heroes(),#ctx.combat.enemies()
    s.shots,s.bursts=#ctx.combat.projectiles(),ctx.combat.pending_bursts()
    s.orbs,s.choice=#ctx.growth.orbs(),ctx.choice_view.inspect().visible and 1 or 0
    s.warnings,s.bolts=ctx.enemies.ranged_counts()
    s.areas,s.area_fx=#ctx.area.instances(),ctx.area.fx_count()
    s.balance,s.revision=profile.balance,profile.revision
    local feedback=ctx.feedback.inspect()
    s.audio,s.loops,s.demands=feedback.active,feedback.loops,feedback.demands
    local fields={}
    for _,key in ipairs({'stage','match','unit','heroes','enemies','shots','orbs','warnings','bolts','areas','area_fx',
        'bursts','choice','particles','old_particles','tracked_units','old_units','timers','ctimers','ltimers','timer_ids',
        'ctimer_ids','ltimer_ids','old_timers','round_timers','stale_callbacks','audio','loops','demands','balance','revision'}) do
        fields[#fields+1]=key..'='..tostring(s[key])
    end
    ctx.record('RESTART_TEN_SAMPLE',table.concat(fields,' '))
    return s
end

local function clean(s)
    return s.enemies+s.shots+s.orbs+s.warnings+s.bolts+s.areas+s.area_fx+s.bursts+s.choice==0
        and s.old_timers+s.stale_callbacks+s.old_particles+s.old_units==0
end

local function fixture(ctx,hero,dx,dy)
    local p=hero.unit:get_point()
    local x,y=p:get_x()+dx,p:get_y()+dy
    for _,xy in ipairs({{x,y},{720,0},{500,-380},{-440,190},{100,-600},{550,480}}) do
        local mob=ctx.enemies.spawn(xy[1],xy[2],{kind='EN_001',fixture=true,stationary=true,hp=100})
        if mob then
            mob.unit:set_point(ctx.point(x,y),false)
            return mob
        end
    end
    error('no navigable melee fixture spawn')
end

function Check.start(ctx)
    require('mifa_native_scenario').start(ctx,'RESTART_TEN',240,function(wait,await,check,owners)
        local function state() return ctx.training.state(1) end
        local function account() return ctx.account.snapshot(1) end
        local function click(action)
            owners('click_'..action,function() return ctx.round_view.test_native_click(action) end)
        end
        wait(100)
        for round=1,11 do
            await(function() return ctx.round()==round and state().can_start and account().status=='ready' end,160,'prepare/account reload')
            wait(14)
            local prep=sample(ctx,'prepare')
            local last=account().profile.last
            check('prepare_after_reload',state().expedition and #ctx.roster()==1 and ctx.tick()==0 and clean(prep)
                and prep.heroes==1 and prep.tracked_units==1 and prep.unit>0 and prep.balance==(round-1)*40
                and prep.revision==round-1 and (round==1 and not last or last and last.match_id==ctx.run..'.r'..(round-1)))
            click('start')
            await(function() return state().phase=='battle' and ctx.tick()>=14 end,100,'expedition battle clock')
            local battle=sample(ctx,'battle')
            local hero=assert(ctx.combat.hero(1))
            check('next_battle_live',battle.heroes==1 and battle.unit==prep.unit and hero.unit:is_alive()
                and battle.old_units+battle.old_particles+battle.old_timers+battle.stale_callbacks==0)
            if round==11 then
                capture(ctx,'battle11')
                wait(10)
                check('eleventh_battle_advances',state().phase=='battle' and ctx.tick()>14 and account().profile.balance==400)
                break
            end
            local mob=fixture(ctx,hero,80,0)
            local distant=fixture(ctx,hero,0,850)
            local shot=assert(ctx.combat.cast(hero,distant),'could not arm a real projectile')
            local armed=sample(ctx,'armed')
            check('live_cleanup_objects',armed.enemies>=1 and armed.shots>=1 and armed.particles>=1 and shot.effect~=nil)
            assert(ctx.combat.melee(mob,hero,200,260),'production melee rejected')
            await(function() return state().phase=='result' and state().save_status=='saved' end,170,'normal saved defeat')
            wait(8)
            local result=sample(ctx,'result')
            local payload=state().result
            local receipt=account().profile.last
            check('defeat_settled',payload.outcome=='loss' and payload.reason=='all_down' and payload.reward==40
                and receipt.match_id==result.match and receipt.base==40 and receipt.bonus==0 and receipt.total==40
                and result.balance==prep.balance+40 and result.revision==prep.revision+1)
            if round==1 or round==10 then capture(ctx,'result'..round) end
            local ok,status=ctx.account.settle(1,payload)
            local replay=account().profile
            ctx.record('RESTART_TEN_REWARD',('match=%s before=%d after=%d replay=%d revision=%d replay_revision=%d status=%s')
                :format(result.match,prep.balance,result.balance,replay.balance,result.revision,replay.revision,status))
            check('settlement_replay_idempotent',ok and status=='already_present' and replay.balance==result.balance and replay.revision==result.revision)
            local frozen=ctx.tick()
            wait(50)
            local quiet=sample(ctx,'quiet')
            check('terminal_cleanup',ctx.tick()==frozen and clean(quiet) and quiet.heroes==0 and quiet.tracked_units==0
                and quiet.particles==0 and quiet.round_timers==0 and quiet.loops==0 and quiet.demands==0
                and not shot.resolved and shot.cancel_reason=='round_ended' and shot.effect==nil
                and not hero.unit:is_exist() and not mob.unit:is_exist() and not distant.unit:is_exist())
            click('return')
        end
    end)
    return function(kind)
        if kind=='RESTART_TEN_END' then ctx.restart_watch.restore() end
    end
end

return Check
