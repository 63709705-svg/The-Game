-- Optional same-process memory attribution for the isolated 1x expedition soak.
local Memory={}
local cycle_sinks={'default','file','file','default','file','default','default','file'}
local control_sinks={'default','file','file','default'}
local payload_prefix='[MIFA_MEMDIAG_LOG] '
local payload_text=string.rep('expedition telemetry ',12)
local payload_lines,batch_size=6144,64
local hold_ns=4000000000

local function size(t)
    local n=0
    for _ in pairs(t or {}) do n=n+1 end
    return n
end

-- A camp reading only enumerates existing handles. It never forces either collector.
function Memory.sdk_counts(viewer,choice_view)
    local refs=require('y3.util.ref').all_managers
    local watcher=require('y3.develop.watcher')
    local fields={}
    local strong,weak=0,0
    for name,ref in pairs(refs) do
        local s,w=size(ref.strongRefMap),size(ref.weakRefMap)
        strong,weak=strong+s,weak+w
        fields[#fields+1]=('sdk_%s_strong=%d sdk_%s_weak=%d'):format(name:lower(),s,name:lower(),w)
    end
    table.sort(fields)
    local triggers=watcher.triggerWatcher.count()
    local panels,nodes=choice_view.cached_counts()
    fields[#fields+1]=('sdk_strong=%d sdk_weak=%d sdk_triggers=%d sdk_triggers_alive=%d sdk_ui=%d choice_panels=%d choice_nodes=%d')
        :format(strong,weak,triggers.all,triggers.alive,size(viewer._ui_cache),panels,nodes)
    local timers=watcher.timerWatcher.count()
    for _,key in ipairs({'timer','ctimer','ltimer'}) do
        fields[#fields+1]=('sdk_%s=%d sdk_%s_alive=%d'):format(key,timers[key].all,key,timers[key].alive)
    end
    return table.concat(fields,' ')
end

function Memory.new(ctx,clock)
    local api={overhead=0}
    local config=y3.config.log
    local previous=config.logger
    local active,latest,block_counts
    assert(log.enable and log.file,'memory diagnosis needs the SDK file log')
    -- The SDK invokes this hook before its native sinks and always writes the
    -- same formatted file line afterwards. Warnings and other modules fall through.
    local function logger(level,message,timestamp)
        local suppress=false
        if level=='info' then
            local tally
            if active and message:sub(1,7)=='[MIFA] ' then tally=active
            elseif block_counts and message:sub(1,#payload_prefix)==payload_prefix then tally=block_counts end
            if tally then
                tally.messages=tally.messages+1
                tally.bytes=tally.bytes+#message
                suppress=tally.sink=='file'
            end
        end
        local handled=previous and previous(level,message,timestamp)
        return handled or suppress
    end
    config.logger=logger

    function api.start_cycle(cycle,uniform_logging)
        local sink=uniform_logging and 'default' or cycle_sinks[cycle] or 'default'
        active={sink=sink,messages=0,bytes=0,damage_events=0,damage=0,casts=0,choices=0}
        latest=active
    end
    function api.end_cycle()
        active=nil
    end
    function api.observe(kind,detail)
        if not active then return end
        if kind=='DAMAGE_APPLIED' then
            active.damage_events=active.damage_events+1
            active.damage=active.damage+(tonumber(detail:match('amount=(%S+)')) or 0)
        elseif kind=='CAST_COMMITTED' or kind=='AREA_CAST' then active.casts=active.casts+1
        elseif kind=='PACE_CHOICE' then active.choices=active.choices+1 end
    end

    local function point(wait,stage,cycle,block,sink,extra)
        local phase=ctx.training.phase()
        local identity=('stage=%s cycle=%d phase=%s block=%d sink=%s'):format(stage,cycle,phase,block or 0,sink)
        local data={identity,('lua_kib=%.3f log_bytes=%d'):format(collectgarbage('count'),log.usedSize)}
        local units,particles,timers=ctx.restart_watch.retained()
        data[#data+1]=('probe_units=%d probe_particles=%d probe_timers=%d'):format(units,particles,timers)
        data[#data+1]=Memory.sdk_counts(y3.player.get_by_id(1),ctx.choice_view)
        if latest then
            data[#data+1]=('cycle_messages=%d cycle_bytes=%d damage_events=%d damage_amount=%.2f casts=%d choices=%d')
                :format(latest.messages,latest.bytes,latest.damage_events,latest.damage,latest.casts,latest.choices)
        end
        if extra then data[#data+1]=extra end
        local start=clock()
        ctx.record('MEMDIAG_POINT',table.concat(data,' ')..' counter_ns='..start)
        repeat wait(1) until clock()-start>=hold_ns
        assert(ctx.training.phase()==phase,'phase changed during stable memory point')
        ctx.record('MEMDIAG_POINT_END',identity..' counter_ns='..clock())
    end

    function api.baseline(wait,stage,cycle)
        local start=clock()
        if stage=='result' then
            api.end_cycle()
            point(wait,'result_pre_gc',cycle,0,latest.sink)
            local before=collectgarbage('count')
            collectgarbage('collect')
            local after=collectgarbage('count')
            point(wait,'result_post_gc',cycle,0,latest.sink,('gc_before_kib=%.3f gc_after_kib=%.3f'):format(before,after))
        else
            point(wait,'prepare',cycle,0,latest and latest.sink or 'default')
        end
        api.overhead=api.overhead+clock()-start
    end

    function api.controls(wait,cycle)
        ctx.record('MEMDIAG_CONFIG',('dialog=%d console=%d game=%d helper=%d previous_logger=%d lines=%d batch=%d')
            :format(config.toDialog and 1 or 0,config.toConsole and 1 or 0,config.toGame and 1 or 0,
                config.toHelper and 1 or 0,previous and 1 or 0,payload_lines,batch_size))
        for block,sink in ipairs(control_sinks) do
            collectgarbage('collect')
            point(wait,'log_before',cycle,block,sink,'lines=0 bytes=0')
            block_counts={sink=sink,messages=0,bytes=0}
            for i=1,payload_lines do
                log.info(('%s%05d %s'):format(payload_prefix,i,payload_text))
                if i%batch_size==0 then wait(1) end
            end
            local result=block_counts
            block_counts=nil
            assert(result.messages==payload_lines and log.file,'fixed log workload was incomplete')
            collectgarbage('collect')
            point(wait,'log_after',cycle,block,sink,('lines=%d bytes=%d'):format(result.messages,result.bytes))
        end
        point(wait,'idle_before',cycle,0,'default')
        local idle=clock()
        repeat wait(1) until clock()-idle>=30000000000
        point(wait,'idle_after',cycle,0,'default')
        if GameAPI.api_collect_garbage then
            local before=clock()
            GameAPI.api_collect_garbage()
            point(wait,'engine_post_gc',cycle,0,'default','engine_gc_start_ns='..before..' engine_gc_end_ns='..clock())
        end
    end
    function api.restore()
        if config.logger==logger then config.logger=previous end
    end
    return api
end

return Memory
