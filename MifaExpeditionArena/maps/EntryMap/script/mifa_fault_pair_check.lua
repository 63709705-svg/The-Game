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

local function force_loss(ctx,seat)
    local hero=ctx.combat.hero(seat or 1)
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
    if arg.lua_mifa_peer_loss=='lateack' or arg.lua_mifa_peer_loss=='lateackretry' then
        assert(suite=='dropchoice' and ctx.expected_players==2)
        return require('mifa_late_save_ack_check').start(ctx,function()
            force_loss(ctx,1)
            force_loss(ctx,2)
        end)
    end
    local paired=suite~='faultsave'
    local peer_loss=paired and arg.lua_mifa_peer_loss
    if peer_loss then assert(peer_loss=='transport' or peer_loss=='native','unknown peer loss probe') end
    local inspect_exit=not paired and arg.lua_mifa_exit_probe=='yes'
    local is_event=suite=='dropevent'
    local target_kind=is_event and 'event' or 'level'
    local expected=is_event and 100 or 40
    local stage,leave_reason,peer_timeout='setup',nil,nil
    local ready_to_end,requested_end,armed,reported=false,false,false,false
    local function stamp() return tostring(python.debug_ns_timestamp()) end
    local function peer_present() return ctx.hero(2)~=nil and y3.player.get_by_id(2):is_alive() end
    local function host_probe(probe)
        local accepted=true
        y3.player.with_local(function(p)
            if p:get_id()==1 then accepted=probe() end
        end)
        return accepted
    end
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
        else result(armed and not peer_loss,'native_room_ended') end
    end)
    if peer_loss then
        local function listen(name,category)
            y3.game:event(name,function(_,data)
                if data.player:get_id()==2 then
                    ctx.record('FAULT_ENGINE_SEAT',('seat=2 callback=%s state=%d stage=%s counter_ns=%s')
                        :format(category,data.player:get_state(),stage,stamp()))
                end
            end)
        end
        listen('玩家-离开游戏','native_leave')
        listen('玩家-掉线','native_disconnect')
    end
    local function interrupt_peer(wait,await,check,owners)
        if is_event then finish_seals(ctx,await) else prepare_level(ctx) end
        await(function() return ctx.growth.choice_state(1).kind==target_kind end,80,'waiting_batch')
        local offer=ctx.growth.choice_state(1)
        local batch,reward,option=offer.batch_id,offer.reward_id,assert(offer.choices[1]).id
        local original_rank=ctx.combat.hero(1).build[option] or 0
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
        local seal_fact
        if peer_loss then
            assert(ctx.combat.hero(1).build[option]==original_rank+1,'missing initial card award')
            local ok,code=ctx.growth.submit(1,ctx.round(),batch,reward,option,'local_test',offer.revision)
            check('card_before_interruption',ok and code=='already_submitted' and ctx.combat.hero(1).build[option]==original_rank+1,
                ('reward=%s option=%s rank=%d status=%s'):format(reward,option,original_rank+1,tostring(code)))
            if is_event then
                local seal=ctx.seal.state()
                assert(seal.phase=='success' and seal.remaining==0)
                seal_fact={event='EV_002',round=ctx.round(),tick=seal.ended}
                ctx.growth.on_seal_success(seal_fact)
                check('seal_before_interruption',#ctx.growth.queue(1)==0 and #ctx.growth.queue(2)==1
                    and ctx.growth.choice_state(1).batch_id==batch,('batch=%s fact_tick=%d'):format(batch,seal.ended))
            end
        end
        ctx.record('FAULT_PEER_ARMED',('suite=%s peer=2 kind=%s batch=%s frozen=%d p1_submitted=1 p2_waiting=1 counter_ns=%s method=%s')
            :format(suite,target_kind,batch,frozen,stamp(),peer_loss or 'process'))
        armed=true
        if peer_loss=='native' then
            y3.ctimer.wait(2,function()
                y3.player.with_local(function(p)
                    if p:get_id()==2 then
                        ctx.record('FAULT_PEER_EXIT_CALL',('seat=2 api=player.exit_game suite=%s batch=%s state=%d counter_ns=%s')
                            :format(suite,batch,p:get_state(),stamp()))
                        p:exit_game()
                    end
                end)
            end)
        end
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
        check('survivor_resumed',state().phase=='battle' and (timed_out or ((ctx.combat.has_left(2) or peer_loss and not y3.player.get_by_id(2):is_alive()) and not ctx.hero(2)
            and #ctx.growth.queue(2)==0)),('reason=%s frozen=%d resumed=%d'):format(resolution,frozen,ctx.tick()))
        local applied,replay,chosen=ctx.growth.submit(1,ctx.round(),batch,reward,option,'local_test')
        check('card_duplicate',applied and replay=='already_submitted' and chosen==option,
            ('batch=%s reward=%s option=%s status=%s'):format(batch,reward,option,tostring(replay)))
        if peer_loss then
            if seal_fact then ctx.growth.on_seal_success(seal_fact) end
            ctx.growth.activate_pending()
            check('post_interrupt_rewards',not ctx.growth.paused() and #ctx.growth.queue(1)==0 and #ctx.growth.queue(2)==0
                and ctx.combat.hero(1).build[option]==original_rank+1,
                ('batch=%s kind=%s rank=%d p2_state=%d peer_present=%d resolution=%s')
                    :format(batch,target_kind,original_rank+1,y3.player.get_by_id(2):get_state(),peer_present() and 1 or 0,resolution))
        end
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
        local timed_out=paired and interrupt_peer(wait,await,check,owners)
        if timed_out and not peer_loss then
            stage='ending_after_timeout'
            ready_to_end=true
            return
        end
        stage='settling'
        ctx.fail_next_account_write()
        force_loss(ctx)
        -- A network failure may leave P2 registered by the engine. Complete
        -- this real two-hero fight and retain the resulting two ledgers.
        local retained=timed_out and peer_present()
        if retained then force_loss(ctx,2) end
        await(function() return state().phase=='result' and state().save_status=='failed' end,retained and 720 or 180,'explicit_write_failure')
        local s=state()
        await(function()
            return host_probe(function()
                local button=ctx.round_view.inspect().buttons.retry
                return button and button.visible and button.enabled
            end)
        end,45,'missing_retry_control')
        local peer_state=y3.player.get_by_id(2):get_state()
        local disconnected=leave_reason=='native_disconnect' or (leave_reason=='offline_status'
            and (peer_state==y3.const.RoleStatus.LOST or peer_state==y3.const.RoleStatus.NONE))
        local peer_owed=retained or (peer_loss and disconnected) or false
        check('write_retry_visible',s.save_error=='write_failed' and s.attempt==1 and s.can_retry and not s.can_return
            and profile().balance==0 and profile().revision==0 and ((ctx.training.state(2).result~=nil)==peer_owed),
            ('error=%s attempt=%d balance=%d revision=%d'):format(s.save_error,s.attempt,profile().balance,profile().revision))
        capture('retry')
        wait(10)
        assert(host_probe(function()return ctx.round_view.test_native_click('retry') end),'native_retry_click')
        await(function() return state().phase=='result' and state().save_status=='saved' and (retained or state().can_return) end,180,'save_retry')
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
        if retained and peer_loss then
            await(function() return state().can_return end,1800,'host_return_after_absent_owner')
            await(function()
                return host_probe(function()
                    local b=ctx.round_view.inspect().buttons['return']
                    return b and b.visible and b.enabled
                end)
            end,90,'host_rendered_return_button')
            -- The native input handler is attached on the rendered frame.
            -- A player can only touch the control after it appears on screen.
            wait(16)
        end
        if peer_loss then
            local second=ctx.training.state(2)
            local member=ctx.account.snapshot(2)
            local p2=member and member.profile
            local returns=state().can_return
            ctx.record('FAULT_SETTLEMENT_SEATS',('p1_balance=%d p1_rev=%d p2_state=%d p2_present=%d p2_payload=%d p2_save=%s p2_balance=%s p2_rev=%s return_ready=%d')
                :format(profile().balance,profile().revision,y3.player.get_by_id(2):get_state(),peer_present() and 1 or 0,
                    second.result and 1 or 0,second.save_status,tostring(p2 and p2.balance),tostring(p2 and p2.revision),returns and 1 or 0))
        end
        assert(host_probe(function()return ctx.round_view.test_native_click('return') end),'native_result_return')
        await(function() return ctx.round()==2 and state().can_start end,120,'return_to_single_survivor')
        local roster=ctx.roster()
        check('prepare_reload',roster[1]==1 and #roster==1 and not ctx.hero(2) and profile().balance==expected
            and profile().revision==1 and profile().last.match_id==s.match_id,
            ('roster=%s balance=%d revision=%d'):format(table.concat(roster,','),profile().balance,profile().revision))
        if inspect_exit then
            capture('camp')
            ctx.record('FAULT_EXIT_CAMP',('phase=%s balance=%d revision=%d visible=%d counter_ns=%s')
                :format(state().phase,profile().balance,profile().revision,ctx.round_view.inspect().visible and 1 or 0,stamp()))
            wait(12)
        end
        stage=timed_out and 'ending_after_timeout' or 'ending_session'
        ready_to_end=true
    end,inspect_exit)
    return function(kind,detail)
        if kind=='CHOICE_APPLIED' and detail:match(' player=2 ') and detail:match(' origin=timeout ') then
            peer_timeout={batch=detail:match('batch=(%S+)'),reward=detail:match('reward=(%S+)'),
                option=detail:match('option=(%S+)'),counter=stamp()}
        elseif kind=='HERO_LEFT' and detail:match('player=2 ') then
            leave_reason=detail:match('reason=(native_[a-z]+)')
            if not leave_reason and peer_loss and detail:match('reason=offline_status') and not y3.player.get_by_id(2):is_alive() then
                leave_reason='offline_status'
            end
            if leave_reason then
                ctx.record('FAULT_NATIVE_LEAVE',('seat=2 reason=%s counter_ns=%s state=%d'):format(leave_reason,stamp(),y3.player.get_by_id(2):get_state()))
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
