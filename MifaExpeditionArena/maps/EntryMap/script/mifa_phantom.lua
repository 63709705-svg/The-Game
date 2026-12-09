-- Each dagger travels straight, owns its own contact ledger, and snapshots its penetration budget at launch.
local Build=require 'mifa_spell_build'
local Phantom={}
local SPELL='SP_014'
local offsets={-24,0,24}
local function position(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end
local function detail(b)
    return ('spell=%s id=%d blade=%d key=%s source=%d age=%d x=%.3f y=%.3f hits=%d'):
        format(SPELL,b.id,b.blade,b.key,b.source.id,b.age,b.x,b.y,b.hits)
end
function Phantom.new(world,combat,can_cast,hit,entry_distance,speed)
    local api={}
    local serial,groups=0,{}
    function api.instances() return {table.unpack(groups)} end
    function api.current(source)
        for i=#groups,1,-1 do if groups[i].source==source then return groups[i] end end
    end
    local function close(b,reason)
        if b.ended then return end
        b.ended=reason
        b.struck=nil
        if world.phantom_view then world.phantom_view.hide(b) end
        world.record('PHANTOM_END',detail(b)..' reason='..reason)
        local g=b.group
        g.remaining=g.remaining-1
        if g.remaining==0 then
            g.ended=reason
            for i,group in ipairs(groups) do if group==g then table.remove(groups,i);break end end
        end
    end
    function api.cast(source)
        if not can_cast(source) or Build.spell_level(source.build,SPELL)==0 then return nil end
        local stats=combat.spell_stats(source,SPELL)
        local x,y=position(source)
        local snap=combat.element_snapshot(source,stats)
        local heading=math.atan(snap.facing_dy,snap.facing_dx)
        serial=serial+1
        local g={id=serial,key=('r%d.ph%d'):format(world.round(),serial),source=source,life=source.life,
            last_tick=world.tick(),age=0,blades={},remaining=#offsets}
        groups[#groups+1]=g
        local rank=stats.ranks.AU_067 or 0
        local cap=stats.blade_targets
        world.record('PHANTOM_START',('spell=%s id=%d key=%s source=%d level=%d imprint=%d cap=%d damage=%.3f speed=%.3f radius=%.3f range=%.3f x=%.3f y=%.3f heading=%.5f'):
            format(SPELL,g.id,g.key,source.id,stats.spell_level,rank,cap,stats.damage,speed,stats.radius,stats.cast_range,x,y,math.deg(heading)))
        for i,offset in ipairs(offsets) do
            local angle=heading+math.rad(offset)
            local b={group=g,id=g.id,blade=i,key=g.key..'.b'..i,source=source,snapshot=snap,
                age=0,hits=0,cap=cap,radius=stats.radius,range=stats.cast_range,damage=stats.damage,traveled=0,
                x=x,y=y,dx=math.cos(angle),dy=math.sin(angle),angle=math.deg(angle),struck={}}
            g.blades[i]=b
            world.record('PHANTOM_BLADE',detail(b)..(' offset=%d dx=%.6f dy=%.6f'):format(offset,b.dx,b.dy))
            if world.phantom_view then world.phantom_view.show(b) end
        end
        world.actions.hero_cast(source,SPELL,g.key,world.fx)
        return g
    end
    local function advance(b)
        b.age=b.group.age
        local length=math.min(speed,b.range-b.traveled)
        local x,y=b.x,b.y
        local contacts={}
        for _,a in ipairs(combat.spell_targets()) do
            if a~=b.source and not b.struck[a.id] then
                local tx,ty=position(a)
                local distance=entry_distance(tx-x,ty-y,b.dx,b.dy,length,b.radius)
                if distance then contacts[#contacts+1]={actor=a,distance=distance} end
            end
        end
        table.sort(contacts,function(a,c)
            if a.distance==c.distance then return a.actor.id<c.actor.id end
            return a.distance<c.distance
        end)
        for _,contact in ipairs(contacts) do
            local target=contact.actor
            if b.ended then return end
            if not combat.alive(b.source) or b.source.life~=b.group.life then close(b,'source_dead');return end
            if combat.targetable(target) then
                b.x,b.y=x+b.dx*contact.distance,y+b.dy*contact.distance
                b.struck[target.id]=true
                local key=b.key..'.t'..target.id
                if hit(b,key,target) then
                    b.hits=b.hits+1
                    world.record('PHANTOM_HIT',detail(b)..(' target=%d hitkey=%s'):format(target.id,key))
                elseif not b.ended then b.struck[target.id]=nil end
                if b.ended then return end
                if not combat.alive(b.source) or b.source.life~=b.group.life then close(b,'source_dead');return end
                if b.hits>=b.cap then close(b,'target_cap');return end
            end
        end
        b.x,b.y=x+b.dx*length,y+b.dy*length
        b.traveled=b.traveled+length
        if b.traveled>=b.range then close(b,'range')
        elseif world.phantom_view then world.phantom_view.show(b) end
    end
    local function stop(g,reason)
        for _,b in ipairs(g.blades) do close(b,reason) end
    end
    function api.step()
        if #groups==0 then return end
        for _,g in ipairs(api.instances()) do
            if not g.ended and g.last_tick~=world.tick() then
                if not combat.alive(g.source) or g.source.life~=g.life then stop(g,'source_dead')
                elseif Build.spell_level(g.source.build,SPELL)==0 then stop(g,'spell_removed')
                elseif can_cast(g.source) then
                    g.last_tick,g.age=world.tick(),g.age+1
                    for _,b in ipairs(g.blades) do if not b.ended then advance(b) end end
                end
            end
        end
    end
    function api.remove(source,reason)
        for i=#groups,1,-1 do if groups[i].source==source then stop(groups[i],reason) end end
    end
    function api.clear(reason)
        for i=#groups,1,-1 do stop(groups[i],reason) end
        if reason=='reset' or reason=='restart' then serial=0 end
    end
    function api.pause(value) if world.phantom_view then world.phantom_view.pause(value) end end
    return api
end
return Phantom
