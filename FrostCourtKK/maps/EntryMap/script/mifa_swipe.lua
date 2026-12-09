-- A single forward sweep keeps the launch heading while the grip follows its living owner.
local Orbit=require 'mifa_orbit'
local Swipe={}
local SPELL,TICKS='SP_021',10
local function pos(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end
local function describe(s)
    return ('spell=%s id=%d key=%s source=%d age=%d cx=%.4f cy=%.4f angle=%.6f hits=%d'):
        format(SPELL,s.id,s.key,s.source.id,s.age,s.cx,s.cy,math.deg(s.angle),s.hits)
end
local function crossed(s,px,py,x,y,a,b)
    if x==px and y==py then
        -- atan's wrap at the first ray and floating-point rounding at the circle are both closed edges.
        local r=x*x+y*y
        if x==0 and y==0 then return true end
        if r>(s.radius+.00001)^2 then return false end
        local angle=math.atan(y,x)-a
        local forward=math.atan(math.sin(angle),math.cos(angle))
        return forward>=-1e-7 and forward<=b-a+1e-7
    end
    return Orbit.touches(s,px,py,x,y,a,b)
end
function Swipe.new(world,combat,can_cast,hit)
    local api,groups,serial={},{},0
    function api.instances()return {table.unpack(groups)} end
    function api.current(source)
        for i=#groups,1,-1 do if groups[i].source==source then return groups[i] end end
    end
    local function ended(s)
        world.record('SWIPE_END',describe(s)..' reason='..s.ended)
    end
    local function close(s,reason)
        if s.ended then return end
        s.ended=reason
        s.contacts=nil
        if world.swipe_view then world.swipe_view.hide(s) end
        for i,v in ipairs(groups) do if v==s then table.remove(groups,i);break end end
        if not s.resolving then ended(s) end
    end
    local function sample(s,previous_angle,ox,oy)
        local next_contacts={}
        for _,actor in ipairs(combat.spell_targets()) do
            if s.ended then return end
            if not combat.alive(s.source) or s.source.life~=s.life then close(s,'source_dead');return end
            if actor~=s.source and combat.targetable(actor) and not s.struck[actor.id] then
                local tx,ty=pos(actor)
                local x,y=tx-s.cx,ty-s.cy
                local old=s.contacts[actor.id]
                local px,py=old and old[1]-ox or x,old and old[2]-oy or y
                next_contacts[actor.id]={tx,ty}
                if crossed(s,px,py,x,y,old and previous_angle or s.angle,s.angle) then
                    local key=s.key..'.t'..actor.id
                    s.resolving=true
                    if hit(s,key,actor,x,y) then
                        s.struck[actor.id]=true
                        s.hits=s.hits+1
                        world.record('SWIPE_HIT',describe(s)..(' target=%d hitkey=%s'):format(actor.id,key))
                    end
                    s.resolving=false
                    if s.ended then ended(s);return end
                end
            end
        end
        s.contacts=next_contacts
    end
    function api.cast(source)
        if not can_cast(source) then return end
        local stats=combat.spell_stats(source,SPELL)
        if not stats or stats.spell_level==0 then return end
        local snap=combat.element_snapshot(source,stats)
        local heading=math.atan(snap.facing_dy,snap.facing_dx)
        local reach=stats.cast_range*stats.size_multiplier
        local half=math.asin(math.min(1,stats.radius/(2*reach)))
        serial=serial+1
        local x,y=pos(source)
        local s={id=serial,key=('r%d.sw%d'):format(world.round(),serial),source=source,life=source.life,snapshot=snap,
            radius=reach,inner_radius=0,half_width=0,half_angle=half,heading=heading,angle=heading-half,
            cx=x,cy=y,age=0,hits=0,damage=stats.damage,contacts={},struck={},tick=world.tick()}
        groups[#groups+1]=s
        world.record('SWIPE_START',describe(s)..(' level=%d damage=%.3f heading=%.6f half_angle=%.6f reach=%.4f chord=%.4f ticks=%d'):
            format(stats.spell_level,stats.damage,math.deg(heading),math.deg(half),reach,stats.radius,TICKS))
        world.actions.hero_cast(source,SPELL,s.key,world.fx)
        if world.swipe_view then world.swipe_view.show(s) end
        sample(s,s.angle,x,y)
        return s
    end
    function api.step()
        if #groups==0 then return end
        for _,s in ipairs(api.instances()) do
            if not s.ended and s.tick~=world.tick() then
                if not combat.alive(s.source) or s.source.life~=s.life then close(s,'source_dead')
                elseif can_cast(s.source) then
                    local old,x,y=s.angle,s.cx,s.cy
                    s.tick,s.age=world.tick(),s.age+1
                    s.cx,s.cy=pos(s.source)
                    s.angle=s.heading+s.half_angle*(2*s.age/TICKS-1)
                    sample(s,old,x,y)
                    if not s.ended then
                        if not combat.alive(s.source) or s.source.life~=s.life then close(s,'source_dead')
                        elseif s.age==TICKS then close(s,'completed')
                        elseif world.swipe_view then world.swipe_view.show(s) end
                    end
                end
            end
        end
    end
    function api.remove(source,reason)
        for i=#groups,1,-1 do if groups[i].source==source then close(groups[i],reason) end end
    end
    function api.clear(reason)
        for i=#groups,1,-1 do close(groups[i],reason) end
        if reason=='reset' or reason=='restart' then serial=0 end
    end
    function api.pause(value)
        if value then return end
        for _,s in ipairs(groups) do
            s.cx,s.cy=pos(s.source)
            for _,t in ipairs(combat.spell_targets()) do
                if s.contacts[t.id] then s.contacts[t.id]={pos(t)} end
            end
            if world.swipe_view then world.swipe_view.show(s) end
        end
    end
    return api
end
return Swipe
