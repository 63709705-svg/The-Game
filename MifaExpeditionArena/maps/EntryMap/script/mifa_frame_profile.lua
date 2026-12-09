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
-- Time only the 20 Hz game callback in an ordinary four-seat wait capture.
-- Records keep the callback sequence even while combat rows are omitted.
function Profile.choice_boundary(ctx, fn)
    local seq, start_ns, body_end_ns, return_ns = 0, 0, 0, 0
    local active, history = false, {}
    ctx.choice_boundary_snapshot = function()
        return (' game_seq=%d game_active=%d game_start_ns=%d game_end_ns=%d game_return_ns=%d')
            :format(seq, active and 1 or 0, start_ns, body_end_ns, return_ns)
    end
    return function(...)
        local entered = now()
        local previous_return = return_ns
        seq = seq + 1
        start_ns, body_end_ns, active = entered, 0, true
        local paused_before = ctx.growth.paused()
        local before_fn = now()
        fn(...)
        local after_fn = now()
        body_end_ns, active = after_fn, false
        local paused_after = ctx.growth.paused()
        local slow = (previous_return > 0 and entered - previous_return > 200000000)
            or after_fn - before_fn > 200000000
        if paused_before or paused_after or slow or #history > 0 or seq == 1 then
            history[#history + 1] = ('%d,%d,%d,%d,%d,%d,%d'):format(seq, previous_return,
                entered, before_fn, after_fn, paused_before and 1 or 0, paused_after and 1 or 0)
            if not paused_after or #history == 128 then
                ctx.record('CHOICE_GAME_BOUNDARY', 'samples='..table.concat(history,';'))
                history = {}
            end
        end
        return_ns = now()
    end
end

return Profile
