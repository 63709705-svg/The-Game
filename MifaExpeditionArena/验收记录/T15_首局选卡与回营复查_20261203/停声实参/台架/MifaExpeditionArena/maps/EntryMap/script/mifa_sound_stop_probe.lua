-- Single-player diagnostic on an isolated map. Game content never requires this module.
local Probe={}
local function timestamp()
    return math.tointeger(tonumber(tostring(python.debug_ns_timestamp())))
end

function Probe.start(run)
    assert(type(run)=='string' and #run==32 and run:match('^[a-f0-9]+$'))
    local sound_id, volume = 134299899, 48
    local arms={
        {'natural','direct_true','direct_false','sdk_true'},
        {'direct_false','sdk_true','natural','direct_true'},
        {'sdk_true','direct_true','direct_false','natural'},
        {'direct_false','natural','sdk_true','direct_true'},
        {'direct_true','sdk_true','direct_false','natural'},
    }
    local index,finished=0,false
    local function record(event,details)
        log.info(('[MIFA] client=1 event=%s run=%s %s'):format(event,run,details))
    end
    local function finish(ok,why)
        if finished then return end
        finished=true
        record('SOUND_STOP_END',('pass=%d failures=%d windows=%d detail=%s'):format(
            ok and 1 or 0,ok and 0 or 1,index,tostring(why):gsub('%s+','_')))
        y3.ctimer.wait(0.6,function() y3.player.with_local(function(owner) owner:exit_game() end) end)
    end
    local function safe(fn)
        return function()
            local ok,why=pcall(fn)
            if not ok then finish(false,why) end
        end
    end
    local function sample()
        if finished then return end
        if index==20 then finish(true,'complete'); return end
        index=index+1
        local seq=index
        local block=(seq-1)//4+1
        local arm=arms[block][(seq-1)%4+1]
        local fade=block<=3 and 0 or 0.8
        y3.player.with_local(function(owner)
            assert(owner:get_id()==1)
            local a=timestamp()
            local sound=assert(GameAPI.play_sound_for_player(owner.handle,sound_id,false,0,fade,volume))
            local b=timestamp()
            record('SOUND_STOP_PLAY',('seq=%d arm=%s key=%d volume=%d fade_out=%.1f begin_ns=%d end_ns=%d'):format(
                seq,arm,sound_id,volume,fade,a,b))
            y3.ctimer.wait(0.55,safe(function()
                local before=timestamp()
                if arm=='direct_true' then GameAPI.stop_sound(owner.handle,sound,true)
                elseif arm=='direct_false' then GameAPI.stop_sound(owner.handle,sound,false)
                elseif arm=='sdk_true' then y3.sound.get_by_handle(sound):stop(owner,true)
                else assert(arm=='natural') end
                local after=timestamp()
                record('SOUND_STOP_REQUEST',('seq=%d arm=%s key=%d begin_ns=%d end_ns=%d'):format(
                    seq,arm,sound_id,before,after))
            end))
        end)
        y3.ctimer.wait(3.8,safe(sample))
    end
    y3.ctimer.wait(3,safe(function()
        local state_ok,state=pcall(GameAPI.get_battle_bgm_state)
        local volume_ok,battle_volume=pcall(GameAPI.get_battle_volume)
        record('SOUND_STOP_DEVICE',('state_read=%d battle_enabled=%s volume_read=%d battle_volume=%s counter_ns=%d'):format(
            state_ok and 1 or 0,tostring(state):gsub('%s+','_'),volume_ok and 1 or 0,
            tostring(battle_volume):gsub('%s+','_'),timestamp()))
        sample()
    end))
end
return Probe
