-- The warning marks the locked ground point. Only bodies inside it on impact take a direct hit.
local Falling={}
local SPELL='SP_008'
local WARNING_TICKS,TAIL_TICKS=12,6
local WARNING,IMPACT=101492,102702

local function describe(c)
    local line=('spell=%s id=%d key=%s source=%d target=%d age=%d x=%.3f y=%.3f'):
        format(SPELL,c.id,c.key,c.source.id,c.target.id,c.age,c.x,c.y)
    if c.group then return line..(' group=%s ordinal=%d count=%d'):format(c.group.key,c.ordinal,c.group.count) end
    return line
end
local function effect(id,p,scale,height)
    return y3.particle.create{type=id,target=p,scale=scale,height=height,time=-1,immediate=true}
end
local function release(c)
    if c.ring then c.ring:remove();c.ring=nil end
    if c.star then c.star:remove();c.star=nil end
end

function Falling.new(world,combat,can_cast,hit)
    local api={}
    local casts,tails,serial={},{},0
    local view=require('mifa_falling_view').new()
    api.refresh_view,api.inspect_view=view.refresh,view.inspect
    function api.instances()return {table.unpack(casts)} end
    function api.fx_count()return #casts*2+#tails end
    local function report_end(c)
        world.record('FALLING_END',describe(c)..(' reason=%s hits=%d'):format(c.ended,c.hits))
        local group=c.group
        if not group then return end
        group.finished,group.hits=group.finished+1,group.hits+c.hits
        if c.ended=='landed' then group.landed=group.landed+1 end
        if group.finished==group.count then
            world.record('FALLING_GROUP_END',('spell=%s source=%d group=%s count=%d landed=%d hits=%d'):
                format(SPELL,c.source.id,group.key,group.count,group.landed,group.hits))
        end
    end
    local function close(c,reason)
        if c.ended then return end
        c.ended=reason
        release(c)
        if reason~='landed' then view.remove(c) end
        for i,cast in ipairs(casts) do
            if cast==c then table.remove(casts,i);break end
        end
        if not c.firing then report_end(c) end
    end
    local function start_star(source,target,stats,snapshot,group,ordinal)
        local point=target.unit:get_point()
        serial=serial+1
        local c={source=source,target=target,id=serial,key=('r%d.f%d'):format(world.round(),serial),life=source.life,
            x=point:get_x(),y=point:get_y(),point=point,age=0,last_tick=world.tick(),hits=0,level=stats.spell_level,
            radius=stats.radius,damage=stats.damage,snapshot=snapshot,group=group,ordinal=ordinal}
        if group then group.stars[ordinal]=c end
        casts[#casts+1]=c
        c.ring=effect(WARNING,point,c.radius/101,4)
        c.star=effect(world.fx,point,.55*stats.size_multiplier,270)
        view.track(c,'warning',270)
        world.record('FALLING_START',describe(c)..(' level=%d damage=%.3f range=%.3f radius=%.3f delay=%d warning_fx=%d star_fx=%d'):
            format(c.level,c.damage,stats.cast_range,c.radius,WARNING_TICKS,WARNING,world.fx))
        return c
    end
    function api.cast(source)
        if not can_cast(source) then return nil end
        local stats=combat.spell_stats(source,SPELL)
        if not stats or stats.spell_level==0 then return nil end
        local hunt=stats.hunt_rank>0
        local count=stats.falling_star_count
        local first
        if count==1 then
            local target
            if hunt then target=combat.highest_hp_enemy(source,stats.cast_range)
            else target=combat.nearest(source,combat.enemies(),stats.cast_range) end
            if not target then return nil end
            first=start_star(source,target,stats,combat.element_snapshot(source,stats),nil,1)
        else
            local ranked=combat.ranked_spell_enemies(source,stats.cast_range,hunt)
            if #ranked==0 then return nil end
            local snapshot=combat.element_snapshot(source,stats)
            local group={key=('r%d.f%d'):format(world.round(),serial+1),stars={},count=count,
                total_damage=stats.falling_total_damage,finished=0,landed=0,hits=0}
            world.record('FALLING_GROUP_START',('spell=%s source=%d group=%s count=%d eligible=%d total_damage=%.6f damage=%.6f'):
                format(SPELL,source.id,group.key,count,#ranked,group.total_damage,stats.damage))
            for ordinal=1,count do
                local target=ranked[(ordinal-1)%#ranked+1].actor
                start_star(source,target,stats,snapshot,group,ordinal)
            end
            first=group.stars[1]
        end
        world.actions.hero_cast(source,SPELL,first.key,world.fx)
        return first
    end
    local function impact(c)
        release(c)
        local tail={fx=effect(IMPACT,c.point,c.radius/200,8),source=c.source,cast=c,age=0,last_tick=world.tick()}
        tails[#tails+1]=tail
        view.track(c,'impact',8)
        c.firing=true
        world.record('FALLING_IMPACT',describe(c)..(' radius=%.3f impact_fx=%d'):format(c.radius,IMPACT))
        for _,target in ipairs(combat.spell_targets()) do
            if c.ended or not can_cast(c.source) then break end
            if target~=c.source and combat.targetable(target) then
                local p=target.unit:get_point()
                local dx,dy=p:get_x()-c.x,p:get_y()-c.y
                if dx*dx+dy*dy<=c.radius*c.radius then
                    local key=('%s.t%d'):format(c.key,target.id)
                    if hit(c,key,target,dx,dy) then c.hits=c.hits+1 end
                end
            end
        end
        c.firing=false
        if c.ended then report_end(c)
        else close(c,'landed') end
    end
    function api.step()
        local tick=world.tick()
        for i=#tails,1,-1 do
            local tail=tails[i]
            if tail.last_tick~=tick then
                tail.age,tail.last_tick=tail.age+1,tick
                if tail.age==TAIL_TICKS then tail.fx:remove();view.remove(tail.cast);table.remove(tails,i) end
            end
        end
        if #casts==0 then return end
        for _,c in ipairs(api.instances()) do
            if not c.ended and c.last_tick~=tick then
                if not combat.alive(c.source) or c.source.life~=c.life then close(c,'source_dead')
                elseif can_cast(c.source) then
                    c.age,c.last_tick=c.age+1,tick
                    if c.age==WARNING_TICKS then impact(c)
                    else
                        local height=270*(1-c.age/WARNING_TICKS)+8
                        c.star:set_height(height)
                        view.track(c,'warning',height)
                    end
                end
            end
        end
    end
    function api.remove(source,reason)
        for i=#casts,1,-1 do
            if not source or casts[i].source==source then close(casts[i],reason) end
        end
        for i=#tails,1,-1 do
            if not source or tails[i].source==source then
                tails[i].fx:remove();view.remove(tails[i].cast);table.remove(tails,i)
            end
        end
    end
    function api.clear(reason)
        api.remove(nil,reason)
        if reason=='restart' or reason=='reset' then serial=0 end
    end
    function api.pause(value)
        local rate=value and 0 or 1
        for _,c in ipairs(casts) do
            if c.ring then c.ring:set_animation_speed(rate);c.star:set_animation_speed(rate) end
        end
        for _,tail in ipairs(tails) do tail.fx:set_animation_speed(rate) end
    end
    return api
end
return Falling
