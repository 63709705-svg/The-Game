-- Diagnostic-only. Each local seat alternates the native opening cue between a normal
-- call and a delayed call. The normal feedback manager still owns the voice and can stop it.
local Study = {}

local function now()
    return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp()))))
end

-- The long-observation study starts at an actual midgame reward after two ghosts
-- or a dense natural wave. Every later real offer keeps the same click deadline in both arms.
local exposure
function Study.midgame_gate(read_population)
    exposure = {read=read_population, started=false}
    return function(state)
        local token = ('%s/%s/%s'):format(state.round, state.batch_id, state.reward_id)
        return exposure.token ~= token or now() >= exposure.click_after
    end
end

function Study.new(record, play_native)
    local sequence, queued = 0, nil
    local api = {}
    local function mark(request, stage, extra)
        record('NATURAL_CHOICE_AUDIO', ('stage=%s arm=%s sequence=%d seat=%d token=%s sound=%d counter_ns=%d due_ns=%d %s')
            :format(stage, request.arm, request.sequence, request.seat, request.token, request.key,
                    now(), request.due_ns, extra or ''))
    end
    local function issue(request, owner)
        mark(request, 'native_begin')
        local sound, path, r3, r2 = play_native(owner, request.key, nil, request.volume, false)
        mark(request, 'native_end', ('native=%d path=%s'):format(sound and 1 or 0, path))
        return sound, path, r3, r2
    end
    function api.play(owner, key, volume, token)
        assert(not queued, 'previous queued UI voice was not preempted')
        local tick, online, living, mobs
        if exposure then
            tick, online, living, mobs = exposure.read()
            if not exposure.started and tick >= 2400 and (online - living >= 2 or mobs >= 20) then
                exposure.started = true
            end
            if not exposure.started then return play_native(owner, key, nil, volume, false) end
            exposure.token, exposure.click_after = token, now() + 1400000000
        end
        sequence = sequence + 1
        local seat = owner:get_id()
        local delayed = (seat + sequence) % 2 == 0
        local request = {seat=seat, sequence=sequence, arm=delayed and 'delayed' or 'normal',
                         token=token, key=key, volume=volume,
                         due_ns=now() + (delayed and 450000000 or 0)}
        local detail = exposure and ('combat_tick=%d online=%d living=%d mobs=%d click_after_ns=%d')
            :format(tick, online, living, mobs, exposure.click_after) or nil
        mark(request, 'eligible', detail)
        if not delayed then return issue(request, owner) end
        queued = request
        local proxy = {}
        function proxy:stop(player, immediate)
            if queued == request then
                queued = nil
                mark(request, 'canceled_before_native')
            elseif request.sound then
                if immediate then return require('mifa_feedback').stop_native(player,request.sound) end
                return request.sound:stop(player, immediate)
            end
        end
        return proxy, 'study_deferred', 'unused', 'pending'
    end
    function api.step(owner)
        if not queued or now() < queued.due_ns then return end
        local request = queued
        queued = nil
        assert(owner:get_id() == request.seat, 'local choice audio seat changed')
        request.sound = issue(request, owner)
    end
    return api
end
return Study
