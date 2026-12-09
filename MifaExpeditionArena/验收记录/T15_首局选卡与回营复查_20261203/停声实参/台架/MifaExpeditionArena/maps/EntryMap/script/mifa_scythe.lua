local Scythe={}
local SPELL='SP_020'
local LIFE,TURN,REHIT=60,20,10
local STEP=2*math.pi/TURN
local function pos(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end
local function nearest2(x,y,tx,ty)
    local dx,dy=tx-x,ty-y
    local len=dx*dx+dy*dy
    local t=len>0 and math.max(0,math.min(1,-(x*dx+y*dy)/len)) or 0
    return (x+t*dx)^2+(y+t*dy)^2
end
-- A linearly moving target in the holder's frame versus the rotating blade disk.
-- On each interval the chord's furthest deviation from the real arc is its sagitta.
local function swept(radius,width,a,b,x,y,tx,ty)
    width=width+.001 -- centimetres, so native fixed-point rounding preserves a closed contact boundary
    if nearest2(x,y,tx,ty)>(radius+width)^2 or math.max(x*x+y*y,tx*tx+ty*ty)<(radius-width)^2 then return false end
    local function at(f)
        local angle=a+(b-a)*f
        return x+(tx-x)*f-radius*math.cos(angle),y+(ty-y)*f-radius*math.sin(angle)
    end
    local function overlap(lo,hi,lx,ly,rx,ry)
        local d=math.sqrt(nearest2(lx,ly,rx,ry))
        local sag=radius*(1-math.cos((b-a)*(hi-lo)*.5))
        if d>width+sag then return false end
        if d<=width-sag or sag<=.001 then return true end
        local mid=(lo+hi)*.5
        local mx,my=at(mid)
        return overlap(lo,mid,lx,ly,mx,my) or overlap(mid,hi,mx,my,rx,ry)
    end
    local lx,ly=at(0)
    local rx,ry=at(1)
    return overlap(0,1,lx,ly,rx,ry)
end
local function tag(g)
    return ('spell=%s cast=%d key=%s source=%d age=%d'):format(SPELL,g.id,g.key,g.source.id,g.age)
end
function Scythe.new(world,combat,can_cast,hit)
    local api,groups,serial,paused={},{},0,false
    local view=require('mifa_scythe_view').new()
    api.refresh_view,api.inspect_view=view.refresh,view.inspect
    function api.instances()return {table.unpack(groups)} end
    local function close(g,reason)
        if g.ended then return end
        g.ended=reason
        for i,v in ipairs(groups) do if v==g then table.remove(groups,i);break end end
        if g.fx then g.fx:remove();g.fx=nil end
        view.remove(g)
        g.targets={}
        world.record('SCYTHE_END',tag(g)..' reason='..reason)
    end
    local function pose(g)
        g.cx,g.cy=pos(g.source)
        g.angle=g.start_angle+g.age*STEP
        g.x,g.y=g.cx+g.radius*math.cos(g.angle),g.cy+g.radius*math.sin(g.angle)
        local p=world.point(g.x,g.y)
        if g.fx then g.fx:set_point(p)
        else g.fx=y3.particle.create{type=world.fx,target=p,height=36,scale=.32,time=-1,immediate=true} end
        view.track(g)
    end
    local function sample(g,last_x,last_y,last_angle)
        g.firing=true
        for _,t in ipairs(combat.spell_targets()) do
            if g.ended or not can_cast(g.source) then break end
            if t~=g.source and combat.targetable(t) then
                local tx,ty=pos(t)
                local x,y=tx-g.cx,ty-g.cy
                local s=g.targets[t.id]
                local px,py,a=x,y,g.angle
                if s and s.seen==g.age-1 then px,py,a=s.x-last_x,s.y-last_y,last_angle end
                if not s then s={};g.targets[t.id]=s end
                s.x,s.y,s.seen=tx,ty,g.age
                if (not s.last or g.age-s.last>=REHIT) and swept(g.radius,g.width,a,g.angle,px,py,x,y) then
                    s.last=g.age
                    local key=('%s.a%d.t%d'):format(g.key,g.age,t.id)
                    if hit(g,key,t,x,y) then world.record('SCYTHE_HIT',tag(g)..(' target=%d hitkey=%s'):format(t.id,key)) end
                end
            end
        end
        g.firing=false
        if not g.ended and (not combat.alive(g.source) or g.life~=g.source.life) then close(g,'source_dead') end
    end
    function api.cast(source)
        if not can_cast(source) then return nil end
        local s=combat.spell_stats(source,SPELL)
        if not s or s.spell_level<1 then return nil end
        local snapshot=combat.element_snapshot(source,s)
        serial=serial+1
        local g={id=serial,key=('r%d.sy%d'):format(world.round(),serial),source=source,life=source.life,age=0,
            radius=s.radius,width=s.radius*18/100,damage=s.damage,snapshot=snapshot,targets={},last_tick=world.tick(),
            start_angle=math.atan(snapshot.facing_dy,snapshot.facing_dx),level=s.spell_level}
        groups[#groups+1]=g
        pose(g)
        world.record('SCYTHE_START',tag(g)..(' level=%d damage=%.3f radius=%.3f width=%.3f start_angle=%.6f'):
            format(g.level,g.damage,g.radius,g.width,g.start_angle))
        world.actions.hero_cast(source,SPELL,g.key,world.fx)
        sample(g,g.cx,g.cy,g.angle)
        return g
    end
    function api.step()
        if paused or #groups==0 then return end
        for _,g in ipairs(api.instances()) do
            if not g.ended then
                if not combat.alive(g.source) or g.source.life~=g.life then close(g,'source_dead')
                elseif can_cast(g.source) and g.last_tick~=world.tick() then
                    local x,y,a=g.cx,g.cy,g.angle
                    g.last_tick,g.age=world.tick(),g.age+1
                    pose(g);sample(g,x,y,a)
                    if g.age==LIFE then close(g,'expired') end
                end
            end
        end
    end
    function api.pause(value)
        paused=value
        for _,g in ipairs(groups) do
            if g.fx then g.fx:set_animation_speed(value and 0 or 1) end
            if not value and combat.alive(g.source) then
                pose(g)
                for _,t in ipairs(combat.spell_targets()) do
                    local s=g.targets[t.id]
                    if s and s.seen==g.age and combat.targetable(t) then s.x,s.y=pos(t) end
                end
            end
        end
    end
    function api.remove(source,reason)
        for i=#groups,1,-1 do if not source or groups[i].source==source then close(groups[i],reason) end end
    end
    function api.clear(reason)
        api.remove(nil,reason);paused=false
        if reason=='reset' or reason=='restart' then serial=0 end
    end
    return api
end
return Scythe
