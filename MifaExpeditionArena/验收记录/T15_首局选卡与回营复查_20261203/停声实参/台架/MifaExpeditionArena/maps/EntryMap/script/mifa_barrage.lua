-- Three precommitted transverse rows fall in sequence. The holder and targets may move.
local Build=require 'mifa_spell_build'
local Barrage={}
local SPELL='SP_019'
local FIRST,GAP,END=6,4,18
local function position(a)
    local p=a.unit:get_point()
    return p:get_x(),p:get_y()
end
local function detail(c)
    return ('spell=SP_019 id=%d source=%d key=%s age=%d hits=%d rows=%d'):
        format(c.id,c.source.id,c.key,c.age,c.hits,c.landed)
end
function Barrage.new(world,combat,can_cast,hit)
    local api,active,serial={},{},0
    local view=require('mifa_barrage_view').new()
    api.refresh_view,api.inspect=view.refresh,view.inspect
    function api.instances()return {table.unpack(active)} end
    local function finish(c)world.record('BARRAGE_END',detail(c)..' reason='..c.ended) end
    local function close(c,reason)
        if c.ended then return end
        c.ended=reason
        for i,v in ipairs(active) do if v==c then table.remove(active,i);break end end
        view.remove(c)
        if not c.firing then finish(c) end
    end
    function api.cast(source)
        if not can_cast(source) or Build.spell_level(source.build,SPELL)==0 then return nil end
        local stats=combat.spell_stats(source,SPELL)
        local target=combat.nearest(source,combat.enemies(),stats.cast_range)
        if not target then return nil end
        local x,y=position(source)
        local tx,ty=position(target)
        local dx,dy=tx-x,ty-y
        local snapshot=combat.element_snapshot(source,stats)
        local length=math.sqrt(dx*dx+dy*dy)
        if length<.001 then
            dx,dy=snapshot.facing_dx,snapshot.facing_dy
            length=math.sqrt(dx*dx+dy*dy)
            if length<.001 then dx,dy,length=1,0,1 end
        end
        dx,dy=dx/length,dy/length
        serial=serial+1
        local c={id=serial,key=('r%d.barrage%d'):format(world.round(),serial),source=source,target=target,life=source.life,
            age=0,hits=0,landed=0,rows={},damage=stats.damage,radius=stats.radius,snapshot=snapshot,last_tick=world.tick(),
            z=target.unit:get_point().get_z and target.unit:get_point():get_z() or 0}
        for i=1,3 do
            local row={due=FIRST+(i-1)*GAP,points={},height=145}
            for lane=-1,1 do
                row.points[#row.points+1]={x=tx+dx*(i-1)*120-dy*lane*90,y=ty+dy*(i-1)*120+dx*lane*90}
            end
            c.rows[i]=row
        end
        active[#active+1]=c
        world.record('BARRAGE_START',detail(c)..(' target=%d level=%d damage=%.3f range=%.3f radius=%.3f x=%.3f y=%.3f tx=%.3f ty=%.3f dx=%.6f dy=%.6f'):
            format(target.id,stats.spell_level,c.damage,stats.cast_range,c.radius,x,y,tx,ty,dx,dy))
        world.actions.hero_cast(source,SPELL,c.key,world.fx)
        view.track(c)
        return c
    end
    local function impact(c,i)
        local row=c.rows[i]
        c.firing=true;c.landed=i
        for lane,p in ipairs(row.points) do
            world.record('BARRAGE_LAND',detail(c)..(' row=%d lane=%d x=%.3f y=%.3f'):format(i,lane,p.x,p.y))
        end
        for _,t in ipairs(combat.enemies()) do
            if c.ended or not can_cast(c.source) then break end
            if combat.targetable(t) then
                local x,y=position(t)
                for lane,p in ipairs(row.points) do
                    local dx,dy=x-p.x,y-p.y
                    if dx*dx+dy*dy<=c.radius*c.radius then
                        local key=('%s.r%d.t%d'):format(c.key,i,t.id)
                        if hit(c,key,t,dx,dy) then
                            c.hits=c.hits+1
                            world.record('BARRAGE_HIT',detail(c)..(' row=%d lane=%d target=%d hitkey=%s'):format(i,lane,t.id,key))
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
                    if c.age==END then close(c,'expired')
                    else
                        for _,r in ipairs(c.rows) do r.height=7+23*math.max(0,math.min(6,r.due-c.age)) end
                        local nextrow=c.landed+1
                        if c.rows[nextrow] and c.rows[nextrow].due==c.age then impact(c,nextrow) end
                        if not c.ended then view.track(c) end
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
        if reason=='reset' or reason=='restart' then serial=0 end
    end
    function api.pause() end -- The projected fall height and row TTL use effective combat ticks.
    return api
end
return Barrage
