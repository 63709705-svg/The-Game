-- Each wing pursues a live enemy and retargets from the point it actually reached.
local Build=require 'mifa_spell_build'
local Wings={}
local SPELL='SP_004'
local LIFETIME=40

local function position(actor)
    local point=actor.unit:get_point()
    return point:get_x(),point:get_y()
end
local function direction(w,tx,ty)
    local dx,dy=tx-w.x,ty-w.y
    local distance=math.sqrt(dx*dx+dy*dy)
    if distance>0 then
        w.dx,w.dy=dx/distance,dy/distance
        w.angle=math.deg(math.atan(dy,dx))
    end
    return distance
end
local function detail(w)
    return ('spell=%s id=%d key=%s source=%d age=%d hits=%d x=%.3f y=%.3f'):
        format(SPELL,w.id,w.key,w.source.id,w.age,w.hits,w.x,w.y)
end

function Wings.new(world,combat,can_cast,nearest,hit,speed)
    local api={}
    local flights,serial={},0
    local last_step
    function api.instances() return {table.unpack(flights)} end
    function api.current(source)
        for i=#flights,1,-1 do
            if flights[i].source==source then return flights[i] end
        end
    end
    local function report_end(w)
        world.record('WINGS_END',detail(w)..(' target=%d reason=%s'):format(w.target and w.target.id or 0,w.ended))
        w.target=nil
    end
    local function close(w,reason)
        if w.ended then return end
        w.ended=reason
        for i,v in ipairs(flights) do
            if v==w then table.remove(flights,i);break end
        end
        if world.wings_view then world.wings_view.hide(w) end
        -- Death/leave can close this wing inside hit(). Its final hit receipt comes first.
        if not w.firing then report_end(w) end
    end
    local function lock(w,target,reason)
        local previous=w.target and w.target.id or 0
        w.target=target
        local tx,ty=position(target)
        direction(w,tx,ty)
        world.record('WINGS_LOCK',detail(w)..(' target=%d previous=%d reason=%s tx=%.3f ty=%.3f'):
            format(target.id,previous,reason,tx,ty))
    end
    local function retarget(w,reason)
        local target=nearest(w.x,w.y,w.range,w.struck)
        if not target then close(w,'no_target');return false end
        lock(w,target,reason)
        return true
    end
    function api.cast(source)
        if not can_cast(source) or Build.spell_level(source.build,SPELL)==0 then return nil end
        local stats=combat.spell_stats(source,SPELL)
        local x,y=position(source)
        local target=nearest(x,y,stats.cast_range)
        if not target then return nil end
        serial=serial+1
        local w={id=serial,key=('r%d.w%d'):format(world.round(),serial),source=source,life=source.life,x=x,y=y,
            dx=1,dy=0,angle=0,age=0,hits=0,struck={},range=stats.cast_range,speed=speed,max_hits=stats.wing_targets,lifetime=LIFETIME,
            damage=stats.damage,snapshot=combat.element_snapshot(source,stats),last_tick=world.tick()}
        flights[#flights+1]=w
        world.record('WINGS_START',detail(w)..(' level=%d damage=%.3f range=%.3f speed=%.3f max_hits=%d lifetime=%d'):
            format(stats.spell_level,w.damage,w.range,w.speed,w.max_hits,w.lifetime))
        lock(w,target,'cast')
        world.actions.hero_cast(source,SPELL,w.key,world.fx)
        if world.wings_view then world.wings_view.show(w) end
        return w
    end
    local function eligible(w)
        if not combat.targetable(w.target) then return false end
        local x,y=position(w.target)
        return (x-w.x)^2+(y-w.y)^2<=w.range^2
    end
    local function advance(w)
        if not combat.alive(w.source) or w.source.life~=w.life then close(w,'source_dead');return end
        if Build.spell_level(w.source.build,SPELL)==0 then close(w,'spell_removed');return end
        if not can_cast(w.source) or w.last_tick==world.tick() then return end
        w.last_tick,w.age=world.tick(),w.age+1
        if not eligible(w) and not retarget(w,'target_lost') then return end
        local target=w.target
        local tx,ty=position(target)
        local distance=direction(w,tx,ty)
        if distance<=w.speed then
            w.x,w.y=tx,ty
            local key=('%s.t%d'):format(w.key,target.id)
            w.hits,w.struck[target.id]=w.hits+1,true
            w.firing=true
            local applied=hit(w,key,target)
            if applied then
                world.record('WINGS_HIT',detail(w)..(' target=%d hitkey=%s'):format(target.id,key))
            else
                w.hits,w.struck[target.id]=w.hits-1,nil
            end
            -- Native HP callbacks may settle this room or remove the owner before returning.
            w.firing=nil
            if w.ended then report_end(w);return end
            if not combat.alive(w.source) or w.source.life~=w.life then close(w,'source_dead');return end
            if w.hits>=w.max_hits then close(w,'target_cap');return end
            if w.age==w.lifetime then close(w,'expired');return end
            if not retarget(w,applied and 'hit' or 'target_lost') then return end
        else
            w.x,w.y=w.x+w.speed*w.dx,w.y+w.speed*w.dy
            if w.age==w.lifetime then close(w,'expired');return end
        end
        if world.wings_view then world.wings_view.show(w) end
    end
    function api.step()
        if #flights==0 then return end
        local tick=world.tick()
        if last_step==tick then return end
        last_step=tick
        -- A hit callback can close any flight or launch a new one. Newly launched wings
        -- first move on the following active tick, in their original creation order.
        for _,w in ipairs(api.instances()) do
            if not w.ended then advance(w) end
        end
    end
    function api.remove(source,reason)
        for i=#flights,1,-1 do
            if flights[i].source==source then close(flights[i],reason) end
        end
    end
    function api.clear(reason)
        for i=#flights,1,-1 do close(flights[i],reason) end
        if reason=='reset' or reason=='restart' then serial,last_step=0,nil end
    end
    function api.pause(value)
        if world.wings_view then world.wings_view.pause(value) end
    end
    return api
end
return Wings
