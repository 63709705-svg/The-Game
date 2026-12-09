-- Use the same projected steel blade and hilt as the rotating blade, once for each moving dagger.
local Blade=require 'mifa_orbit_view'
local View={}
function View.new()
    local api,active={},{}
    function api.show(b)
        local g=active[b.key]
        if not g then
            g={view=Blade.new(),pose={id=b.id,source=b.source,inner_radius=0}}
            active[b.key]=g
        end
        local pose=g.pose
        pose.age,pose.angle=b.age,b.angle
        pose.radius,pose.half_width=b.radius*3.2,b.radius*.44
        pose.cx,pose.cy=b.x-pose.radius*.5*b.dx,b.y-pose.radius*.5*b.dy
        g.view.show(pose)
    end
    function api.refresh() for _,g in pairs(active) do g.view.refresh() end end
    function api.pause(value) for _,g in pairs(active) do g.view.pause(value) end end
    function api.hide(b)
        local g=active[b.key]
        if g then g.view.hide(g.pose);active[b.key]=nil end
    end
    function api.inspect(b)
        local g=b and active[b.key]
        return g and g.view.inspect(b.source.id)
    end
    return api
end
return View
