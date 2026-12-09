-- Two real peers, one interrupted by the external supervisor after both local
-- panels reach the same waiting state. All subsequent assertions run on P1.
local Check={}
local Account=require 'mifa_account'

function Check.storage(run,record)
    local armed=false
    local key=Account.key('T'..run)
    local native=Account.native
    local backend={read=native.read,upload=native.upload,training=native.training}
    function backend.write(player,name,value)
        if armed and player:get_id()==1 and name==key then
            armed=false
            record('FAULT_WRITE_REJECTED',('seat=1 key=%s'):format(key))
            error('fixture_account_write_failed',0)
        end
        return native.write(player,name,value)
    end
    return backend,function() armed=true end
end

local function prepare_level(ctx)
    local p=ctx.hero(1):get_point()
    local xp=ctx.growth.state()
    for _=1,math.ceil((xp.threshold-xp.xp)/6) do
        local mob=assert(ctx.enemies.spawn(p:get_x(),p:get_y(),{kind='EN_005',fixture=true,stationary=true}))
        mob.unit:set_point(p,false)
        mob.unit:kill_by(ctx.hero(1))
    end
end

local function finish_seals(ctx,await)
    -- Only the opening/deadline are shortened. Use the real native objectives,
    -- projectiles, deaths, completion callback and reward batch.
    ctx.seal.test_window(ctx.tick()+3,ctx.tick()+500)
    await(function() return ctx.seal.state().phase=='active' end,20,'seal_open')
    local hero=ctx.combat.hero(1)
    for _,mark in ipairs(ctx.seal.state().targets) do
        local actor=assert(mark.actor)
        hero.unit:stop()
        hero.unit:set_point(ctx.point(mark.x-108,mark.y),false)
        for _=1,8 do
            if actor.death_recorded then break end
            local shot=assert(ctx.combat.cast(hero,actor),'objective_cast_rejected')
            await(function() return shot.resolved end,24,'objective_contact')
        end
        assert(actor.death_recorded,'seal_did_not_break')
    end
    assert(ctx.seal.state().phase=='success','event_did_not_succeed')
end

local function force_loss(ctx)
    local hero=ctx.combat.hero(1)
    local p=hero.unit:get_point()
    local mob
    for _,xy in ipairs({{p:get_x()+90,p:get_y()},{720,0},{500,-380},{-440,190},{100,-600},{550,480}}) do
        mob=ctx.enemies.spawn(xy[1],xy[2],{kind='EN_001',fixture=true,stationary=true})
        if mob then break end
    end
    assert(mob,'missing_melee_fixture')
    mob.unit:set_point(p,false)
    assert(ctx.combat.melee(mob,hero,200,260),'survivor_melee_rejected')
end

