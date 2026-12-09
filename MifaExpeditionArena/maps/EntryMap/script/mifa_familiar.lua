-- SP_010 summons a short-lived attacker. Each owner and each summon have independent timers.
local Build=require 'mifa_spell_build'
local Familiar={}
local SPELL='SP_010'
local PERIOD,STEP=20,25
local FIRE=100237 -- existing native fire-status effect
-- Keep the single summon's original position. Additional batches use concentric rings.
local formation={{-75,60},{75,-60},{75,60},{-75,-60},{0,100},{0,-100},{-100,0},{100,0}}

local function pos(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end
local function describe(f)
    return ('spell=SP_010 id=%d key=%s source=%d age=%d hits=%d x=%.3f y=%.3f'):
        format(f.id,f.key,f.source.id,f.age,f.hits,f.x,f.y)
end

function Familiar.new(world,combat,can_cast,nearest,hit)
    local api,active={},{}
    local serial=0
    local paused=false
    local view=require('mifa_familiar_view').new()
    api.inspect=view.inspect
    function api.instances() return {table.unpack(active)} end
    function api.current(owner)
        for i=#active,1,-1 do if active[i].source==owner then return active[i] end end
    end
    local function record_end(f)
        world.record('FAMILIAR_END',describe(f)..' reason='..f.ended)
    end
    local function close(f,reason)
        if f.ended then return end
        f.ended=reason
        for i,other in ipairs(active) do if other==f then table.remove(active,i);break end end
        f.body:remove();f.body=nil
        if f.flash then f.flash:remove();f.flash=nil end
        view.hide(f)
        if not f.firing then record_end(f) end
    end
    local function summon(source,stats,snapshot,ox,oy,slot)
        serial=serial+1
        local offset=formation[(slot-1)%#formation+1]
        local scale=1+.75*math.floor((slot-1)/#formation)
        local offx,offy=offset[1]*scale,offset[2]*scale
        local f={id=serial,key=('r%d.pet%d'):format(world.round(),serial),source=source,slot=slot,
            x=ox+offx,y=oy+offy,offx=offx,offy=offy,life=source.life,age=0,hits=0,
            range=stats.radius,damage=stats.damage,lifetime=stats.lifetime_ticks,snapshot=snapshot,last_tick=world.tick()}
        f.body=y3.particle.create{type=FIRE,target=world.point(f.x,f.y),height=37,scale=.28,time=-1,immediate=true}
        active[#active+1]=f
        view.show(f)
        world.record('FAMILIAR_START',describe(f)..(' slot=%d level=%d damage=%.3f range=%.3f lifetime=%d period=%d speed=%d offx=%.2f offy=%.2f'):
            format(slot,stats.spell_level,f.damage,f.range,f.lifetime,PERIOD,STEP,offx,offy))
        return f
    end
    function api.cast(source)
        if not can_cast(source) or Build.spell_level(source.build,SPELL)==0 then return nil end
        local stats=combat.spell_stats(source,SPELL)
        local snapshot=combat.element_snapshot(source,stats)
        local ox,oy=pos(source)
        local used={}
        for _,f in ipairs(active) do if f.source==source then used[f.slot]=true end end
        local first,slot=nil,1
        for _=1,stats.familiars_per_cast do
            while used[slot] do slot=slot+1 end
            local f=summon(source,stats,snapshot,ox,oy,slot)
            first=first or f
            slot=slot+1
        end
        world.actions.hero_cast(source,SPELL,first.key,world.fx)
        return first
    end
    local function follow(f)
        local ox,oy=pos(f.source)
        local dx,dy=ox+f.offx-f.x,oy+f.offy-f.y
        local distance=math.sqrt(dx*dx+dy*dy)
        if distance>0 then
            local step=math.min(1,STEP/distance)
            f.x,f.y=f.x+dx*step,f.y+dy*step
            f.body:set_point(world.point(f.x,f.y))
        end
    end
    local function attack(f)
        local target=nearest(f.x,f.y,f.range)
        if not target then return end
        f.target=target
        f.firing=true -- Native damage can settle the room synchronously.
        local tx,ty=pos(target)
        local key=('%s.a%d.t%d'):format(f.key,f.age,target.id)
        if hit(f,key,target,tx-f.x,ty-f.y) then
            f.hits=f.hits+1
            world.record('FAMILIAR_HIT',describe(f)..(' target=%d hitkey=%s tx=%.3f ty=%.3f'):format(target.id,key,tx,ty))
            if not f.ended then
                f.flash=y3.particle.create{type=FIRE,target=world.point(tx,ty),height=40,scale=.40,time=-1,immediate=true}
                f.flash_until=f.age+4
            end
        end
        f.target=nil
        f.firing=nil
        if f.ended then record_end(f) end
    end
    local function step(f)
        if not combat.alive(f.source) or f.source.life~=f.life then close(f,'source_dead');return end
        if Build.spell_level(f.source.build,SPELL)==0 then close(f,'spell_removed');return end
        if not can_cast(f.source) or world.tick()==f.last_tick then return end
        f.age,f.last_tick=f.age+1,world.tick()
        if f.age==f.lifetime then close(f,'expired');return end
        follow(f)
        if f.flash and f.age>=f.flash_until then f.flash:remove();f.flash=nil end
        if f.age%PERIOD==0 then attack(f) end
        if not f.ended then view.show(f) end
    end
    function api.step()
        if #active>0 then
            for _,f in ipairs(api.instances()) do if not f.ended then step(f) end end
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
        paused=value
        for _,f in ipairs(active) do
            f.body:set_animation_speed(value and 0 or 1)
            if f.flash then f.flash:set_animation_speed(value and 0 or 1) end
        end
    end
    function api.refresh_view()
        if paused then for _,f in ipairs(active) do view.show(f) end end
    end
    return api
end
return Familiar
