-- One moving blade. Geometry and contacts advance only on the shared combat clock.
local Build=require 'mifa_spell_build'
local Orbit={}
local SPELL='SP_002'
local TURN_TICKS,TURNS=20,2
local STEP_DEGREES=360/TURN_TICKS
local SWEEP_EPSILON=.01 -- centimetres, for a moving point grazing the moving blade

local function position(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end

-- Distance from a relative point to the blade's radial line segment.
local function blade_distance(x,y,angle,inner,outer)
    local dx,dy=math.cos(angle),math.sin(angle)
    local along=math.max(inner,math.min(outer,x*dx+y*dy))
    return math.sqrt((x-dx*along)^2+(y-dy*along)^2)
end

local function touches(o,px,py,x,y,angle0,angle1)
    local vx,vy=x-px,y-py
    local travel2=vx*vx+vy*vy
    local inner,outer,width=o.inner_radius,o.radius,o.half_width
    -- In relative coordinates both the holder and the target may be moving.
    local nearest=travel2>0 and math.max(0,math.min(1,-(px*vx+py*vy)/travel2)) or 0
    if (px+nearest*vx)^2+(py+nearest*vy)^2>(outer+width)^2
        or math.max(px*px+py*py,x*x+y*y)<(inner-width)^2 then return false end
    if blade_distance(px,py,angle0,inner,outer)<=width
        or blade_distance(x,y,angle1,inner,outer)<=width then return true end
    if travel2==0 then
        -- At fixed range the nearest orientation is the target bearing or an endpoint.
        local bearing=(math.atan(y,x)-angle0)%(2*math.pi)
        return bearing<=angle1-angle0
    end
    local rotation=angle1-angle0
    local speed=math.sqrt(travel2)+outer*rotation
    -- Over half an interval the point/segment distance changes by at most this
    -- relative translation plus the outer tip's arc length. Discard only proven misses.
    local function overlaps(lo,hi)
        local mid=(lo+hi)*.5
        local d=blade_distance(px+mid*vx,py+mid*vy,angle0+mid*rotation,inner,outer)
        if d<=width then return true end
        local bound=(hi-lo)*.5*speed
        if d>width+bound then return false end
        if bound<=SWEEP_EPSILON then return true end
        return overlaps(lo,mid) or overlaps(mid,hi)
    end
    return overlaps(0,1)
end

function Orbit.new(world,combat,can_cast,hit)
    local api={}
    local active,serial={},0
    local function detail(o)
        return ('spell=%s id=%d key=%s source=%d age=%d lap=%d angle=%.2f cx=%.2f cy=%.2f'):
            format(SPELL,o.id,o.key,o.source.id,o.age,o.lap,o.angle,o.cx,o.cy)
    end
    local function close(o,reason)
        if o.ended then return end
        o.ended=reason
        active[o.source.id]=nil
        o.targets=nil
        if world.orbit_view then world.orbit_view.hide(o) end
        world.record('ORBIT_END',detail(o)..' reason='..reason)
    end
    function api.current(source)
        local o=source and active[source.id]
        return o and o.source==source and o or nil
    end
    local function sample(o,previous_angle,previous_cx,previous_cy)
        local angle0,angle1=math.rad(previous_angle),math.rad(o.angle)
        for _,target in ipairs(combat.spell_targets()) do
            -- A lethal contact can immediately settle the encounter or open a card.
            if o.ended or not can_cast(o.source) then break end
            if target~=o.source and combat.targetable(target) then
                local state=o.targets[target.id]
                local tx,ty=position(target)
                local x,y=tx-o.cx,ty-o.cy
                local px,py,start_angle=x,y,angle1
                if state and state.seen==o.age-1 then
                    px,py,start_angle=state.x-previous_cx,state.y-previous_cy,angle0
                elseif not state then
                    state={}
                    o.targets[target.id]=state
                end
                state.x,state.y,state.seen=tx,ty,o.age
                if state.hit_lap~=o.lap and touches(o,px,py,x,y,start_angle,angle1) then
                    local key=('%s.l%d.t%d'):format(o.key,o.lap,target.id)
                    state.hit_lap=o.lap
                    if hit(o,key,target,x,y) then
                        world.record('ORBIT_HIT',detail(o)..(' target=%d hitkey=%s'):format(target.id,key))
                    end
                end
            end
        end
    end
    function api.cast(source)
        if not can_cast(source) or Build.spell_level(source.build,SPELL)==0 or active[source.id] then return nil end
        local stats=combat.spell_stats(source,SPELL)
        local cx,cy=position(source)
        serial=serial+1
        local o={id=serial,key=('r%d.o%d'):format(world.round(),serial),source=source,life=source.life,
            cx=cx,cy=cy,age=0,lap=1,angle=0,radius=stats.radius,inner_radius=stats.radius*.25,half_width=stats.radius*.08,
            damage=stats.damage,stationary_damage=stats.stationary_damage,
            snapshot=combat.element_snapshot(source,stats),last_tick=world.tick(),targets={}}
        active[source.id]=o
        world.record('ORBIT_START',detail(o)..(' level=%d damage=%.3f radius=%.2f inner_radius=%.2f half_width=%.2f turn_ticks=%d turns=%d'):
            format(stats.spell_level,o.damage,o.radius,o.inner_radius,o.half_width,TURN_TICKS,TURNS))
        world.actions.hero_cast(source,SPELL,o.key,world.fx)
        if world.orbit_view then world.orbit_view.show(o) end
        sample(o,0,cx,cy)
        return o
    end
    function api.step()
        local tick=world.tick()
        for seat=1,4 do
            local o=active[seat]
            if o and o.last_tick~=tick then
                if not combat.alive(o.source) or o.source.life~=o.life then
                    close(o,'source_dead')
                elseif Build.spell_level(o.source.build,SPELL)==0 then
                    close(o,'spell_removed')
                elseif can_cast(o.source) then
                    local previous_angle,cx,cy=o.angle,o.cx,o.cy
                    o.last_tick,o.age=tick,o.age+1
                    o.lap=1+(o.age-1)//TURN_TICKS
                    o.angle=o.age*STEP_DEGREES
                    o.cx,o.cy=position(o.source)
                    if world.orbit_view then world.orbit_view.show(o) end
                    sample(o,previous_angle,cx,cy)
                    if o.age==TURN_TICKS*TURNS then close(o,'completed') end
                end
            end
        end
    end
    function api.remove(source,reason)
        local o=api.current(source)
        if o then close(o,reason) end
    end
    function api.clear(reason)
        for seat=1,4 do
            if active[seat] then close(active[seat],reason) end
        end
        if reason=='restart' or reason=='reset' then serial=0 end
    end
    function api.pause(value)
        if world.orbit_view then world.orbit_view.pause(value) end
        if value then return end
        -- Displacement while the simulation was frozen cannot sweep a path of damage.
        for seat=1,4 do
            local o=active[seat]
            if o and combat.alive(o.source) then
                o.cx,o.cy=position(o.source)
                for _,target in ipairs(combat.spell_targets()) do
                    local state=o.targets[target.id]
                    if state then state.x,state.y=position(target) end
                end
            end
        end
    end
    return api
end
Orbit.touches=touches
return Orbit
