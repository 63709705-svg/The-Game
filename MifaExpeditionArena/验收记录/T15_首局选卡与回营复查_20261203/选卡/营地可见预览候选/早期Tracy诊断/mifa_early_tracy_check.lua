-- Opt-in local official profiler. Clock readings use the same QPC as the existing playtest recorder.
local M={}
local function clock() return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp())))) end
local function early_tracy_anchor()
    local qpc=clock()
    return qpc
end
function M.new(ctx)
    assert(#ctx.run==32 and ctx.run:match('^[a-f0-9]+$') and ctx.expected_players==4)
    local root=assert(script_path:match('^(.-)%?'))..'/.log/'..ctx.run..'/performance/early_tracy_'
    local leader=false
    y3.player.with_local(function(player) leader=player:get_id()==1 end)
    local state,ready,done,active='armed',false,false,false
    local seq,last_check,last_anchor,enabled_at=0,0,0,0
    local function note(stage,detail)
        ctx.record('EARLY_TRACY_PROFILE',('stage=%s seat=1 counter_ns=%s %s'):format(stage,clock(),detail or ''))
    end
    local function signal(stage)
        local f=io.open(root..stage..'.txt','rb')
        if not f then return false end
        local value=f:read('a')
        f:close()
        return value=='run='..ctx.run..' stage='..stage..' seat=1\n'
    end
    local function invoke(value)
        note(value and 'enable_request' or 'disable_request')
        local ok,r=pcall(function() return enable_lua_profile(value) end)
        note(value and 'enable_return' or 'disable_return',('pcall_ok=%d value=%s'):format(ok and 1 or 0,tostring(r)))
        return ok and r~=false
    end
    local function broadcast(stage,ok)
        y3.sync.send('mifa_early_tracy_gate',{run=ctx.run,stage=stage,ok=ok})
    end
    y3.sync.onSync('mifa_early_tracy_gate',function(data,owner)
        if owner:get_id()~=1 or type(data)~='table' or data.run~=ctx.run then return end
        if data.stage=='ready' then ready=data.ok and 'ok' or 'error' end
        if data.stage=='done' then done=data.ok and 'ok' or 'error' end
    end)
    local function anchor(kind)
        if not active then return end
        local before=clock()
        local qpc=early_tracy_anchor()
        local after=clock()
        seq=seq+1
        ctx.record('EARLY_TRACY_ANCHOR',('seq=%d kind=%s before_ns=%d counter_ns=%d after_ns=%d'):format(seq,kind,before,qpc,after))
        last_anchor=after
    end
    local function prepare(wait)
        for i=1,1800 do
            if ready then break end
            if leader and i%4==1 then
                if state=='armed' and signal('armed') then
                    state='connected'
                    if not invoke(true) then broadcast('ready',false);state='failed' end
                    enabled_at=clock()
                elseif state=='connected' and signal('connected') then
                    active=true
                    anchor('start')
                    note('connected')
                    broadcast('ready',true)
                    state='battle'
                elseif state=='connected' and clock()-enabled_at>45000000000 then
                    invoke(false);broadcast('ready',false);state='failed'
                end
            end
            wait(1)
        end
        assert(ready=='ok','official P1 Tracy handshake unavailable')
    end
    local function poll()
        if not active then return end
        local now=clock()
        if now-last_anchor>=1000000000 then anchor('periodic') end
        if now-last_check<250000000 then return end
        last_check=now
        local saved=signal('complete')
        if saved or now-enabled_at>215000000000 then
            anchor('end')
            active=false
            local closed=invoke(false)
            broadcast('done',saved and closed)
        end
    end
    return {prepare=prepare,poll=poll,anchor=anchor,finished=function()
        assert(done~='error','official early capture failed')
        return done=='ok'
    end}
end
return M
