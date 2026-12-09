-- Four-seat overlap test only. All decisions here are local observations.
-- Keep raw QPC intervals in memory; write after the final measured window.
local Profile={}

local function now()
    return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp()))))
end

function Profile.new(ctx)
    local api={}
    local rows,phase,current={},nil,nil
    function api.phase(value) phase=value end

    function api.callback(kind,fn)
        return function(...)
            if not phase then return fn(...) end
            local row={phase=phase,kind=kind,tick=ctx.tick(),start=now()}
            current=row
            fn(...)
            row.finish=now()
            current=nil
            rows[#rows+1]=row
        end
    end

    function api.method(object,name,label)
        if not object then return end
        local original=assert(object[name],name)
        local function finish(row,start,...)
            local stop=now()
            row[#row+1]=label
            row[#row+1]=start-row.start
            row[#row+1]=stop-start
            return ...
        end
        object[name]=function(...)
            local row=current
            if not row then return original(...) end
            local start=now()
            return finish(row,start,original(...))
        end
    end

    function api.flush()
        for _,row in ipairs(rows) do
            ctx.record('FRAME_PROFILE',('phase=%s callback=%s sample_tick=%d start_ns=%d stop_ns=%d spans=%s')
                :format(row.phase,row.kind,row.tick,row.start,row.finish,table.concat(row,',')))
        end
        rows={}
    end
    return api
end
return Profile
