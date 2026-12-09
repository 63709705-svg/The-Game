-- Only the designated local observer installs these Lua SDK wrappers after the first expedition.
-- Intervals cover the call and its return, including any synchronous native work.
local Trace={}

function Trace.start(record,clock)
    local rows,installed={},{}
    local sequence,spans=0,0
    local function flush()
        if #rows==0 then return end
        sequence=sequence+1
        record('PARTY_WARM_CALLS',('batch=%d spans=%s'):format(sequence,table.concat(rows,';')))
        rows={}
    end
    local function completed(kind,start,...)
        local finish=clock()
        rows[#rows+1]=('%s,%d,%d'):format(kind,start,finish)
        spans=spans+1
        if #rows==64 then flush() end
        return ...
    end
    local function watch(object,method,kind)
        local original=assert(object[method],method)
        local function wrapped(...)
            local start=clock()
            return completed(kind,start,original(...))
        end
        installed[#installed+1]={object=object,method=method,original=original,wrapped=wrapped}
        object[method]=wrapped
    end
    watch(y3.ui,'create_ui','ui_create')
    watch(y3.ui,'remove','ui_remove')
    watch(y3.ui,'set_text','ui_text')
    watch(require 'mifa_feedback','play_native','audio_play')
    watch(require 'mifa_feedback','stop_native','audio_stop')
    watch(y3.unit,'create_unit','unit_create')
    watch(y3.unit,'reborn','unit_reborn')
    watch(y3.unit,'remove','unit_remove')
    watch(y3.unit,'replace_model','unit_model')
    record('PARTY_WARM_CALLS_BEGIN',('counter_ns=%d methods=%d lua_profiler=%s')
        :format(clock(),#installed,type(enable_lua_profile)))
    return function()
        for _,entry in ipairs(installed) do
            if entry.object[entry.method]==entry.wrapped then
                entry.object[entry.method]=entry.original
            end
        end
        flush()
        record('PARTY_WARM_CALLS_END',('counter_ns=%d batches=%d calls=%d'):format(clock(),sequence,spans))
    end
end

return Trace
