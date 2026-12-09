-- A round-owned area with a fixed path, warning, pulse interval and explicit teardown.
local Whirl={radius=165}
function Whirl.new(world,combat)
    local api={}
    local current
    local function remove()
        if current and current.fx then current.fx:remove() end
        current=nil
    end
    function api.clear(reason)
        if current then
            world.record('WHIRL_END',('owner=%d group=%d reason=%s'):format(current.owner.id,current.group,reason))
            remove()
        end
    end
    function api.start(owner,w)
        api.clear('replaced')
        current={owner=owner,group=w.group,x=w.x,y=w.y,dx=w.dx,dy=w.dy,radius=Whirl.radius,start=world.tick(),last_hit={}}
        current.fx=y3.particle.create{type=100511,target=world.point(w.x,w.y),scale=1.65,height=32,time=-1,immediate=true}
    end
    function api.step(tick,hit)
        local w=current
        if not w then return end
        local age=tick-w.start
        if age>=64 or not combat.alive(w.owner) then api.clear('expired');return end
        local vx,vy=w.dx*5,w.dy*5
        local t,wall=require('mifa_spitter').first_terrain(world.layout,w.x,w.y,vx,vy,32)
        if wall then vx,vy=0,0 end
        w.x,w.y=w.x+vx,w.y+vy
        if w.fx then w.fx:set_point(world.point(w.x,w.y)) end
        for _,h in ipairs(combat.heroes()) do
            local p=h.unit:get_point()
            if combat.targetable(h) and (p:get_x()-w.x)^2+(p:get_y()-w.y)^2<=w.radius^2 and
                (not w.last_hit[h.id] or tick-w.last_hit[h.id]>=16) then
                w.last_hit[h.id]=tick
                hit(w.owner,h,7,w.group,'whirl')
            end
        end
    end
    function api.state() return current end
    return api
end
return Whirl
