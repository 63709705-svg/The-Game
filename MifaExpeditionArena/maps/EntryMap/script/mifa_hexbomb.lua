-- A throw freezes facing, offense and imprints. Only the first landing spawns child arcs.
local Hex={}
local SPELL='SP_009'
local arcs={
    {name='base',angle=0,distance=360,ticks=12,apex=220,power=1,size=1},
    {name='bounce',angle=0,distance=240,ticks=8,apex=155,power=.75,size=.75},
    {name='left',angle=45,distance=220,ticks=8,apex=125,power=.5,size=.6},
    {name='right',angle=-45,distance=220,ticks=8,apex=125,power=.5,size=.6},
}
local function describe(g)
    return ('spell=%s cast=%d key=%s source=%d'):format(SPELL,g.id,g.key,g.source.id)
end
local function leg_detail(n)
    return describe(n.group)..(' node=%d role=%s age=%d x=%.3f y=%.3f h=%.3f'):
        format(n.ordinal,n.role,n.age,n.x,n.y,n.height)
end
local function shorten(layout,x,y,dx,dy)
    if layout.contains(x+dx,y+dy,0) then return 1 end
    local lo,hi=0,1
    for _=1,18 do
        local f=(lo+hi)*.5
        if layout.contains(x+dx*f,y+dy*f,0) then lo=f else hi=f end
    end
    return lo
