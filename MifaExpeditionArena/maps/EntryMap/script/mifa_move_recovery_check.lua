-- Two real window owners hold W. Only refresh traffic is suppressed, never key edges.
local Check={}

function Check.new(ctx)
    local api={}
    local blocked,active_seat
    local received={}
    ctx.drop_test_move_heartbeat=function(seat) return blocked==seat end

    function api.observe(event,detail)
        if not active_seat or (event~='INPUT' and event~='INPUT_TIMEOUT' and event~='INPUT_RECOVER') then return end
        if tonumber(detail:match('player=(%d+)'))~=active_seat then return end
        if event=='INPUT' and detail:match('source=(%S+)')=='hardware' then
            local mask=tonumber(detail:match('mask=(%d+)'))
            if mask==1 then received.press=true elseif mask==0 then received.release=true end
        elseif event=='INPUT_TIMEOUT' then received.timeout=true
        elseif event=='INPUT_RECOVER' then received.recovered=true end
    end

    function api.run(owners,begin,lanes,advance,capture,check)
        local function wait_receipt(key,max_ticks)
            for _=1,max_ticks do
                if received[key] then return end
                advance(1)
            end
            check('hardware_'..key..'_P'..active_seat,received[key]==true)
        end
        local function guide(name,completed_through)
            owners(name,function(seat)
                local hud=ctx.growth_view.inspect()
                local account=ctx.account.snapshot(seat)
                local completed=account and account.profile and account.profile.first_move_done
                local visible=hud.move_guide_visible
                if completed~=(seat<=completed_through) or visible~=(seat>completed_through) then return false end
                ctx.record('INPAIR_MOVE_GUIDE',('stage=%s seat=%d visible=%d completed=%d')
                    :format(name,seat,visible and 1 or 0,completed and 1 or 0))
                return true
            end)
            capture(name)
        end
        local function gate(seat,enabled)
            blocked=enabled and seat or nil
            ctx.record('INPAIR_HEARTBEAT_GATE',('seat=%d blocked=%d'):format(seat,enabled and 1 or 0))
        end
        ctx.record('INPAIR_RECOVERY_BEGIN','owners=2 source=hardware')
        guide('guide_before',0) -- All prior axis, diagonal and wall probes were injected.
        for seat=1,2 do
            lanes()
            active_seat,received=seat,{}
            begin('hold_start_'..seat)
            ctx.record('INPAIR_KEY_READY',('seat=%d key=W'):format(seat))
            wait_receipt('press',900)
            advance(8)
            guide('guide_after_'..seat,seat)
            gate(seat,true)
            begin('heartbeat_gap_'..seat)
            wait_receipt('timeout',90)
            begin('heartbeat_stopped_'..seat)
            advance(10)
            if seat==1 then
                gate(seat,false)
                begin('heartbeat_recover')
                wait_receipt('recovered',100)
                begin('held_after_recovery')
                advance(14)
            end
            begin('key_release_'..seat)
            ctx.record('INPAIR_KEY_RELEASE',('seat=%d key=W'):format(seat))
            wait_receipt('release',500)
            if seat==2 then gate(seat,false) end
            begin('stable_release_'..seat)
            advance(30)
            check('release_without_restart_P'..seat,seat==1 or not received.recovered)
            active_seat=nil
        end
        ctx.record('INPAIR_RECOVERY_END','owners=2')
    end
    return api
end
return Check
