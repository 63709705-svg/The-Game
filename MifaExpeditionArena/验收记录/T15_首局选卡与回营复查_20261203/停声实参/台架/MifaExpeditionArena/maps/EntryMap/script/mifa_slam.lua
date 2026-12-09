-- Two thin walls converge on a fixed center. Clip the relative target/wall motion over each effective tick.
local Slam={}
local SPELL,TICKS='SP_017',4
local function position(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end
local function interval(a,b,half,lo,hi)
    local d=b-a
    if math.abs(d)<1e-9 then
        if math.abs(a)<=half+1e-8 then return lo,hi end
    else
        local t1,t2=(-half-a)/d,(half-a)/d
        lo,hi=math.max(lo,math.min(t1,t2)),math.min(hi,math.max(t1,t2))
        if lo<=hi+1e-9 then return lo,hi end
    end
end
local function contact(c,old,new,wall,old_gap)
    local x,y=old[1]-c.x,old[2]-c.y
    local nx,ny=new[1]-c.x,new[2]-c.y
    local lo,hi=interval(x*c.dx+y*c.dy,nx*c.dx+ny*c.dy,c.half_length,0,1)
    if lo then
        return interval(-x*c.dy+y*c.dx-wall*old_gap,-nx*c.dy+ny*c.dx-wall*c.gap,c.half_width,lo,hi)
    end
end
local function detail(c)
    return ('spell=%s id=%d key=%s source=%d age=%d gap=%.3f hits=%d'):format(SPELL,c.id,c.key,c.source.id,c.age,c.gap,c.hits)
end
function Slam.new(world,combat,can_cast,hit)
    local api,groups,serial={},{},0
    function api.instances()return {table.unpack(groups)} end
    function api.current(source)
        for i=#groups,1,-1 do if groups[i].source==source then return groups[i] end end
    end
    local function stop(c,reason)
        if c.ended then return end
        c.ended=reason
        c.seen,c.previous=nil,nil
        if world.slam_view then world.slam_view.hide(c) end
        for i,g in ipairs(groups) do if g==c then table.remove(groups,i);break end end
        if not c.resolving then world.record('SLAM_END',detail(c)..' reason='..reason) end
    end
    local function positions(c)
        local saved={}
        for _,target in ipairs(combat.spell_targets()) do
            if target~=c.source then saved[target.id]={position(target)} end
        end
        return saved
    end
    function api.cast(source)
        if not can_cast(source) then return end
        local s=combat.spell_stats(source,SPELL)
        if not s or s.spell_level==0 then return end
        local target=combat.nearest(source,combat.spell_targets(),s.cast_range)
        if not target then return end
        local hx,hy=position(source)
        local x,y=position(target)
        local dx,dy=x-hx,y-hy
        local snap=combat.element_snapshot(source,s)
        if dx*dx+dy*dy<1e-9 then dx,dy=snap.facing_dx,snap.facing_dy end
        local length=math.sqrt(dx*dx+dy*dy)
        serial=serial+1
        local c={id=serial,key=('r%d.slam%d'):format(world.round(),serial),source=source,target=target,life=source.life,
            x=x,y=y,dx=dx/length,dy=dy/length,half_length=s.radius*.5,half_width=s.radius*.04,start_gap=s.radius*.5,
            gap=s.radius*.5,snapshot=snap,damage=s.damage,age=0,hits=0,seen={},tick=world.tick()}
        c.previous=positions(c)
        groups[#groups+1]=c
        world.record('SLAM_START',detail(c)..(' target=%d level=%d damage=%.3f x=%.3f y=%.3f dx=%.6f dy=%.6f range=%.3f half_length=%.3f half_width=%.3f ticks=%d'):
            format(target.id,s.spell_level,c.damage,x,y,c.dx,c.dy,s.cast_range,c.half_length,c.half_width,TICKS))
        if world.slam_view then world.slam_view.show(c) end
        world.actions.hero_cast(source,SPELL,c.key,world.fx)
        return c
    end
    local function advance(c)
        local old_gap=c.gap
        c.age,c.tick=c.age+1,world.tick()
        c.gap=c.start_gap*(1-c.age/TICKS)
        local current,contacts={},{}
        for _,target in ipairs(combat.spell_targets()) do
            if target~=c.source and not c.seen[target.id] then
                local cur={position(target)}
                current[target.id]=cur
                local old=c.previous[target.id] or cur
                local left=contact(c,old,cur,-1,old_gap)
                local right=contact(c,old,cur,1,old_gap)
                if left or right then
                    local negative=left and (not right or left<=right)
                    contacts[#contacts+1]={target=target,at=negative and left or right,wall=negative and -1 or 1}
                end
            end
        end
        c.previous=current
        table.sort(contacts,function(a,b)
            if a.at==b.at then return a.target.id<b.target.id end
            return a.at<b.at
        end)
        for _,entry in ipairs(contacts) do
            if c.ended then return end
            if not combat.alive(c.source) or c.life~=c.source.life then stop(c,'source_dead');return end
            local target=entry.target
            if combat.targetable(target) then
                local key=c.key..'.t'..target.id
                c.resolving=true
                if hit(c,key,target,entry.wall*c.dy,-entry.wall*c.dx) then
                    c.hits=c.hits+1
                    world.record('SLAM_HIT',detail(c)..(' target=%d wall=%d fraction=%.6f hitkey=%s'):
                        format(target.id,entry.wall,entry.at,key))
                    if not c.ended then c.seen[target.id]=true end
                end
                c.resolving=false
                if c.ended then world.record('SLAM_END',detail(c)..' reason='..c.ended);return end
            end
        end
        if c.ended then return end
        if not combat.alive(c.source) or c.life~=c.source.life then stop(c,'source_dead')
        elseif c.age==TICKS then stop(c,'closed')
        elseif world.slam_view then world.slam_view.show(c) end
    end
    function api.step()
        if #groups==0 then return end
        for _,c in ipairs(api.instances()) do
            if not c.ended and c.tick~=world.tick() then
                if not combat.alive(c.source) or c.life~=c.source.life then stop(c,'source_dead')
                elseif can_cast(c.source) then advance(c) end
            end
        end
    end
    function api.remove(source,reason)
        for i=#groups,1,-1 do if groups[i].source==source then stop(groups[i],reason) end end
    end
    function api.clear(reason)
        for i=#groups,1,-1 do stop(groups[i],reason) end
        if reason=='restart' or reason=='reset' then serial=0 end
    end
    function api.pause(value)
        if not value then for _,c in ipairs(groups) do c.previous=positions(c) end end
    end
    return api
end
return Slam
