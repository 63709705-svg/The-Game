-- A growing field belongs to one successful beam lock. It shares its owner's damage window.
local cfg=require('mifa_spell_build').beam_aura
local contains=require('mifa_area_spells').contains
local Aura={}
local SWIRL=102533

local function detail(lock,a)
    return ('source=%d slot=%d target=%d key=%s spell=SP_001 tag=AU_062 x=%.3f y=%.3f radius=%.3f age=%d')
        :format(lock.source.id,lock.slot,lock.target.id,lock.key,a.x,a.y,a.radius,a.age)
end

function Aura.new(world,combat,can_cast,hit)
    local api={}
    function api.close(lock,reason)
        local a=lock.aura
        if not a then return end
        lock.aura=nil
        a.ended=reason
        a.fx:remove()
        a.fx=nil
        world.record('AURA_END',detail(lock,a)..' reason='..reason)
    end
    function api.update(lock,active_tick)
        local a=lock.aura
        if not a then return end
        if active_tick and a.last_tick~=world.tick() then
            a.last_tick=world.tick()
            a.age=a.age+1
            local size=cfg.start_radius+(cfg.max_radius-cfg.start_radius)*math.min(a.age,cfg.growth_ticks)/cfg.growth_ticks
            if size~=a.radius then
                a.radius=size
                local scale=size/600
                a.fx:set_scale(scale,scale,scale)
            end
        end
        if a.x~=lock.tx or a.y~=lock.ty then
            a.x,a.y=lock.tx,lock.ty
            a.fx:set_point(world.point(a.x,a.y))
        end
    end
    function api.pulse(lock,key,damage,window)
        local a=lock.aura
        if not a then
            a={x=lock.tx,y=lock.ty,radius=cfg.start_radius,age=0,last_tick=world.tick()}
            a.fx=y3.particle.create{type=SWIRL,target=world.point(a.x,a.y),height=4,scale=a.radius/600,time=-1,immediate=true}
            lock.aura=a
            world.record('AURA_START',detail(lock,a))
        end
        a.pulse,a.damage=lock.pulses,damage
        if world.beam_view then world.beam_view.track(lock) end
        world.record('AURA_PULSE',detail(lock,a)..(' pulse=%d hitkey=%s damage=%.3f'):format(a.pulse,key,damage))
        window.targets=window.targets or combat.enemies()
        for _,target in ipairs(window.targets) do
            if a.ended or not can_cast(lock.source) then break end
            if not window.blocked[target] and combat.targetable(target) and contains(a,target,a.radius) then
                local receipt=key..'.a.t'..target.id
                if hit(lock,receipt,target,damage) then window.blocked[target]=true end
            end
        end
    end
    return api
end

return Aura
