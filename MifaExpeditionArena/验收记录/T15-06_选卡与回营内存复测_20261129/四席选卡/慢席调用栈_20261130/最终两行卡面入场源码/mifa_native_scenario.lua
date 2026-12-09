-- Native probes are acknowledged by each owner before the synchronized scenario continues.
local Driver={}
function Driver.start(ctx,prefix,max_seconds,scenario,owns_successful_exit)
    local count=ctx.expected_players
    local seq,acks,passed,finished=0,{},0,false
    local channel='mifa_'..prefix:lower()..'_probe'
    y3.sync.onSync(channel,function(data,owner)
        if type(data)~='table' or data.run~=ctx.run or math.type(data.seq)~='integer'
            or data.seq<seq or data.seq>seq+1 or type(data.ok)~='boolean' then return end
        local id=owner:get_id()
        if id<1 or id>count then return end
        acks[data.seq]=acks[data.seq] or {}
        acks[data.seq][id]=data.ok
    end)
    local function wait(n) for _=1,n do coroutine.yield() end end
    local function await(fn,limit,reason)
        for _=1,limit do if fn() then return end;wait(1) end
        assert(fn(),reason)
    end
    local function check(name,ok,detail)
        ctx.record(prefix..'_CASE',('name=%s pass=%d %s'):format(name,ok and 1 or 0,detail or ''))
        assert(ok,name)
        passed=passed+1
    end
    local function owners(name,probe,while_pending)
        seq=seq+1
        local sent=false
        for frame=1,160 do
            if not sent then
                y3.player.with_local(function(player)
                    local ok,ready=pcall(probe,player:get_id())
                    if not ok or ready or frame==130 then
                        sent=true
                        if not ok then ctx.record(prefix..'_PROBE_ERROR','stage='..name..' message='..tostring(ready)) end
                        y3.sync.send(channel,{run=ctx.run,seq=seq,ok=ok and ready==true})
                    end
                end)
            end
            local ready=true
            for id=1,count do
                local value=acks[seq] and acks[seq][id]
                assert(value~=false,name..'_P'..id)
                if value~=true then ready=false end
            end
            if ready then acks[seq]=nil;check(name,true,'owners='..count);return end
            if while_pending then while_pending() end
            wait(1)
        end
        error('owner_timeout_'..name)
    end
    local function finish(ok,err)
        if finished then return end
        finished=true
        if not ok then ctx.record(prefix..'_ERROR','detail='..tostring(err):gsub('%s','_')) end
        ctx.record(prefix..'_END',('cases=%d failures=%d owners=%d'):format(passed,ok and 0 or 1,count))
        if not ok or not owns_successful_exit then
            y3.ctimer.wait(2,function() y3.player.with_local(function(p) p:exit_game() end) end)
        end
    end
    y3.ctimer.wait(max_seconds,function() finish(false,'wall_clock_timeout') end)
    local runner=coroutine.create(function() scenario(wait,await,check,owners) end)
    local drive
    local function drive_once()
        if finished then drive:remove();return end
        local ok,err=coroutine.resume(runner)
        if not ok or coroutine.status(runner)=='dead' then drive:remove();finish(ok,err) end
    end
    if prefix=='OVERLAP' and arg.lua_mifa_horde_precondition then
        drive_once=ctx.frame_profile.callback('driver',drive_once)
    end
    drive=y3.timer.loop(.05,drive_once)
end
return Driver
