-- Four independent local drivers share the normal WASD input and Y3 networking path.
-- Only enabled by the explicit playtest option; no Windows keyboard events are generated.
local Test = {}
local keys = {'W', 'A', 'S', 'D'}
local clockwise = {W='D', D='S', S='A', A='W'}

local function rotated(chord, turns)
    local result = chord
    for _ = 1, turns do result = result:gsub('[WASD]', clockwise) end
    return result
end

local function stages()
    local list = {}
    local function add(name, span, get)
        local masks = {}
        for id=1,4 do masks[id] = get(id) end
        list[#list+1] = {name=name, span=span, masks=masks}
    end
    -- Pair opposing routes so each actor stays close to its actual spawn and the target.
    for _, chord in ipairs({'D','A','W','S','DW','AS','AW','DS'}) do
        add('direction', 20, function(id) return rotated(chord, id-1) end)
    end
    add('opposite', 20, function(id) return id%2==1 and 'AD' or 'WS' end)
    add('opposite', 20, function(id) return id%2==1 and 'WS' or 'AD' end)
    add('released', 20, function() return '-' end)
    -- Give each caster a turn closest to the same live target. Other players keep normal attacks.
    for focus=1,4 do
        add('approach', 30, function(id) return id==focus and 'W' or 'S' end)
        add('pass', 20, function(id) return id==focus and 'D' or 'A' end)
        add('return', 20, function(id) return id==focus and 'A' or 'D' end)
        add('home', 30, function(id) return id==focus and 'S' or 'W' end)
    end
    add('released', 16, function() return '-' end)
    return list
end

function Test.start(ctx)
    local plan = stages()
    local id, started_round, base, previous_tick, stage_index, stage_start, finished
    local held = {}
    y3.player.with_local(function(client) id = client:get_id() end)
    local clock
    clock = y3.timer.loop(0.05, function()
        if finished or ctx.mode() ~= 'manual' or ctx.round() < 1 or not ctx.hero(id) then return end
        local t = ctx.tick()
        if t == previous_tick then return end
        previous_tick = t
        if not started_round then
            if t < 8 then return end
            local ids = ctx.roster()
            started_round, base, stage_index = ctx.round(), t, 0
            ctx.record('WASD_BEGIN', ('driver=local_handler_injection session=%s roster=%s stages=%d')
                :format(tostring(ctx.session), table.concat(ids, ','), #plan))
        end
        if ctx.round() ~= started_round then
            finished = true
            clock:remove()
            return
        end
        if stage_index == 0 or t >= stage_start + plan[stage_index].span then
            stage_index, stage_start = stage_index + 1, t
            local s = plan[stage_index]
            if not s then
                ctx.record('WASD_END', ('driver=local_handler_injection elapsed=%d stages=%d'):format(t-base, #plan))
                finished = true
                clock:remove()
                return
            end
            ctx.record('WASD_STAGE', ('stage=%d kind=%s span=%d p1=%s p2=%s p3=%s p4=%s')
                :format(stage_index, s.name, s.span, s.masks[1],s.masks[2],s.masks[3],s.masks[4]))
            local chord = s.masks[id]
            for _, down in ipairs({false,true}) do
                for _, key in ipairs(keys) do
                    local want = chord:find(key, 1, true) ~= nil
                    if want == down and want ~= (held[key] == true) then
                        held[key] = want
                        ctx.record('WASD_EDGE', ('stage=%d player=%d key=%s down=%d source=injected')
                            :format(stage_index,id,key,down and 1 or 0))
                        ctx.set_local_key(key, down, 'injected')
                    end
                end
            end
        end
        -- Sampling is read-only and uses the replicated Y3 actors, not the requested chord.
        if (t-stage_start)%2 == 0 then
            for _, other in ipairs(ctx.roster()) do
                local unit = ctx.hero(other)
                local p = unit:get_point()
                ctx.record('WASD_POS', ('stage=%d player=%d x=%.2f y=%.2f'):format(stage_index,other,p:get_x(),p:get_y()))
            end
        end
    end)
end

return Test
