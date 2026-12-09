-- Controlled display timing in the four-seat diagnostic room.
local Probe={}

local function mark(world,stage,id)
    world.record('GHOST_OUTLINE_PROBE',('stage=%s player=%d counter_ns=%s')
        :format(stage,id,tostring(python.debug_ns_timestamp())))
end

function Probe.camp(world,wait)
    local hero=assert(world.combat.hero(1),'missing first camp hero')
    local unit=hero.unit
    wait(60)
    unit:set_outlined_color(112,229,255)
    for _=1,2 do
        mark(world,'camp_on',1)
        unit:set_outline_visible(true)
        wait(35)
        mark(world,'camp_off',1)
        unit:set_outline_visible(false)
        wait(35)
    end
end

function Probe.defer(world,hero,avatar)
    mark(world,'ghost_without_outline',hero.id)
    y3.timer.wait(1.25,function()
        if hero.ghost_unit~=avatar or not avatar:is_exist() then
            mark(world,'retired_before_outline',hero.id)
            return
        end
        mark(world,'ghost_outline_on',hero.id)
        avatar:set_outline_visible(true)
    end)
end

return Probe
