local M={}
local function clock() return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp())))) end
local function target_local_anchor() local q=clock();return q end
local function target_logic_anchor() local q=clock();return q end
function M.new(ctx)
    local target=assert(tonumber(arg.lua_mifa_target_tracy))
    assert(arg.lua_mifa_target_tracy_seat=='3')
    local margin=target==5 and 16 or 4
    assert((target==3 or target==5 or target==7) and #ctx.run==32 and ctx.run:match('^[a-f0-9]+$'))
    local root=assert(script_path:match('^(.-)%?'))..'/.log/'..ctx.run..'/performance/target_tracy_'
    local leader,armed,submitted,returned,closed,enabled,requested,connected=false,false,false,false,false,false,false,false
    local seq,last_local,last_logical,req_q,closed_q=0,0,0,0,0
    local function marker(name) return 'run='..ctx.run..' stage='..name..' seat=3\n' end
    local function signal(name)
        local f=io.open(root..name..'.txt','rb')
        if not f then return false end
        local data=f:read('a');f:close()
        return data==marker(name)
    end
    local function note(stage,more)
        ctx.record('TARGET_TRACY_PROFILE',('stage=%s seat=3 counter_ns=%d target=%d %s'):format(stage,clock(),target,more or ''))
    end
    local function invoke(v)
        note(v and 'enable_request' or 'disable_request')
        local ok,r=pcall(function() return enable_lua_profile(v) end)
        note(v and 'enable_return' or 'disable_return',('pcall_ok=%d value=%s'):format(ok and 1 or 0,tostring(r)))
        return ok and r~=false
    end
    local function anchor(lane,kind)
        if not leader or not connected or closed then return end
        local before=clock()
        local q
        if lane=='local' then q=target_local_anchor() else q=target_logic_anchor() end
        local after=clock()
        seq=seq+1
        ctx.record('TARGET_TRACY_ANCHOR',('lane=%s seq=%d kind=%s counter_ns=%d before_ns=%d after_ns=%d')
            :format(lane,seq,kind,q,before,after))
    end
    local function request(reason)
        if requested or not enabled then return end
        requested=true;req_q=clock()
        local file=assert(io.open(root..'trigger.txt','wb'))
        file:write(marker('trigger'));file:close()
        note('trigger',reason)
    end
    local function event(kind,detail)
        if kind=='CHOICE_CLOSE' and detail:find('batch=r1.level'..target..' ',1,true) then
            submitted=true;closed_q=clock()
        end
        if not leader then return end
        if (kind=='XP_TEAM' or kind=='XP_ATTRACT') and not requested and enabled then
            local s=ctx.growth.state()
            if s.level==target-1 and s.required-s.xp<=margin then
                request(('source=%s xp=%d required=%d remaining=%d'):format(kind,s.xp,s.required,s.required-s.xp))
            end
        end
        if kind=='CHOICE_OPEN' and detail:find('batch=r1.level'..target..' ',1,true) and not requested then
            request('source=earned_open')
        end
        if connected and (kind=='CHOICE_OPEN' or kind=='PACE_CHOICE' or kind=='CHOICE_CLOSE') then anchor('logic',kind) end
    end
    y3.player.with_local(function(p) leader=p:get_id()==3 end)
    y3.sync.onSync('mifa_target_tracy_gate',function(data,owner)
        if owner:get_id()~=3 or type(data)~='table' or data.run~=ctx.run then return end
        if data.stage=='armed' then armed=true end
        if data.stage=='saved' then
            ctx.record('TARGET_TRACY_SAVED_END',('failures=%d owners=4 target=%d'):format(data.ok and 0 or 1,target))
            y3.ctimer.wait(2,function() y3.player.with_local(function(p) p:exit_game() end) end)
        end
    end)
    local sent_armed,sent_saved=false,false
    local begun=clock()
    local function finish_local(ok)
        sent_saved=true
        ctx.record('TARGET_TRACY_SAVED_END',('failures=%d owners=4 target=%d'):format(ok and 0 or 1,target))
        local function leave() y3.player.with_local(function(p) p:exit_game() end) end
        if leader then
            leave()
        else
            y3.ctimer.wait(2,leave)
        end
    end
    y3.ctimer.loop(.05,function()
        if sent_saved then return end
        -- Peers independently read the release written after P3 has disabled the detached profiler.
        if returned and signal('released') then
            finish_local(true)
            return
        end
        if not leader then return end
        if not sent_armed and signal('armed') then
            sent_armed=true;y3.sync.send('mifa_target_tracy_gate',{run=ctx.run,stage='armed'})
        end
        -- This independent local callback returns every frame. Enable after survey already entered ordinary battle.
        if armed and not enabled and not closed and ctx.training.phase()=='battle' and
                ctx.growth.state().level==target-1 and not ctx.growth.paused() then
            enabled=invoke(true)
            if not enabled then closed=true end
        end
        local now=clock()
        if requested and not connected and signal('connected') then
            connected=true;note('connected');anchor('local','connected')
        end
        if connected and now-last_local>=150000000 then anchor('local','periodic');last_local=now end
        -- First unwind the synchronized natural survey. Only this independent client timer closes the profiler.
        if enabled and not closed and returned and signal('complete') then
            anchor('local','last');closed=true;local ok=invoke(false);enabled=false
            if not ok then note('close_error') end
            -- P3 already owns the completed trace and native return at this point.
            -- Record its own terminal status in this callback, before yielding to the client loop.
            finish_local(ok and connected)
            return
        end
        if now-begun>310000000000 then
            if enabled and not closed then invoke(false) end
            sent_saved=true;y3.sync.send('mifa_target_tracy_gate',{run=ctx.run,stage='saved',ok=false})
        end
    end)
    return {prepare=function(wait)
        for _=1,1500 do if armed then return end;wait(1) end
        error('missing official sidecar armed marker')
    end,finished=function()
        if leader and connected and not returned and clock()-last_logical>=150000000 then
            anchor('logic','periodic');last_logical=clock()
        end
        return submitted and not ctx.growth.paused()
    end,mark_return=function()
        returned=true
        if leader then note('survey_return');anchor('logic','survey_return') end
    end,event=event}
end
return M
