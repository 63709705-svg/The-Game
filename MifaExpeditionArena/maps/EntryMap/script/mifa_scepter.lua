-- The first post waits for the moving caster. The second starts the mesh's own ten-second clock.
local Mesh={}
local SPELL='SP_016'
local DELAY,MIN_SPAN=20,120

function Mesh.new(world,combat,can_cast,hit)
    local api,active,serial,paused={},{},0,false
    local view=require('mifa_scepter_view').new()
    api.refresh_view,api.inspect_view=view.refresh,view.inspect
    function api.instances()return {table.unpack(active)} end
    local function tag(g)
        return ('spell=%s cast=%d key=%s source=%d'):format(SPELL,g.id,g.key,g.source.id)
    end
    local function post(g,i,x,y)
        local p=world.point(x,y)
        local n={x=x,y=y,point=p,ordinal=i}
        n.fx=y3.particle.create{type=world.fx,target=p,height=20,scale=.4,time=-1,immediate=true}
        g.posts[i]=n
        view.post(n)
        world.record('SCEPTER_POST',tag(g)..(' post=%d x=%.3f y=%.3f'):format(i,x,y))
        return n
    end
    local function release_post(g,i,reason)
        local n=g.posts[i]
        if not n or not n.fx then return false end
        n.fx:remove();n.fx=nil
        view.remove(n)
        world.record('SCEPTER_POST_END',tag(g)..(' post=%d reason=%s'):format(i,reason))
        return true
    end
    local function unlink(g,reason)
        if not g.link then return end
        g.link:remove();g.link=nil
        view.remove(g)
        world.record('SCEPTER_UNLINK',tag(g)..(' age=%d pulses=%d reason=%s'):format(g.age,g.pulses,reason))
    end
    local function close(g,reason)
        if g.ended then return end
        g.ended=reason
        unlink(g,reason)
        release_post(g,1,reason);release_post(g,2,reason)
        for i,v in ipairs(active) do if v==g then table.remove(active,i);break end end
        world.record('SCEPTER_END',tag(g)..(' age=%d pulses=%d reason=%s'):format(g.age,g.pulses,reason))
    end
    function api.remove_endpoint(g,i,reason)
        if not g or g.ended or not release_post(g,i,reason or 'removed') then return false end
        unlink(g,reason or 'removed')
        if not (g.posts[1] and g.posts[1].fx or g.posts[2] and g.posts[2].fx) then close(g,reason or 'removed') end
        return true
    end
    function api.cast(source)
        if not can_cast(source) then return nil end
        local s=combat.spell_stats(source,SPELL)
        if not s or s.spell_level<1 then return nil end
        serial=serial+1
        local g={id=serial,key=('r%d.sc%d'):format(world.round(),serial),source=source,life=source.life,posts={},
            base=s.damage,radius=s.radius,lifetime=s.lifetime_ticks,snapshot=combat.element_snapshot(source,s),age=0,delay=0,
            pulses=0,last_tick=world.tick(),level=s.spell_level}
        active[#active+1]=g
        world.record('SCEPTER_START',tag(g)..(' base=%.4f half_width=%.3f level=%d'):format(g.base,g.radius,g.level))
        world.actions.hero_cast(source,SPELL,g.key,world.fx)
        local p=source.unit:get_point()
        post(g,1,p:get_x(),p:get_y())
        return g
    end
    local function connect(g)
        local a=g.posts[1]
        local pos=g.source.unit:get_point()
        local x,y=pos:get_x(),pos:get_y()
        if (x-a.x)^2+(y-a.y)^2<1 then
            -- Even an idle hero lays a usable line. At the rim try the opposite side, then either flank.
            local facing=g.source.unit:get_facing()
            for _,turn in ipairs({0,180,90,-90}) do
                local q=pos:get_point_offset_vector(facing+turn,MIN_SPAN)
                if world.layout.contains(q:get_x(),q:get_y(),0) then x,y=q:get_x(),q:get_y();break end
            end
        end
        if (x-a.x)^2+(y-a.y)^2<1 then close(g,'no_space');return end
        local b=post(g,2,x,y)
        g.dx,g.dy=b.x-a.x,b.y-a.y
        g.distance=math.sqrt(g.dx*g.dx+g.dy*g.dy)
        g.angle=math.deg(math.atan(g.dy,g.dx))
        g.factor=math.max(.25,1-math.max(0,g.distance-MIN_SPAN)/960)
        g.damage=g.base*g.factor
        g.link=y3.particle.create{type=101492,target=world.point((a.x+x)/2,(a.y+y)/2),
            height=35,angle=g.angle,scale=1,time=-1,immediate=true}
        g.link:set_scale(g.distance/202,10/202,1)
        view.line(g)
        world.record('SCEPTER_LINK',tag(g)..(' ax=%.3f ay=%.3f bx=%.3f by=%.3f angle=%.3f distance=%.3f factor=%.5f damage=%.4f'):
            format(a.x,a.y,b.x,b.y,g.angle,g.distance,g.factor,g.damage))
    end
    local function pulse(g)
        g.pulses=g.pulses+1
        local a=g.posts[1]
        local receipt=('%s.p%d'):format(g.key,g.pulses)
        world.record('SCEPTER_PULSE',tag(g)..(' age=%d pulse=%d damage=%.4f'):format(g.age,g.pulses,g.damage))
        g.firing=true
        for _,actor in ipairs(combat.spell_targets()) do
            if not g.link or not can_cast(g.source) then break end
            if actor~=g.source and combat.targetable(actor) then
                local p=actor.unit:get_point()
                local rx,ry=p:get_x()-a.x,p:get_y()-a.y
                local t=math.max(0,math.min(1,(rx*g.dx+ry*g.dy)/(g.distance*g.distance)))
                local dx,dy=rx-t*g.dx,ry-t*g.dy
                if dx*dx+dy*dy<=g.radius*g.radius then hit(g,('%s.t%d'):format(receipt,actor.id),actor,g.dx,g.dy) end
            end
        end
        g.firing=false
        if not g.ended and (not combat.alive(g.source) or g.life~=g.source.life) then close(g,'source_dead') end
    end
    function api.step()
        if paused or #active==0 then return end
        for _,g in ipairs(api.instances()) do
            if not g.ended then
                if not combat.alive(g.source) or g.life~=g.source.life then close(g,'source_dead')
                elseif can_cast(g.source) and g.last_tick~=world.tick() then
                    g.last_tick=world.tick()
                    if g.delay<DELAY then
                        g.delay=g.delay+1
                        if g.delay==DELAY then connect(g) end
                    else
                        g.age=g.age+1
                        if g.link and g.age*3//20>g.pulses then pulse(g) end
                        if g.age==g.lifetime then close(g,'expired') end
                    end
                end
            end
        end
    end
    function api.remove(source,reason)
        for i=#active,1,-1 do if not source or active[i].source==source then close(active[i],reason) end end
    end
    function api.clear(reason)
        api.remove(nil,reason);paused=false
        if reason=='reset' or reason=='restart' then serial=0 end
    end
    function api.pause(value)
        paused=value
        for _,g in ipairs(active) do
            local rate=value and 0 or 1
            for _,n in ipairs(g.posts) do if n.fx then n.fx:set_animation_speed(rate) end end
            if g.link then g.link:set_animation_speed(rate) end
        end
    end
    return api
end
return Mesh