function Check.start(ctx)
    local suite=ctx.meta_test
    local paired=suite~='faultsave'
    local inspect_exit=not paired and arg.lua_mifa_exit_probe=='yes'
    local is_event=suite=='dropevent'
    local target_kind=is_event and 'event' or 'level'
    local expected=is_event and 100 or 40
    local stage,leave_reason,peer_timeout='setup',nil,nil
    local ready_to_end,requested_end,armed,reported=false,false,false,false
    local function stamp() return tostring(python.debug_ns_timestamp()) end
    local function state() return ctx.training.state(1) end
    local function profile() return ctx.account.snapshot(1).profile end
    local function capture(name)
        if arg.lua_mifa_capture=='yes' then
            y3.player.with_local(function(owner)
                local file=('%s_%s_p%d_%s'):format(suite,ctx.run,owner:get_id(),name)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',file,1280,720)
            end)
        end
    end
    local function result(ok,why)
        if reported then return end
        reported=true
        ctx.record('FAULT_END',('suite=%s failures=%d stage=%s reason=%s'):format(suite,ok and 0 or 1,stage,why))
    end
    y3.game:event('游戏-结束',function()
        ctx.record('FAULT_SESSION_END',('stage=%s ready=%d requested=%d counter_ns=%s')
            :format(stage,ready_to_end and 1 or 0,requested_end and 1 or 0,stamp()))
        if requested_end then result(ready_to_end,stage=='ending_after_timeout' and 'native_end_after_choice_timeout' or 'native_game_end')
        else result(armed,'native_room_ended') end
    end)
    local function interrupt_peer(wait,await,check,owners)
        if is_event then finish_seals(ctx,await) else prepare_level(ctx) end
        await(function() return ctx.growth.choice_state(1).kind==target_kind end,80,'waiting_batch')
        local offer=ctx.growth.choice_state(1)
        local batch,reward,option=offer.batch_id,offer.reward_id,assert(offer.choices[1]).id
        owners('native_cards_visible',function()
            local panel=ctx.choice_view.inspect()
            return panel.visible and panel.buttons[1] and panel.buttons[1].visible
        end)
        owners('native_p1_select',function(id) return id==2 or ctx.choice_view.test_native_click(1) end)
        await(function()
            local s=ctx.growth.choice_state(1)
            return s.submitted and #s.waiting==1 and s.waiting[1]==2
        end,80,'waiting_for_peer')
        local frozen=ctx.tick()
        stage='waiting_peer'
        capture('wait')
        wait(15)
        ctx.record('FAULT_PEER_ARMED',('suite=%s peer=2 kind=%s batch=%s frozen=%d p1_submitted=1 p2_waiting=1 counter_ns=%s')
            :format(suite,target_kind,batch,frozen,stamp()))
        armed=true
        -- Local wall-clock observations remain available if lockstep simulation stalls.
        -- Recording the native seat status never advances the scenario or awards a card.
        for _,seconds in ipairs({5,30,90}) do
            y3.ctimer.wait(seconds,function()
                if stage=='waiting_peer' and not reported then
                    ctx.record('FAULT_PEER_STATUS',('after=%d p1=%d p2=%d tick_now=%d paused=%d choice_ticks_left=%d counter_ns=%s')
                        :format(seconds,y3.player.get_by_id(1):get_state(),y3.player.get_by_id(2):get_state(),
                            ctx.tick(),ctx.growth.paused() and 1 or 0,ctx.growth.choice_state(1).remaining_ticks,stamp()))
                end
            end)
        end
        await(function()
            return (leave_reason or (peer_timeout and peer_timeout.batch==batch))
                and not ctx.growth.paused() and ctx.tick()>frozen
        end,2400,'missing_native_peer_loss_or_choice_timeout')
        local timed_out=peer_timeout and peer_timeout.batch==batch
        if timed_out then
            local peer_state=y3.player.get_by_id(2):get_state()
            local applied,replay,chosen=ctx.growth.submit(2,ctx.round(),batch,peer_timeout.reward,peer_timeout.option,'local_test')
            check('peer_timeout_replay',#ctx.growth.queue(2)==0 and applied and replay=='already_submitted'
                and chosen==peer_timeout.option,('batch=%s reward=%s option=%s status=%s p2_state=%d award_counter_ns=%s')
                :format(batch,peer_timeout.reward,peer_timeout.option,tostring(replay),peer_state,peer_timeout.counter))
        end
        local resolution=timed_out and 'production_choice_timeout' or leave_reason
        check('survivor_resumed',state().phase=='battle' and (timed_out or (ctx.combat.has_left(2) and not ctx.hero(2)
            and #ctx.growth.queue(2)==0)),('reason=%s frozen=%d resumed=%d'):format(resolution,frozen,ctx.tick()))
        local applied,replay,chosen=ctx.growth.submit(1,ctx.round(),batch,reward,option,'local_test')
        check('card_duplicate',applied and replay=='already_submitted' and chosen==option,
            ('batch=%s reward=%s option=%s status=%s'):format(batch,reward,option,tostring(replay)))
        return timed_out
    end
    require('mifa_native_scenario').start(ctx,'FAULT_PROBE',200,function(wait,await,check,owners)
        owners('native_seats_ready',function(id)
            local a=ctx.account.snapshot(id)
            return #ctx.roster()==ctx.expected_players and a and a.status=='ready'
                and a.profile.balance==0 and a.profile.revision==0 and ctx.round_view.inspect().visible
        end)
        owners('native_start',function(id) return id==2 or ctx.round_view.test_native_click('start') end)
        await(function() return state().phase=='battle' end,100,'battle_start')
        ctx.enemies.set_ai(false)
        ctx.enemies.set_spawning(false)
        ctx.combat.set_autocast(false)
        for _,mob in ipairs(ctx.combat.enemies()) do ctx.combat.remove(mob,'fault_fixture') end
        if paired and interrupt_peer(wait,await,check,owners) then
            stage='ending_after_timeout'
            ready_to_end=true
            return
        end
        stage='settling'
        ctx.fail_next_account_write()
        force_loss(ctx)
        await(function() return state().phase=='result' and state().save_status=='failed' end,180,'explicit_write_failure')
        local s=state()
        local button
        await(function()
            button=ctx.round_view.inspect().buttons.retry
            return button and button.visible and button.enabled
        end,45,'missing_retry_control')
        check('write_retry_visible',s.save_error=='write_failed' and s.attempt==1 and s.can_retry and not s.can_return
            and profile().balance==0 and profile().revision==0 and not ctx.training.state(2).result,
            ('error=%s attempt=%d balance=%d revision=%d'):format(s.save_error,s.attempt,profile().balance,profile().revision))
        capture('retry')
        wait(10)
        assert(ctx.round_view.test_native_click('retry'),'native_retry_click')
        await(function() return state().phase=='result' and state().save_status=='saved' and state().can_return end,180,'save_retry')
        s=state()
        local p=profile()
        check('settled_once',s.attempt==2 and p.balance==expected and p.revision==1 and s.result.reward==expected
            and p.last.match_id==s.match_id and p.last.total==expected,
            ('match=%s attempt=%d balance=%d revision=%d total=%d'):format(s.match_id,s.attempt,p.balance,p.revision,p.last.total))
        local ok,code=ctx.account.settle(1,s.result)
        check('settlement_replayed',ok and code=='already_present' and profile().balance==expected and profile().revision==1,
            ('match=%s status=%s balance=%d revision=%d'):format(s.match_id,tostring(code),profile().balance,profile().revision))
        capture('saved')
        wait(10)
        assert(ctx.round_view.test_native_click('return'),'native_result_return')
        await(function() return ctx.round()==2 and state().can_start end,120,'return_to_single_survivor')
        check('prepare_reload',#ctx.roster()==1 and ctx.roster()[1]==1 and not ctx.hero(2) and profile().balance==expected
            and profile().revision==1 and profile().last.match_id==s.match_id,
            ('roster=1 balance=%d revision=%d'):format(profile().balance,profile().revision))
        if inspect_exit then
            capture('camp')
            ctx.record('FAULT_EXIT_CAMP',('phase=%s balance=%d revision=%d visible=%d counter_ns=%s')
                :format(state().phase,profile().balance,profile().revision,ctx.round_view.inspect().visible and 1 or 0,stamp()))
            wait(12)
        end
        stage='ending_session'
        ready_to_end=true
    end,inspect_exit)
    return function(kind,detail)
        if kind=='CHOICE_APPLIED' and detail:match(' player=2 ') and detail:match(' origin=timeout ') then
            peer_timeout={batch=detail:match('batch=(%S+)'),reward=detail:match('reward=(%S+)'),
                option=detail:match('option=(%S+)'),counter=stamp()}
        elseif kind=='HERO_LEFT' and detail:match('player=2 ') then
            leave_reason=detail:match('reason=(native_[a-z]+)')
            if leave_reason then
                ctx.record('FAULT_NATIVE_LEAVE',('seat=2 reason=%s counter_ns=%s'):format(leave_reason,stamp()))
            end
        elseif kind=='FAULT_PROBE_END' then
            if not ready_to_end then result(false,'scenario_failed'); return end
            requested_end=true
            ctx.record('FAULT_SESSION_REQUEST',('api=exit_game seat=1 phase=%s stage=%s counter_ns=%s')
                :format(state().phase,stage,stamp()))
            y3.ctimer.wait(1,function()
                y3.player.with_local(function(owner)
                    if owner:get_id()==1 then
                        ctx.record('FAULT_EXIT_CALL',('api=exit_game seat=1 stage=%s counter_ns=%s'):format(stage,stamp()))
                        if inspect_exit then
                            for _,delay in ipairs({4,12}) do
                                y3.ctimer.wait(delay,function()
                                    ctx.record('FAULT_EXIT_MAP_ALIVE',('after=%d phase=%s counter_ns=%s')
                                        :format(delay,state().phase,stamp()))
                                    capture('after'..delay)
                                end)
                            end
                        end
                        owner:exit_game()
                        if inspect_exit then
                            ctx.record('FAULT_EXIT_API_RETURNED',('api=exit_game counter_ns=%s'):format(stamp()))
                        end
                    end
                end)
            end)
        end
    end
end

return Check
