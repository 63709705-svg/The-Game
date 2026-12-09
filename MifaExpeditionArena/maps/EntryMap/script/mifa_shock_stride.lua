-- RL_010 counts effective battle ticks. Keep its own delta separate from
-- other relics so a speed change or an expiry removes only this contribution.
local Shock={}
local Relics=require 'mifa_relics'
local hz=require('mifa_spell_build').hz

function Shock.state(hero)
    local state=hero and hero.shock_stride
    return {bonus=state and state.bonus or 0,expires=state and state.expires or 0,
        ready_at=state and state.ready_at or 0}
end

function Shock.trigger(world,hero,key)
    local tick=world.tick()
    local state=hero.shock_stride
    if state and tick<state.ready_at then return false end
    local rule=Relics.cards.RL_010
    state=state or {bonus=0}
    state.expires=tick+rule.duration_s*hz
    state.ready_at=tick+rule.cooldown_s*hz
    hero.shock_stride=state
    world.record('SHOCK_STRIDE_TRIGGER',('player=%d key=%s expires=%d ready_at=%d')
        :format(hero.id,key,state.expires,state.ready_at))
    return true
end

function Shock.sync(world,hero,clear,alive)
    local state=hero.shock_stride
    if not state then return false end
    local tick=world.tick()
    local active=not clear and alive and tick<state.expires
    local unit=hero.unit
    local bonus=0
    if active and unit:is_exist() then
        local later=(hero.risk_stride_bonus or 0)+(hero.still_stride and hero.still_stride.bonus or 0)
            +(hero.armor_edge_speed_delta or 0)+(hero.duo_stride_speed_bonus or 0)
        bonus=math.max(0,unit:get_attr('移动速度')-state.bonus-later)*Relics.cards.RL_010.move_pct/100
    end
    if not alive then state.expires=0 end
    if clear or tick>=state.ready_at then hero.shock_stride=nil end
    local changed=math.abs(bonus-state.bonus)>.001 or bonus==0 and state.bonus~=0
    if changed then
        if unit:is_exist() then unit:add_attr('移动速度',bonus-state.bonus,'增益') end
        state.bonus=bonus
        hero.build.shock_stride_move_pct=active and Relics.cards.RL_010.move_pct or nil
        world.record('SHOCK_STRIDE_SPEED',('player=%d percent=%d bonus=%.6f'):format(hero.id,hero.build.shock_stride_move_pct or 0,bonus))
        if world.on_shock_stride_change then world.on_shock_stride_change(hero.id) end
    end
    return changed
end

return Shock
