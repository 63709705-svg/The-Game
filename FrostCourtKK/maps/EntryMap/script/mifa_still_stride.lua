local Still={}
local Motion=require 'mifa_motion_sample'
local rule=require('mifa_relics').cards.RL_022
local interval=require('mifa_spell_build').hz*rule.stack_interval_s
local speed_attr='移动速度'

function Still.reanchor(hero,tick)
    Motion.reanchor(hero,hero.still_stride,tick)
end

function Still.state(hero)
    local held=hero and hero.build and hero.build.relics
    local rec=hero and hero.still_stride
    return {owned=held~=nil and held.RL_022==true,stacks=rec and rec.stacks or 0,
        percent=(rec and rec.stacks or 0)*rule.move_per_stack_pct,bonus=rec and rec.bonus or 0,
        still_ticks=rec and rec.still_ticks or 0,moving_ticks=rec and rec.moving_ticks or 0}
end

local function sample(hero,rec,tick)
    local moved=Motion.moved(hero,rec,tick)
    if moved==nil then return end
    if moved then
        rec.still_ticks=0
        if rec.stacks==0 then return end
        rec.moving_ticks=rec.moving_ticks+1
        if rec.moving_ticks==interval then
            rec.moving_ticks=0
            rec.stacks=rec.stacks-1
            return 'moving'
        end
    elseif rec.stacks<rule.max_stacks then
        rec.still_ticks=rec.still_ticks+1
        if rec.still_ticks==interval then
            rec.still_ticks=0
            rec.stacks=rec.stacks+1
            return 'standing'
        end
    end
end

-- Resolve this layer against ordinary speed first. Armor and duo stride then use
-- the updated total downstream. Previous writes from either layer must not feed back.
local function update_speed(hero,rec)
    if rec.stacks==0 and rec.bonus==0 then return end
    if not hero.unit:is_exist() then rec.bonus=0;return end
    local base=hero.unit:get_attr(speed_attr)-rec.bonus-(hero.armor_edge_speed_delta or 0)-(hero.duo_stride_speed_bonus or 0)
    local bonus=math.max(0,base)*rec.stacks*rule.move_per_stack_pct/100
    if math.abs(bonus-rec.bonus)>.001 or (bonus==0 and rec.bonus~=0) then
        hero.unit:add_attr(speed_attr,bonus-rec.bonus,'增益')
        rec.bonus=bonus
    end
end

function Still.sync(world,hero,active,tick)
    local rec=hero.still_stride
    if not active and not rec then return end
    local previous=rec and rec.stacks or 0
    local reason
    if not active then
        rec.stacks,rec.still_ticks,rec.moving_ticks=0,0,0
        hero.still_stride=nil
        reason='cleared'
    elseif not rec then
        rec={stacks=0,still_ticks=0,moving_ticks=0,bonus=0}
        hero.still_stride=rec
        Still.reanchor(hero,world.tick())
        reason='acquired'
    elseif tick then
        reason=sample(hero,rec,tick)
    end
    update_speed(hero,rec)
    if reason then
        local owns=hero.build.relics and hero.build.relics.RL_022
        local pct=rec.stacks*rule.move_per_stack_pct
        hero.build.still_stride_stacks=owns and rec.stacks or nil
        hero.build.still_stride_move_pct=owns and pct or nil
        world.record('STILL_STRIDE',('player=%d reason=%s before_stacks=%d stacks=%d percent=%d still_ticks=%d moving_ticks=%d speed_bonus=%.4f')
            :format(hero.id,reason,previous,rec.stacks,pct,rec.still_ticks,rec.moving_ticks,rec.bonus))
        if world.on_still_stride_change then world.on_still_stride_change(hero.id) end
    end
end

return Still
