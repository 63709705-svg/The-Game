-- A cast locks three ground sites. Each pulse reads live native positions and owns a separate damage receipt.
local Tremor={}
local SPELL='SP_024'
local due={4,9,14}
local function xy(a)
    local p=a.unit:get_point()
    return p:get_x(),p:get_y()
end
local function describe(c)
    return ('spell=%s id=%d key=%s source=%d age=%d pulses=%d hits=%d'):format(SPELL,c.id,c.key,c.source.id,c.age,c.pulses,c.hits)
end
function Tremor.new(world,combat,can_cast,hit)
    local api,active,serial={},{},0
    local view=require('mifa_tremor_view').new()
    api.refresh_view,api.inspect_view=view.refresh,view.inspect
    function api.instances()return {table.unpack(active)} end
    function api.current(source)
        for i=#active,1,-1 do if active[i].source==source then return active[i] end end
    end
    local function report_end(c)
        world.record('TREMOR_END',describe(c)..' reason='..c.ended)
    end
    local function close(c,reason)
        if c.ended then return end
        c.ended=reason
        view.remove(c)
        for i,g in ipairs(active) do if g==c then table.remove(active,i);break end end
        if not c.firing then report_end(c) end
    end
    function api.cast(source)
        if not can_cast(source) then return end
        local stats=combat.spell_stats(source,SPELL)
        if not stats or stats.spell_level==0 then return end
        local target=combat.nearest(source,combat.spell_targets(),stats.cast_range)
        if not target then return end
        local x,y=xy(target)
        local hx,hy=xy(source)
        local dx,dy=x-hx,y-hy
        local snap=combat.element_snapshot(source,stats)
        if dx==0 and dy==0 then dx,dy=snap.facing_dx,snap.facing_dy end
        local length=math.sqrt(dx*dx+dy*dy)
        dx,dy=dx/length,dy/length
        serial=serial+1
        local c={id=serial,key=('r%d.tr%d'):format(world.round(),serial),source=source,life=source.life,target=target,
            tick=world.tick(),age=0,hits=0,pulses=0,sites={},radius=stats.radius,snapshot=snap,damage=stats.damage,dx=dx,dy=dy}
        active[#active+1]=c
        world.record('TREMOR_START',describe(c)..(' target=%d x=%.4f y=%.4f dx=%.6f dy=%.6f level=%d damage=%.3f radius=%.3f range=%.3f'):
            format(target.id,x,y,dx,dy,stats.spell_level,c.damage,c.radius,stats.cast_range))
        for i,t in ipairs(due) do
            local advance=(i==1 and 0 or 110)*stats.size_multiplier
            local side=({0,-70,70})[i]*stats.size_multiplier
            local px,py=x+advance*dx-side*dy,y+advance*dy+side*dx
            local site={x=px,y=py,radius=c.radius,point=world.point(px,py),ordinal=i,due=t}
            c.sites[i]=site
            world.record('TREMOR_SITE',describe(c)..(' quake=%d due=%d x=%.4f y=%.4f'):format(i,t,px,py))
        end
        world.actions.hero_cast(source,SPELL,c.key,world.fx)
        view.show(c,c.sites[1],'warning')
        return c
    end
    local function pulse(c,site)
        c.pulses=site.ordinal
        view.show(c,site,'impact')
        world.record('TREMOR_PULSE',describe(c)..(' quake=%d x=%.4f y=%.4f'):format(site.ordinal,site.x,site.y))
        c.firing=true
        for _,target in ipairs(combat.spell_targets()) do
            if c.ended then break end
            if not combat.alive(c.source) or c.source.life~=c.life then close(c,'source_dead');break end
            if target~=c.source and combat.targetable(target) then
                local tx,ty=xy(target)
                local dx,dy=tx-site.x,ty-site.y
                if dx*dx+dy*dy<=(c.radius+.00001)^2 then
                    local key=('%s.q%d.t%d'):format(c.key,site.ordinal,target.id)
                    if hit(c,key,target,dx,dy) then
                        c.hits=c.hits+1
                        world.record('TREMOR_HIT',describe(c)..(' quake=%d target=%d hitkey=%s'):format(site.ordinal,target.id,key))
                    end
                end
            end
        end
        c.firing=false
        if c.ended then report_end(c) end
    end
    function api.step()
        if #active==0 then return end
        for _,c in ipairs(api.instances()) do
            if not c.ended and c.tick~=world.tick() then
                if not combat.alive(c.source) or c.source.life~=c.life then close(c,'source_dead')
                elseif can_cast(c.source) then
                    c.age,c.tick=c.age+1,world.tick()
                    local next_site=c.sites[c.pulses+1]
                    if next_site and c.age==next_site.due then pulse(c,next_site)
                    elseif c.pulses>0 and c.age==due[c.pulses]+2 then
                        if next_site then view.show(c,next_site,'warning') else close(c,'completed') end
                    end
                end
            end
        end
    end
    function api.remove(source,reason)
        for i=#active,1,-1 do if active[i].source==source then close(active[i],reason) end end
    end
    function api.clear(reason)
        for i=#active,1,-1 do close(active[i],reason) end
        if reason=='reset' or reason=='restart' then serial=0 end
    end
    function api.pause() end -- No clocks or native particle animations advance independently of combat.
    return api
end
return Tremor
