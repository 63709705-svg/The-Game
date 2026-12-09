-- Wind up on a fixed spot, commit to the locked enemy's position, then sweep a straight segment.
local Build=require 'mifa_spell_build'
local Buzz={}
local SPELL='SP_025'
local WINDUP,SPEED,EXTRA=6,72,90
local function xy(a)local p=a.unit:get_point();return p:get_x(),p:get_y() end
local function detail(c)
    return ('spell=SP_025 id=%d key=%s source=%d target=%d age=%d phase=%s x=%.4f y=%.4f angle=%d hits=%d'):
        format(c.id,c.key,c.source.id,c.lock.id,c.age,c.phase,c.x,c.y,c.angle,c.hits)
end
function Buzz.new(world,combat,can_cast,nearest,hit,entry_distance)
    local api,active,serial={},{},0
    local view=require('mifa_buzzsaw_view').new()
    api.inspect,api.refresh_view=view.inspect,view.refresh
    function api.instances()return {table.unpack(active)} end
    local function positions()
        local state={}
        for _,t in ipairs(combat.enemies()) do
            if combat.targetable(t) then local x,y=xy(t);state[t.id]={t=t,x=x,y=y,life=t.life} end
        end
        return state
    end
    local function record_end(c)world.record('BUZZ_END',detail(c)..' reason='..c.ended) end
    local function close(c,reason)
        if c.ended then return end
        c.ended=reason
        for i,v in ipairs(active) do if c==v then table.remove(active,i);break end end
        view.remove(c)
        c.history=nil;c.struck=nil
        if not c.firing then record_end(c) end
    end
    local function lock_alive(c)
        return combat.targetable(c.lock) and c.lock.life==c.lock_life
    end
    function api.cast(source)
        if not can_cast(source) or Build.spell_level(source.build,SPELL)==0 then return nil end
        local s=combat.spell_stats(source,SPELL)
        local p=source.unit:get_point()
        local x,y=p:get_x(),p:get_y()
        local target=nearest(x,y,s.cast_range)
        if not target then return nil end
        serial=serial+1
        local c={id=serial,key=('r%d.buzz%d'):format(world.round(),serial),source=source,life=source.life,
            lock=target,target=target,lock_life=target.life,x=x,y=y,z=p.get_z and p:get_z() or 0,
            ox=x,oy=y,age=0,angle=0,hits=0,phase='spin',distance=0,last_tick=world.tick(),struck={},
            damage=s.damage,radius=s.radius,range=s.cast_range,snapshot=combat.element_snapshot(source,s)}
        active[#active+1]=c
        world.record('BUZZ_START',detail(c)..(' level=%d damage=%.3f radius=%.3f range=%.3f speed=%d windup=%d overshoot=%d'):
            format(s.spell_level,c.damage,c.radius,c.range,SPEED,WINDUP,EXTRA))
        world.actions.hero_cast(source,SPELL,c.key,world.fx);view.track(c)
        return c
    end
    local function aim(c)
        local tx,ty=xy(c.lock)
        local vx,vy=tx-c.ox,ty-c.oy
        local length=math.sqrt(vx*vx+vy*vy)
        local heading_length=length
        if heading_length<=.0001 then
            vx,vy=c.snapshot.facing_dx,c.snapshot.facing_dy
            heading_length=math.sqrt(vx*vx+vy*vy)
            if heading_length<=.0001 then vx,vy,heading_length=1,0,1 end
        end
        c.dx,c.dy=vx/heading_length,vy/heading_length
        c.total=length+EXTRA;c.ex=c.ox+c.dx*c.total;c.ey=c.oy+c.dy*c.total
        c.phase='dash';c.history=positions()
        world.record('BUZZ_AIM',detail(c)..(' tx=%.4f ty=%.4f dx=%.8f dy=%.8f ex=%.4f ey=%.4f total=%.4f'):
            format(tx,ty,c.dx,c.dy,c.ex,c.ey,c.total))
    end
    local function sweep(c)
        local ox,oy=c.x,c.y
        local travel=math.min(SPEED,c.total-c.distance)
        local mx,my=travel*c.dx,travel*c.dy
        local current=positions()
        local contacts={}
        for id,s in pairs(current) do
            if not c.struck[id] then
                local last=c.history[id]
                if not last or last.life~=s.life then last=s end
                local rx,ry=mx-(s.x-last.x),my-(s.y-last.y)
                local d=math.sqrt(rx*rx+ry*ry)
                local at
                if d>.00001 then
                    local entry=entry_distance(last.x-ox,last.y-oy,rx/d,ry/d,d,c.radius)
                    if entry then at=entry/d end
                elseif (last.x-ox)^2+(last.y-oy)^2<=c.radius*c.radius then at=0 end
                if at then contacts[#contacts+1]={at=at,actor=s.t} end
            end
        end
        c.history=current
        table.sort(contacts,function(a,b)return a.at<b.at or (a.at==b.at and a.actor.id<b.actor.id) end)
        for _,entry in ipairs(contacts) do
            local t=entry.actor
            if not can_cast(c.source) then return end
            if combat.targetable(t) then
                local key=('%s.t%d'):format(c.key,t.id)
                c.x,c.y=ox+mx*entry.at,oy+my*entry.at
                c.firing=true
                if hit(c,key,t,c.dx,c.dy) then
                    c.hits=c.hits+1
                    if not c.ended then c.struck[t.id]=true end
                    world.record('BUZZ_HIT',detail(c)..(' victim=%d hitkey=%s fraction=%.6f'):format(t.id,key,entry.at))
                end
                c.firing=nil
                if c.ended then record_end(c);return end
                if not lock_alive(c) then close(c,'target_lost');return end
                if not can_cast(c.source) then c.distance=c.distance+travel*entry.at;return end
            end
        end
        c.distance=c.distance+travel
        c.x,c.y=c.ox+c.distance*c.dx,c.oy+c.distance*c.dy
        if c.distance>=c.total then close(c,'arrived') end
    end
    function api.step()
        if #active==0 then return end
        for _,c in ipairs(api.instances()) do
            if not c.ended and c.last_tick~=world.tick() then
                if not combat.alive(c.source) or c.life~=c.source.life then close(c,'source_dead')
                elseif can_cast(c.source) then
                    c.age,c.last_tick=c.age+1,world.tick()
                    if not lock_alive(c) then close(c,'target_lost')
                    else
                        c.angle=(c.angle+60)%360
                        if c.phase=='dash' then sweep(c)
                        else
                            local tx,ty=xy(c.lock)
                            if (tx-c.ox)^2+(ty-c.oy)^2>c.range^2 then close(c,'out_of_range')
                            elseif c.age==WINDUP then aim(c) end
                        end
                        if not c.ended then view.track(c) end
                    end
                end
            end
        end
    end
    function api.remove(source,reason)
        for i=#active,1,-1 do if not source or source==active[i].source then close(active[i],reason) end end
    end
    function api.clear(reason)
        api.remove(nil,reason)
        if reason=='restart' or reason=='reset' then serial=0 end
    end
    function api.pause(value)
        if not value then for _,c in ipairs(active) do if c.phase=='dash' then c.history=positions() end end end
    end
    return api
end
return Buzz
