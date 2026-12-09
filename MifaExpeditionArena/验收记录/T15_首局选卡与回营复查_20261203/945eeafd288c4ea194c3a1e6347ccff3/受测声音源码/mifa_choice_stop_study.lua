-- Local test only. Pair actual short voices within each otherwise ordinary four-seat pause.
local Study = {}
local function now() return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp())))) end
function Study.new(record)
    local sequence,serial,queue=0,0,{}
    local arm
    local function emit(label,entry,start,finish,ok,why)
        record('CHOICE_STOP_VOICE',('action=%s seq=%d arm=%s voice=%d seat=%d kind=%s token=%s remaining=%d begin_ns=%d end_ns=%d ok=%d reason=%s')
            :format(label,entry.seq,entry.arm,entry.serial,entry.seat,entry.voice.kind,entry.voice.token,
                    entry.remaining,start,finish,ok and 1 or 0,why))
    end
    local function native_stop(owner,e,reason)
        local a=now()
        local ok=pcall(require('mifa_feedback').stop_native,owner,e.voice.sound)
        local b=now()
        emit('native_stop',e,a,b,ok,reason)
        return ok
    end
    local api={}
    function api.open(owner,ordinary)
        sequence=sequence+1
        arm=((sequence-1+owner:get_id()-1)%4<2) and 'immediate' or 'delayed'
        record('CHOICE_STOP_WINDOW',('action=open seq=%d arm=%s seat=%d ordinary=%d counter_ns=%d')
            :format(sequence,arm,owner:get_id(),ordinary,now()))
    end
    function api.retire(owner,voice,clock)
        assert(voice.bus=='ordinary' and arm)
        serial=serial+1
        local e={voice=voice,seat=owner:get_id(),seq=sequence,arm=arm,serial=serial,remaining=voice.expires-clock}
        assert(e.remaining>0)
        local at=now()
        emit('retired',e,at,at,true,'pause')
        if arm=='immediate' then return native_stop(owner,e,'pause') end
        local a=now()
        local ok=pcall(voice.sound.set_volume,voice.sound,owner,0)
        local b=now()
        emit('mute',e,a,b,ok,'pause')
        if not ok then return native_stop(owner,e,'mute_failed') end
        e.after=b+350000000
        queue[#queue+1]=e
        return true
    end
    function api.step(owner,reason)
        if #queue==0 then return end
        local stamp=now()
        for i=#queue,1,-1 do
            local e=queue[i]
            if reason or stamp>=e.after then
                table.remove(queue,i)
                native_stop(owner,e,reason or 'deadline')
            end
        end
    end
    function api.close(owner)
        record('CHOICE_STOP_WINDOW',('action=close seq=%d arm=%s seat=%d queued=%d counter_ns=%d')
            :format(sequence,arm,owner:get_id(),#queue,now()))
    end
    return api
end
return Study
