-- Compare native positions on the same 0.001 cm grid for movement-based relics.
local Motion={}
local function point(hero)
    local p=hero.unit:get_point()
    return math.floor(p:get_x()*1000+.5),math.floor(p:get_y()*1000+.5)
end

function Motion.reanchor(hero,rec,tick)
    if rec and hero.unit:is_exist() then
        rec.x,rec.y=point(hero)
        rec.tick=tick
    end
end

function Motion.moved(hero,rec,tick)
    if rec.tick==tick then return nil end
    local x,y=point(hero)
    local moved=x~=rec.x or y~=rec.y
    rec.x,rec.y,rec.tick=x,y,tick
    return moved
end

return Motion
