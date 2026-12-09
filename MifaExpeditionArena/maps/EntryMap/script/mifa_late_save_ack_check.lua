-- Two real owners finish one expedition. Delay only P2's original outbound
-- success message until the result UI has observed the normal save timeout.
local Check={}
function Check.start(ctx,defeat_party)
    local training,view=ctx.training,ctx.round_view
    local original_send=y3.sync.send
    local retry=arg.lua_mifa_peer_loss=='lateackretry'
    local held={}
    require('mifa_native_scenario').start(ctx,'LATEACK',120,function(wait,await,check,owners)
        owners('accounts_ready',function(id)
            local s=ctx.account.snapshot(id)
            return s and s.status=='ready' and s.profile.balance==0 and s.profile.revision==0
                and #ctx.roster()==2 and view.inspect().visible
        end)
        owners('native_start',function(id)return id==2 or view.test_native_click('start') end)
        await(function()return training.phase()=='battle' end,100,'battle start')
        ctx.enemies.set_spawning(false)
        ctx.enemies.set_ai(false)
        ctx.combat.set_autocast(false)
        for _,enemy in ipairs(ctx.combat.enemies()) do ctx.combat.remove(enemy,'late_ack_fixture') end
        local match=training.state(2).match_id
        y3.player.with_local(function(player)
            if player:get_id()~=2 then return end
            y3.sync.send=function(channel,data,...)
                if channel~='mifa_training_save_ack' or data.match~=match
                    or (data.attempt~=1 and (not retry or data.attempt~=2)) then
                    return original_send(channel,data,...)
                end
                if not retry or data.attempt==2 then y3.sync.send=original_send end
                local expected=data.attempt==1 and 'submitted' or 'already_present'
                assert(not held[data.attempt] and data.status==expected,'unexpected P2 save receipt')
                held[data.attempt]={channel=channel,data=data,args=table.pack(...)}
                ctx.record('LATEACK_HELD',('source=2 match=%s attempt=%d status=%s counter_ns=%s')
                    :format(data.match,data.attempt,data.status,tostring(python.debug_ns_timestamp())))
            end
        end)
        defeat_party()
        await(function()return training.phase()=='result' and training.state(2).save_error=='timeout' end,700,'expected owner ACK timeout')
        local function inspect(stage)
            owners('both_'..stage,function(id)
                local s,u=training.state(id),view.inspect()
                local a=ctx.account.snapshot(id)
                if not a or a.status~='ready' or a.profile.balance~=40 or a.profile.revision~=1
                    or not a.profile.last or a.profile.last.match_id~=match or not u.visible then return false end
                local visible_return=u.buttons['return'] and u.buttons['return'].visible or false
                local visible_retry=u.buttons.retry and u.buttons.retry.visible or false
                if stage=='camp' then
                    if s.phase~='prepare' or s.round~=2 or #ctx.roster()~=2 or u.phase~='prepare' then return false end
                else
                    local status=(stage=='timeout' and id==2) and 'failed' or 'saved'
                    local can_retry=stage=='timeout' and id==2
                    local can_return=stage=='saved' and id==1
                    local attempt=retry and stage=='saved' and id==2 and 2 or 1
                    if s.phase~='result' or s.save_status~=status or u.save_status~=status or s.attempt~=attempt
                        or s.can_retry~=can_retry or s.can_return~=can_return or visible_return~=can_return or visible_retry~=can_retry
                        or (can_retry and not u.buttons.retry.enabled) or (can_return and not u.buttons['return'].enabled) then return false end
                end
                ctx.record('LATEACK_OWNER',('stage=%s seat=%d match=%s status=%s attempt=%d retry_visible=%d return_visible=%d balance=%d revision=%d')
                    :format(stage,id,match,s.save_status,s.attempt,visible_retry and 1 or 0,visible_return and 1 or 0,
                        a.profile.balance,a.profile.revision))
                return true
            end)
            if stage~='camp' and arg.lua_mifa_capture=='yes' then
                -- UI properties are visible before the updated frame has been presented.
                wait(40)
                y3.player.with_local(function(owner)
                    local name=('lateack_%s_p%d_%s'):format(ctx.run,owner:get_id(),stage)
                    GameAPI.screenshot_func_for_lua('MifaArenaCaptures',name,1280,720)
                end)
                -- Keep this panel visible while the renderer completes the PNG.
                wait(60)
            end
        end
        inspect('timeout')
        -- Hold the same first acknowledgment beyond a full presence deadline.
        -- Both clients are running, so the absent-peer recovery must not retire P2.
        wait(320)
        local held_seat=training.state(2)
        assert(held_seat.save_status=='failed' and held_seat.can_retry and not training.state(1).can_return
            and #ctx.roster()==2,'live owner retired while save acknowledgment was delayed')
        ctx.record('LATEACK_PRESENCE_ALIVE',('match=%s wait_ticks=320 roster=2 return_ready=0'):format(match))
        local function release(name,attempt)
            owners(name,function(id)
                if id~=2 then return true end
                local packet=held[attempt]
                if not packet then return false end
                held[attempt]=nil
                ctx.record('LATEACK_RELEASED',('source=2 match=%s attempt=%d status=%s counter_ns=%s')
                    :format(packet.data.match,packet.data.attempt,packet.data.status,tostring(python.debug_ns_timestamp())))
                original_send(packet.channel,packet.data,table.unpack(packet.args,1,packet.args.n))
                return true
            end)
        end
        if retry then
            owners('native_retry',function(id)return id==1 or view.test_native_click('retry') end)
            await(function()
                local s=training.state(2)
                return s.save_status=='saving' and s.attempt==2
            end,80,'P2 retry did not start the second save')
        end
        release('release_original',1)
        if retry then
            wait(12)
            owners('old_ack_still_waiting',function()
                local s=training.state(2)
                return s.save_status=='saving' and s.attempt==2 and #ctx.roster()==2 and not training.state(1).can_return
            end)
            release('release_retry',2)
        end
        await(function()return training.state(1).can_return end,80,'host return after owner confirmation')
        inspect('saved')
        owners('native_return',function(id)return id==2 or view.test_native_click('return') end)
        await(function()return ctx.round()==2 and training.state(1).can_start end,120,'camp reload')
        inspect('camp')
        check('original_owners',#ctx.roster()==2 and ctx.roster()[1]==1 and ctx.roster()[2]==2)
    end)
end
return Check
