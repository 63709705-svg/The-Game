-- All rescue durations use the shared 20 Hz battle clock. The ring follows its ghost.
local Rescue = {}
local HZ = require('mifa_spell_build').hz
local Relics = require 'mifa_relics'
local RADIUS, REQUIRED, SHIELD = 240, 3 * HZ, HZ
-- MP_001's connectivity survey uses 50 cm of hero clearance around walls and rocks.
local HERO_CLEARANCE_CM = 50

function Rescue.new(world, combat)
    local api = {}
    local remaining, meters, shields = 2, {}, {}
    local pending_power

    local function target(id)
        local h = combat.hero(id)
        if h and h.ghost and h.death_recorded and not h.departed and h.player:is_alive()
            and h.ghost_unit and h.ghost_unit:is_exist() and h.ghost_unit:is_alive() then
            return h
        end
    end

    function api.state()
        local targets = {}
        for id = 1, 4 do
            local h = target(id)
            if h then
                local meter = meters[id]
                local p = h.ghost_unit:get_point()
                targets[id] = {id=id, unit=h.ghost_unit, x=p:get_x(), y=p:get_y(),
                    progress=meter and meter.progress or 0, helpers=meter and meter.helpers or 0}
            end
        end
        return {remaining=remaining, radius=RADIUS, required=REQUIRED, shield_ticks=SHIELD, targets=targets}
    end

    local function interrupt(id, why)
        local meter = meters[id]
        if not meter then return end
        meters[id] = nil
        world.record('RESCUE_INTERRUPTED', ('player=%d progress=%d reason=%s'):format(id, meter.progress, why))
    end

    local function end_shield(id)
        local shield = shields[id]
        if not shield then return end
        shields[id] = nil
        if shield.unit:is_exist() then shield.unit:remove_state('无敌') end
        world.record('RESCUE_SHIELD_END', 'player=' .. id)
    end

    function api.leave(id)
        interrupt(id, 'left')
        end_shield(id)
    end

    function api.on_revive(id)
        -- Native test and scripted revives also clear the meter for the previous life.
        meters[id] = nil
    end

    function api.expire_shields()
        for id = 1, 4 do
            if shields[id] and world.tick() >= shields[id].expires then end_shield(id) end
        end
    end

    -- Fixed point coordinates from the native API carry small float conversion errors.
    -- Round to 0.001 cm like shared XP, so both sides agree exactly on the drawn boundary.
    local function coord(x)
        return math.floor(x * 1000 + 0.5)
    end

    local function helpers_at(living, center)
        local x, y = coord(center:get_x()), coord(center:get_y())
        local seats = {}
        for _, h in ipairs(living) do
            if combat.alive(h) then
                local p = h.unit:get_point()
                local dx, dy = coord(p:get_x()) - x, coord(p:get_y()) - y
                if dx*dx + dy*dy <= (RADIUS*1000)^2 then seats[#seats+1] = h.id end
            end
        end
        return seats
    end

    -- Only a successful native revival can open a receipt. Consume it before issuing any grants.
    function api.settle_power(id)
        local receipt=pending_power
        if not receipt or receipt.id~=id then return false,'no_pending_rescue' end
        pending_power=nil
        for _,seat in ipairs(receipt.helpers) do
            local helper=combat.hero(seat)
            local build=helper.build
            if build and build.relics and build.relics.RL_011 then
                local rule=Relics.cards.RL_011
                local stacks=(build.rescue_power_stacks or 0)+1
                build.rescue_power_stacks=stacks
                world.record('RELIC_RESCUE_POWER',('receipt=%s player=%d rescued=%d stacks=%d damage_pct=%d crit_damage_pct=%d')
                    :format(id,seat,receipt.target,stacks,stacks*rule.damage_per_revive_pct,stacks*rule.crit_damage_per_revive_pct))
                if world.on_rescue_power_change then world.on_rescue_power_change(seat) end
            end
        end
        return true,'settled'
    end

    local function land_at_ghost(unit, center)
        -- Native reborn snaps even open ground to a navigation cell. MP_001's static
        -- blockers are exactly the walls and rock circles installed from this layout.
        local x, y = center:get_x(), center:get_y()
        local pad = HERO_CLEARANCE_CM
        if not world.layout.contains(x,y,pad) then return 'native' end
        for _, rock in ipairs(world.layout.obstacles) do
            if (x-rock.x)^2 + (y-rock.y)^2 <= (rock.radius+pad)^2 then return 'native' end
        end
        unit:set_point(center, false)
        return 'ghost'
    end

    function api.step()
        if remaining == 0 then return end
        -- Capture the original survivors once. A newly rescued seat cannot assist another
        -- target retroactively in the same tick. Seat order breaks ties for the last charge.
        local living = {}
        for seat = 1, 4 do
            local helper = combat.hero(seat)
            if combat.alive(helper) then living[#living+1] = helper end
        end
        for id = 1, 4 do
            local h = target(id)
            if h and remaining > 0 then
                local center = h.ghost_unit:get_point()
                local seats = helpers_at(living, center)
                local helpers = #seats
                if helpers == 0 then
                    interrupt(id, 'empty')
                else
                    local meter = meters[id] or {progress=0}
                    meters[id] = meter
                    meter.helpers, meter.progress = helpers, math.min(meter.progress + 1, REQUIRED)
                    if meter.progress == 1 then
                        world.record('RESCUE_START', ('player=%d life=%d helpers=%d radius=%d')
                            :format(id,h.life,helpers,RADIUS))
                    end
                    local old_life=h.life
                    if meter.progress == REQUIRED and combat.revive(h, center) then
                        remaining = remaining - 1
                        local landing = land_at_ghost(h.unit, center)
                        if combat.reanchor_still_stride then combat.reanchor_still_stride(h) end
                        local actual = h.unit:get_point()
                        h.unit:set_hp(h.unit:get_attr('最大生命') * 0.5)
                        if combat.health_changed then combat.health_changed(h) end
                        h.unit:add_state('无敌')
                        local expires = world.tick() + SHIELD
                        shields[id] = {unit=h.unit, expires=expires}
                        local receipt=('r%d.rescue.p%d.l%d'):format(h.round,id,old_life)
                        world.record('RESCUE_COMPLETE', ('player=%d life=%d helpers=%d remaining=%d hp=%.2f shield_until=%d requested_x=%.2f requested_y=%.2f x=%.2f y=%.2f landing=%s old_life=%d seats=%s receipt=%s')
                            :format(id,h.life,helpers,remaining,h.unit:get_hp(),expires,center:get_x(),center:get_y(),actual:get_x(),actual:get_y(),landing,old_life,table.concat(seats,','),receipt))
                        pending_power={id=receipt,target=id,helpers=seats}
                        api.settle_power(receipt)
                        if world.on_rescue then world.on_rescue(h, remaining) end
                    end
                end
            end
        end
        if remaining == 0 then
            for id = 1, 4 do interrupt(id, 'exhausted') end
        end
    end

    function api.finish()
        for id = 1, 4 do
            interrupt(id, 'round_ended')
            end_shield(id)
        end
    end

    function api.reset()
        api.finish()
        remaining = 2
    end
    return api
end

return Rescue