end
function Hex.new(world,combat,can_cast,hit)
    local api={}
    local groups,tails,serial,paused={},{},0,false
    local last_step
    local view=require('mifa_hexbomb_view').new()
    api.refresh_view,api.inspect_view=view.refresh,view.inspect
    function api.instances()return {table.unpack(groups)} end
    function api.fx_count()
        local count=#tails
        for _,g in ipairs(groups) do
            for _,n in ipairs(g.nodes) do if n.fx then count=count+1 end end
        end
        return count
    end
    local function release(n)
        if n.fx then n.fx:remove();n.fx=nil;view.remove(n) end
    end
    local function report_end(g)
        world.record('HEXBOMB_END',describe(g)..(' reason=%s impacts=%d hits=%d nodes=%d'):
            format(g.ended,g.impacts,g.hits,#g.nodes))
    end
    local function close(g,reason)
        if g.ended then return end
        g.ended=reason
        for i,v in ipairs(groups) do if v==g then table.remove(groups,i);break end end
        for _,n in ipairs(g.nodes) do
            release(n)
            n.ended=n.ended or reason
        end
        if not g.firing then report_end(g) end
    end
    local function launch(g,ordinal,x,y)
        local cfg=arcs[ordinal]
        local turn=math.rad(cfg.angle)
        local ux=g.dx*math.cos(turn)-g.dy*math.sin(turn)
        local uy=g.dx*math.sin(turn)+g.dy*math.cos(turn)
        local dx,dy=ux*cfg.distance,uy*cfg.distance
        local clipped=shorten(world.layout,x,y,dx,dy)
        local n={id=g.id,key=('%s.n%d'):format(g.key,ordinal),group=g,ordinal=ordinal,role=cfg.name,source=g.source,
            snapshot=g.snapshot,damage=g.damage*cfg.power,radius=g.radius*cfg.size,sx=x,sy=y,x=x,y=y,
            tx=x+dx*clipped,ty=y+dy*clipped,dx=ux,dy=uy,age=0,total=cfg.ticks,apex=cfg.apex,
            start_height=ordinal==1 and 65 or 8,last_tick=world.tick(),hits=0}
        n.height=n.start_height
        local p=world.point(x,y)
        n.point=p
        n.fx=y3.particle.create{type=world.fx,target=p,height=n.height,scale=.55*cfg.size,time=-1,immediate=true}
        if paused then n.fx:set_animation_speed(0) end
        g.nodes[#g.nodes+1]=n
        view.show(n)
        world.record('HEXBOMB_ARC',leg_detail(n)..(' from_x=%.3f from_y=%.3f to_x=%.3f to_y=%.3f ticks=%d apex=%.3f damage=%.3f radius=%.3f'):
            format(x,y,n.tx,n.ty,n.total,n.apex,n.damage,n.radius))
    end
    function api.cast(source)
        if not can_cast(source) then return nil end
        local s=combat.spell_stats(source,SPELL)
        if not s or s.spell_level<1 then return nil end
        local p=source.unit:get_point()
        local x,y=p:get_x(),p:get_y()
        local facing=source.unit:get_facing()
        local fwd=p:get_point_offset_vector(facing,100)
        local dx,dy=x-fwd:get_x(),y-fwd:get_y()
        local length=math.sqrt(dx*dx+dy*dy)
        if length==0 then return nil end
        serial=serial+1
        local g={id=serial,key=('r%d.hx%d'):format(world.round(),serial),source=source,life=source.life,
            x=x,y=y,dx=dx/length,dy=dy/length,damage=s.damage,radius=s.radius,level=s.spell_level,
            split=(s.ranks.AU_076 or 0)>0,bounce=(s.ranks.AU_077 or 0)>0,snapshot=combat.element_snapshot(source,s),
            nodes={},hits=0,impacts=0}
        groups[#groups+1]=g
        world.record('HEXBOMB_START',describe(g)..(' x=%.3f y=%.3f dx=%.5f dy=%.5f facing=%.2f damage=%.3f radius=%.3f level=%d bounce=%d split=%d'):
            format(x,y,g.dx,g.dy,facing,g.damage,g.radius,g.level,g.bounce and 1 or 0,g.split and 1 or 0))
        world.actions.hero_cast(source,SPELL,g.key,world.fx)
        launch(g,1,x,y)
        return g
    end
    local function impact(n)
        local g=n.group
        release(n)
        n.point=world.point(n.x,n.y)
        local fx=y3.particle.create{type=102702,target=n.point,height=8,scale=n.radius/200,time=-1,immediate=true}
        tails[#tails+1]={node=n,fx=fx,last_tick=world.tick(),remaining=5}
        view.impact(n)
        g.impacts,g.firing=g.impacts+1,true
        n.firing=true
        world.record('HEXBOMB_IMPACT',leg_detail(n)..(' radius=%.3f damage=%.3f'):format(n.radius,n.damage))
        for _,actor in ipairs(combat.spell_targets()) do
            if g.ended or not can_cast(g.source) then break end
            if actor~=g.source and combat.targetable(actor) then
                local p=actor.unit:get_point()
                local dx,dy=p:get_x()-n.x,p:get_y()-n.y
                if dx*dx+dy*dy<=n.radius^2 and hit(n,('%s.t%d'):format(n.key,actor.id),actor,dx,dy) then
                    n.hits,g.hits=n.hits+1,g.hits+1
                end
            end
        end
        g.firing,n.firing=false,false
        n.ended='landed'
        if g.ended then report_end(g);return end
        if not combat.alive(g.source) then api.remove(g.source,'source_dead');return end
        if n.ordinal==1 then
            if g.bounce then launch(g,2,n.x,n.y) end
            if g.split then launch(g,3,n.x,n.y);launch(g,4,n.x,n.y) end
        end
        for _,leg in ipairs(g.nodes) do if not leg.ended then return end end
        close(g,'completed')
    end
    function api.step()
        if paused then return end
        local tick=world.tick()
        -- A callback during one impact must not advance its later siblings ahead of that impact.
        if tick==last_step then return end
        last_step=tick
        for i=#tails,1,-1 do
            local tail=tails[i]
            if tail.last_tick~=tick then
                tail.last_tick,tail.remaining=tick,tail.remaining-1
                if tail.remaining==0 then tail.fx:remove();view.remove_impact(tail.node);table.remove(tails,i) end
            end
        end
        if #groups==0 then return end
        for _,g in ipairs(api.instances()) do
            if not g.ended then
                if not combat.alive(g.source) or g.source.life~=g.life then api.remove(g.source,'source_dead')
                elseif can_cast(g.source) then
                    for i=1,#g.nodes do
                        local n=g.nodes[i]
                        if not n.ended and n.last_tick~=tick and can_cast(g.source) then
                            n.age,n.last_tick=n.age+1,tick
                            local f=n.age/n.total
                            n.x,n.y=n.sx+(n.tx-n.sx)*f,n.sy+(n.ty-n.sy)*f
                            n.height=n.start_height*(1-f)+4*n.apex*f*(1-f)
                            if n.age==n.total then impact(n)
                            else
                                n.point=world.point(n.x,n.y)
                                n.fx:set_point(n.point);n.fx:set_height(n.height)
                                view.show(n)
                            end
                        end
                    end
                end
            end
        end
    end
    function api.remove(source,reason)
        for i=#groups,1,-1 do if not source or groups[i].source==source then close(groups[i],reason) end end
        for i=#tails,1,-1 do
            local t=tails[i]
            if not source or t.node.source==source then t.fx:remove();view.remove_impact(t.node);table.remove(tails,i) end
        end
    end
    function api.clear(reason)
        api.remove(nil,reason)
        paused=false
        if reason=='reset' or reason=='restart' then serial,last_step=0,nil end
    end
    function api.pause(value)
        paused=value
        local rate=value and 0 or 1
        for _,g in ipairs(groups) do for _,n in ipairs(g.nodes) do if n.fx then n.fx:set_animation_speed(rate) end end end
        for _,t in ipairs(tails) do t.fx:set_animation_speed(rate) end
    end
    return api
end
return Hex
