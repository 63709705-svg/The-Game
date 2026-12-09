-- Local key state is sent as a complete mask. Only the engine-reported sender owns the unit.
local Movement = {}
local ORDER_TICKS, HZ, DEFAULT_LOOKAHEAD = 5,20,96
local bits = {W=1, A=2, S=4, D=8}
local keys = {'W','A','S','D'}
local function axis(mask, positive, negative)
    return ((mask & positive) ~= 0 and 1 or 0) - ((mask & negative) ~= 0 and 1 or 0)
end

function Movement.new(ctx)
    local m = {}
    local intents = {}
    -- The following variables are per-client input state. Simulation reads only intents.
    local mask, sequence, local_source, last_heading = 0, 0, 'hardware', 0
    local text_focus, checked_tick, missing = false, 0, {}
    local paused, epoch = false, 0
    local function send(refresh)
        if ctx.round() == 0 or ctx.mode() ~= 'manual' then return end
        y3.player.with_local(function(client)
            local id = client:get_id()
            if not ctx.hero(id) then return end
            local right, up = axis(mask,bits.D,bits.A), axis(mask,bits.W,bits.S)
            local wx, wy = ctx.camera.ground_direction(right,up)
            local heading = (right == 0 and up == 0) and 0 or math.floor(math.deg(math.atan(wy,wx))+0.5)%360
            local intent = intents[id]
            local timeout_tick
            if intent and intent.timeout_tick and local_source == 'hardware' then
                -- Re-arm only after the owner sees this stop and confirms every held key on the device.
                for _,key in ipairs(keys) do
                    if (mask & bits[key]) ~= 0 and not client:is_key_pressed(key) then return end
                end
                timeout_tick = intent.timeout_tick
                sequence = math.max(sequence,intent.seq+1)
                if refresh and heading ~= last_heading then sequence = sequence+1 end
                refresh = false
            elseif refresh and heading ~= last_heading then
                sequence = sequence+1
                refresh = false
            end
            -- Injected edges have no hardware watchdog; only send additional packets if the lens turns.
            if refresh and local_source == 'injected' then return end
            last_heading = heading
            y3.sync.send('mifa_move_intent', {round=ctx.round(), epoch=epoch, seq=sequence,
                mask=mask, heading=heading, source=local_source, refresh=refresh, timeout_tick=timeout_tick})
        end)
    end
    function m.set_local_key(key, down, source)
        local bit = bits[key]
        if paused or not bit or type(down) ~= 'boolean' or ctx.mode() ~= 'manual' or ctx.round() < 1 then return end
        if source ~= 'hardware' and (source ~= 'injected' or not ctx.test) then return end
        if text_focus and down then return end
        local next_mask = down and (mask | bit) or (mask & ~bit)
        if next_mask == mask then return end
        mask, sequence, local_source = next_mask, sequence+1, source
        checked_tick, missing[key] = ctx.tick(), nil
        send(false)
    end
    local function clear_keys()
        if mask ~= 0 then
            mask, sequence = 0, sequence+1
            send(false)
        end
        missing = {}
    end
    function m.set_local_text_focus(active)
        clear_keys()
        text_focus = active == true
    end
    function m.reset()
        intents = {}
        paused, epoch = false, 0
        mask, sequence, text_focus, checked_tick, missing, last_heading = 0, 0, false, 0, {}, 0
    end
    function m.set_paused(value)
        if paused==value then return end
        paused=value
        epoch=epoch+1
        intents,mask,missing={},0,{}
    end
    local function drive(hero, intent)
        local pos = hero:get_point()
        -- move_to_pos applies this unit's normal speed, pathfinding and locomotion animation.
        -- Every peer consumes the same heading from the owner, with the same step for diagonals.
        local angle = math.rad(intent.heading)
        local speed=hero:get_attr('移动速度')
        local lookahead=DEFAULT_LOOKAHEAD
        -- A fast build can reach 96 cm before the next order. Leave one native tick in reserve.
        if speed*ORDER_TICKS/HZ>lookahead then lookahead=speed*(ORDER_TICKS+1)/HZ end
        hero:move_to_pos(y3.point.create(pos:get_x()+lookahead*math.cos(angle), pos:get_y()+lookahead*math.sin(angle)))
        intent.next_order = ctx.tick()+ORDER_TICKS
    end
    -- Synchronous ingress. Use the Player supplied by onSync; packets never select a player ID.
    function m.apply_intent(source_player, data)
        if paused or type(data) ~= 'table' or data.round ~= ctx.round() or (data.epoch or 0)~=epoch or ctx.mode() ~= 'manual' then return end
        local id = source_player:get_id()
        local hero = ctx.hero(id)
        if not hero or not source_player:is_alive() or not hero:is_alive() then return end
        if math.type(data.seq) ~= 'integer' or data.seq < 1 or math.type(data.mask) ~= 'integer'
            or data.mask < 0 or data.mask > 15 or math.type(data.heading) ~= 'integer'
            or data.heading < 0 or data.heading >= 360 then return end
        if data.source ~= 'hardware' and (data.source ~= 'injected' or not ctx.test) then return end
        if data.timeout_tick~=nil and (data.source~='hardware' or math.type(data.timeout_tick)~='integer' or data.refresh) then return end
        if ctx.test and ctx.drop_test_move_heartbeat and data.source=='hardware'
            and (data.refresh or (data.timeout_tick~=nil and data.mask~=0)) and ctx.drop_test_move_heartbeat(id) then return end
        local prev = intents[id]
        if data.refresh then
            if prev and prev.seq == data.seq and prev.mask == data.mask and prev.heading == data.heading and prev.source == data.source then
                prev.last_seen = ctx.tick()
            end
            return
        end
        if prev and data.seq <= prev.seq then return end
        local dx, dy = axis(data.mask, bits.D, bits.A), axis(data.mask, bits.W, bits.S)
        local moving = dx ~= 0 or dy ~= 0
        local expired = prev and prev.timeout_tick
        if data.source == 'hardware' then
            if expired and data.timeout_tick ~= expired then return end
            -- The owner can send a new key edge while its recovery acknowledgement is still in flight.
            if data.timeout_tick and not expired and (not prev or data.timeout_tick~=prev.recovered_tick) then return end
        end
        local intent = {dx=dx,dy=dy,mask=data.mask,heading=data.heading,seq=data.seq,source=data.source,
            recovered_tick=data.timeout_tick,last_seen=ctx.tick(),next_order=0}
        intents[id] = intent
        if (not moving or data.source=='injected') and ctx.cancel_move_guide_intent then
            ctx.cancel_move_guide_intent(id)
        end
        -- A release stops only keyboard movement. With no held keys right-click retains its order.
        if dx == 0 and dy == 0 then
            if (prev and (prev.dx ~= 0 or prev.dy ~= 0)) or data.mask ~= 0 then hero:stop() end
        elseif not prev or prev.dx ~= dx or prev.dy ~= dy or prev.heading ~= data.heading then
            if data.source=='hardware' and ctx.on_hardware_move_intent then ctx.on_hardware_move_intent(id,hero) end
            drive(hero, intent)
        else
            intent.next_order = prev.next_order
        end
        if expired and moving and data.source=='hardware' then
            ctx.record('INPUT_RECOVER',('player=%d seq=%d timeout_tick=%d'):format(id,data.seq,data.timeout_tick))
        end
        local event = prev and prev.mask == data.mask and prev.heading ~= data.heading and 'INPUT_TURN' or 'INPUT'
        ctx.record(event, ('player=%d seq=%d dx=%d dy=%d mask=%d source=%s heading=%d')
            :format(id, data.seq, dx, dy, data.mask, data.source, data.heading))
    end
    function m.step()
        for _, id in ipairs(ctx.roster()) do
            local intent = intents[id]
            if intent and (intent.dx ~= 0 or intent.dy ~= 0) then
                local hero = ctx.hero(id)
                if not hero or not hero:is_alive() then
                    intent.dx, intent.dy = 0, 0
                elseif intent.source == 'hardware' and ctx.tick()-intent.last_seen >= 24 then
                    hero:stop()
                    intent.dx, intent.dy, intent.mask = 0, 0, 0
                    intent.timeout_tick = ctx.tick()
                    if ctx.cancel_move_guide_intent then ctx.cancel_move_guide_intent(id) end
                    ctx.record('INPUT_TIMEOUT', ('player=%d seq=%d'):format(id,intent.seq))
                elseif ctx.tick() >= intent.next_order then
                    drive(hero, intent)
                end
            end
        end
    end

    y3.sync.onSync('mifa_move_intent', function(data, source_player) m.apply_intent(source_player, data) end)
    for _, key in ipairs(keys) do
        y3.game:event('本地-键盘-按下', key, function() m.set_local_key(key, true, 'hardware') end)
        y3.game:event('本地-键盘-抬起', key, function() m.set_local_key(key, false, 'hardware') end)
    end
    y3.game:event('本地-键盘-按下', 'ENTER', function() m.set_local_text_focus(not text_focus) end)
    y3.game:event('本地-键盘-按下', 'ESCAPE', function() m.set_local_text_focus(false) end)
    for _, key in ipairs({'LALT','R_ALT','LWIN','TAB'}) do
        y3.game:event('本地-键盘-按下', key, clear_keys)
    end
    y3.game:event('玩家-发送消息', function(_, data)
        y3.player.with_local(function(client)
            if client:get_id() == data.player:get_id() then m.set_local_text_focus(false) end
        end)
    end)
    -- The key latch confirms physical input and recovers missed key-up. Only synchronized intents move units.
    -- A client that stops pumping events cannot leave a running movement order indefinitely.
    y3.config.sync.key = true
    y3.ctimer.loop(0.2, function()
        if mask == 0 then return end
        if local_source == 'injected' then send(true); return end
        y3.player.with_local(function(client)
            for _, key in ipairs(keys) do
                if (mask & bits[key]) ~= 0 and ctx.tick()-checked_tick >= 6 then
                    if client:is_key_pressed(key) then missing[key] = nil
                    elseif missing[key] then m.set_local_key(key, false, 'hardware')
                    else missing[key] = true end
                end
            end
            if mask ~= 0 then send(true) end
        end)
    end)
    return m
end
return Movement
