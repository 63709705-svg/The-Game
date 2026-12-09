-- A straight outward strike followed by a return to the owner's current native position.
local Build=require 'mifa_spell_build'
local ReturnBlade={}
local SPELL='SP_012'
local LIFETIME=80

local function position(actor)
    local point=actor.unit:get_point()
    return point:get_x(),point:get_y()
end
local function detail(b)
    return ('spell=%s id=%d key=%s source=%d age=%d leg=%d x=%.3f y=%.3f'):
        format(SPELL,b.id,b.key,b.source.id,b.age,b.leg,b.x,b.y)
end

function ReturnBlade.new(world,combat,can_cast,hit,entry_distance,speed)
    local api={}
    local active,serial={},0
    local function origins()
        local history={}
        for _,a in ipairs(combat.spell_targets()) do
            local x,y=position(a)
            history[a.id]={x=x,y=y,life=a.life}
        end
        return history
    end
    function api.instances() return {table.unpack(active)} end
    function api.current(source)
        for i=#active,1,-1 do if active[i].source==source then return active[i] end end
    end
    local function close(b,reason)
        if b.ended then return end
        b.ended=reason
        for i,v in ipairs(active) do if v==b then table.remove(active,i);break end end
        b.history,b.struck=nil,nil
        if world.returnblade_view then world.returnblade_view.hide(b) end
        world.record('RETURNBLADE_END',detail(b)..' reason='..reason)
    end
    function api.cast(source,target)
        if not can_cast(source) or Build.spell_level(source.build,SPELL)==0 then return nil end
        local s=combat.spell_stats(source,SPELL)
        target=target or combat.nearest(source,combat.spell_targets(),s.cast_range)
        if not target or not combat.targetable(target) or target.team==source.team then return nil end
        local x,y=position(source)
        local tx,ty=position(target)
        local dx,dy=tx-x,ty-y
        local length=math.sqrt(dx*dx+dy*dy)
        if length>s.cast_range+.000001 then return nil end
        local snapshot=combat.element_snapshot(source,s)
        if length<.000001 then
            dx,dy=snapshot.facing_dx,snapshot.facing_dy
            length=math.sqrt(dx*dx+dy*dy)
            if length<.000001 then dx,dy,length=1,0,1 end
        end
        serial=serial+1
        local b={id=serial,key=('r%d.rb%d'):format(world.round(),serial),source=source,life=source.life,
            x=x,y=y,dx=dx/length,dy=dy/length,age=0,leg=1,traveled=0,hits=0,source_x=x,source_y=y,
            speed=speed,range=s.cast_range,radius=s.radius,damage=s.damage,snapshot=snapshot,
            history=origins(),struck={},last_tick=world.tick()}
        active[#active+1]=b
        world.record('RETURNBLADE_START',detail(b)..(' target=%d dx=%.6f dy=%.6f range=%.3f radius=%.3f speed=%.3f level=%d damage=%.3f lifetime=%d'):
            format(target.id,b.dx,b.dy,b.range,b.radius,b.speed,s.spell_level,b.damage,LIFETIME))
        world.actions.hero_cast(source,SPELL,b.key,world.fx)
        if world.returnblade_view then world.returnblade_view.show(b) end
        return b
    end
    local function sweep(b,mx,my)
        local contacts,history={},{}
        local ox,oy=b.x,b.y
        for _,a in ipairs(combat.spell_targets()) do
            local x,y=position(a)
            history[a.id]={x=x,y=y,life=a.life}
            if a~=b.source and not b.struck[a.id] then
                local last=b.history[a.id]
                local sx,sy=x,y
                if last and last.life==a.life then sx,sy=last.x,last.y end
                -- In the target's frame both endpoints can be swept using ordinary projectile geometry.
                local rx,ry=mx-(x-sx),my-(y-sy)
                local length=math.sqrt(rx*rx+ry*ry)
                local fraction
                if length>0 then
                    local entry=entry_distance(sx-ox,sy-oy,rx/length,ry/length,length,b.radius)
                    if entry then fraction=entry/length end
                elseif (sx-ox)^2+(sy-oy)^2<=b.radius^2 then fraction=0 end
                if fraction then contacts[#contacts+1]={actor=a,at=fraction} end
            end
        end
        b.history=history
        table.sort(contacts,function(a,c)
            if a.at==c.at then return a.actor.id<c.actor.id end
            return a.at<c.at
        end)
        for _,c in ipairs(contacts) do
            if b.ended then return end
            if not combat.alive(b.source) or b.source.life~=b.life then close(b,'source_dead');return end
            if combat.targetable(c.actor) then
                local key=('%s.l%d.t%d'):format(b.key,b.leg,c.actor.id)
                b.x,b.y=ox+mx*c.at,oy+my*c.at
                b.struck[c.actor.id]=true
                if hit(b,key,c.actor) then
                    b.hits=b.hits+1
                    world.record('RETURNBLADE_HIT',detail(b)..(' target=%d hitkey=%s'):format(c.actor.id,key))
                elseif not b.ended then b.struck[c.actor.id]=nil end
            end
        end
        if not b.ended then b.x,b.y=ox+mx,oy+my end
    end
    local function advance(b)
        if not combat.alive(b.source) or b.source.life~=b.life then close(b,'source_dead');return end
        if Build.spell_level(b.source.build,SPELL)==0 then close(b,'spell_removed');return end
        if b.last_tick==world.tick() or not can_cast(b.source) then return end
        b.last_tick,b.age=world.tick(),b.age+1
        b.source_x,b.source_y=position(b.source)
        if b.leg==1 and b.traveled>=b.range then b.leg,b.struck=2,{} end
        local length,reached
        if b.leg==1 then
            length=math.min(b.speed,b.range-b.traveled)
            b.traveled=math.min(b.range,b.traveled+length)
        else
            local dx,dy=b.source_x-b.x,b.source_y-b.y
            local distance=math.sqrt(dx*dx+dy*dy)
            if distance>0 then b.dx,b.dy=dx/distance,dy/distance end
            length=math.min(b.speed,distance)
            reached=distance<=b.speed
        end
        sweep(b,b.dx*length,b.dy*length)
        if b.ended then return end
        if not combat.alive(b.source) or b.source.life~=b.life then close(b,'source_dead');return end
        if b.leg==1 and b.traveled==b.range then world.record('RETURNBLADE_TURN',detail(b)) end
        if reached then
            b.x,b.y=b.source_x,b.source_y
            close(b,'returned')
        elseif b.age>=LIFETIME then close(b,'expired')
        elseif world.returnblade_view then world.returnblade_view.show(b) end
    end
    function api.step()
        if #active>0 then
            for _,b in ipairs(api.instances()) do if not b.ended then advance(b) end end
        end
    end
    function api.remove(source,reason)
        for i=#active,1,-1 do if active[i].source==source then close(active[i],reason) end end
    end
    function api.clear(reason)
        for i=#active,1,-1 do close(active[i],reason) end
        if reason=='reset' or reason=='restart' then serial=0 end
    end
    function api.pause(value)
        if world.returnblade_view then world.returnblade_view.pause(value) end
        if not value then for _,b in ipairs(active) do b.history=origins() end end
    end
    return api
end
return ReturnBlade
