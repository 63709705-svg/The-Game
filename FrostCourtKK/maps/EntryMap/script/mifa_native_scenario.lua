-- Native probes are acknowledged by each owner before the synchronized scenario continues.
local Driver={}
function Driver.start(ctx,prefix,max_seconds,scenario,owns_successful_exit)
    local count=ctx.expected_players
    local seq,acks,passed,finished=0,{},0,false
    local camp_reply
    local channel='mifa_'..prefix:lower()..'_probe'
    y3.sync.onSync(channel,function(data,owner)
        if type(data)~='table' or data.run~=ctx.run or math.type(data.seq)~='integer' then return end
        local id=owner:get_id()
        if id<1 or id>count then return end
        if data.request_seat then
            if camp_reply and data.seq==camp_reply.seq then
                y3.player.with_local(function(player)
                    if player:get_id()==data.request_seat then y3.sync.send(channel,camp_reply) end
                end)
            end
            return
        end
        if data.seq<seq or data.seq>seq+1 or type(data.ok)~='boolean' then return end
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
        local reply
        local initial_camp=count>1 and name=='camp_ready'
        -- Each graphical client streams its map before its local probe handler is ready.
        local timeout=initial_camp and 1800 or 160
        for frame=1,timeout do
            if not reply then
                y3.player.with_local(function(player)
                    local ok,ready=pcall(probe,player:get_id())
                    if not ok or ready or frame==timeout-30 then
                        if not ok then ctx.record(prefix..'_PROBE_ERROR','stage='..name..' message='..tostring(ready)) end
                        reply={run=ctx.run,seq=seq,ok=ok and ready==true}
                        if initial_camp then camp_reply=reply end
                        y3.sync.send(channel,reply)
                    end
                end)
            elseif initial_camp and frame%20==0 then
                -- A peer may have passed this barrier before we subscribed. It can
                -- answer with its cached receipt even after it has moved to the next probe.
                y3.player.with_local(function()
                    y3.sync.send(channel,reply)
                    for seat=1,count do
                        if not (acks[seq] and acks[seq][seat]) then
                            y3.sync.send(channel,{run=ctx.run,seq=seq,request_seat=seat})
                        end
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
        local missing={}
        for id=1,count do
            if not (acks[seq] and acks[seq][id]) then missing[#missing+1]=id end
        end
        error('owner_timeout_'..name..'_seats_'..table.concat(missing,'_'))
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
