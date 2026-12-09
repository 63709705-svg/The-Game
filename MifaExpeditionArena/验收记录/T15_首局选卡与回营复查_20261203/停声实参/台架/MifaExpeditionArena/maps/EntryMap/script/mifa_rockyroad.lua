-- SP_015 records the holder's actual footsteps, then leaves the completed trail in place.
local Build=require 'mifa_spell_build'
local Road={}
local SPELL='SP_015'
local WRITE_TICKS,END_TICK,PULSE=26,54,6
local MAX_STEP=120 -- a discontinuous reposition must not lay a road through intervening walls
local function xy(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end
local function detail(c)
    return ('spell=SP_015 id=%d key=%s source=%d age=%d hits=%d length=%.3f nodes=%d'):
        format(c.id,c.key,c.source.id,c.age,c.hits,c.length,#c.segments)
end
local function projection(s,x,y)
    local k=math.max(0,math.min(1,((x-s.x)*s.dx+(y-s.y)*s.dy)/s.length2))
    return x-(s.x+k*s.dx),y-(s.y+k*s.dy)
end
function Road.new(world,combat,can_cast,hit)
    local api,active,serial={},{},0
    local view=require('mifa_rockyroad_view').new()
    api.refresh_view,api.inspect=view.refresh,view.inspect
    function api.instances()return {table.unpack(active)} end
    local function finish(c)
        world.record('ROAD_END',detail(c)..' reason='..c.ended)
    end
    local function close(c,reason)
        if c.ended then return end
        c.ended=reason
        for i,a in ipairs(active) do if a==c then table.remove(active,i);break end end
        view.remove(c)
        if not c.firing then finish(c) end
    end
    function api.cast(source)
        if not can_cast(source) or Build.spell_level(source.build,SPELL)==0 then return nil end
        local stats=combat.spell_stats(source,SPELL)
        local x,y=xy(source)
        serial=serial+1
        local c={source=source,life=source.life,id=serial,key=('r%d.road%d'):format(world.round(),serial),
            age=0,hits=0,segments={},length=0,previous_x=x,previous_y=y,level=stats.spell_level,
            last_tick=world.tick(),damage=stats.damage,radius=stats.radius,snapshot=combat.element_snapshot(source,stats)}
        active[#active+1]=c
        world.record('ROAD_START',detail(c)..(' x=%.3f y=%.3f damage=%.3f radius=%.3f level=%d write=%d lifetime=%d period=%d'):
            format(x,y,c.damage,c.radius,c.level,WRITE_TICKS,END_TICK,PULSE))
        world.actions.hero_cast(source,SPELL,c.key,world.fx)
        return c
    end
    local function sample(c)
        local x,y=xy(c.source)
        local ax,ay=c.previous_x,c.previous_y
        local dx,dy=x-ax,y-ay
        local length2=dx*dx+dy*dy
        c.previous_x,c.previous_y=x,y
        if length2<=.0001 or length2>MAX_STEP*MAX_STEP then return end
        c.segments[#c.segments+1]={x=ax,y=ay,tx=x,ty=y,dx=dx,dy=dy,length2=length2}
        c.length=c.length+math.sqrt(length2)
        world.record('ROAD_NODE',detail(c)..(' ax=%.3f ay=%.3f bx=%.3f by=%.3f'):format(ax,ay,x,y))
    end
    local function pulse(c)
        c.firing=true
        for _,target in ipairs(combat.enemies()) do
            if c.ended or not can_cast(c.source) then break end
            if combat.targetable(target) then
                local x,y=xy(target)
                for _,s in ipairs(c.segments) do
                    local dx,dy=projection(s,x,y)
                    if dx*dx+dy*dy<=c.radius*c.radius then
                        local key=('%s.a%d.t%d'):format(c.key,c.age,target.id)
                        if hit(c,key,target,dx,dy) then
                            c.hits=c.hits+1
                            world.record('ROAD_HIT',detail(c)..(' target=%d hitkey=%s'):format(target.id,key))
                        end
                        break
                    end
                end
            end
        end
        c.firing=nil
        if c.ended then finish(c) end
    end
    function api.step()
        if #active==0 then return end
        for _,c in ipairs(api.instances()) do
            if not c.ended and c.last_tick~=world.tick() then
                if not combat.alive(c.source) or c.source.life~=c.life then close(c,'source_dead')
                elseif can_cast(c.source) then
                    c.last_tick,c.age=world.tick(),c.age+1
                    if c.age==END_TICK then close(c,'expired')
                    else
                        if c.age<=WRITE_TICKS then sample(c) end
                        if #c.segments>0 then
                            if c.age%PULSE==0 then pulse(c) end
                            if not c.ended then view.track(c) end
                        end
                    end
                end
            end
        end
    end
    function api.remove(source,reason)
        for i=#active,1,-1 do if not source or active[i].source==source then close(active[i],reason) end end
    end
    function api.clear(reason)
        api.remove(nil,reason)
        if reason=='restart' or reason=='reset' then serial=0 end
    end
    function api.pause() end -- both the footprint and the damage clock are stationary during card selection
    return api
end
return Road
