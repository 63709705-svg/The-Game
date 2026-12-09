-- One continuous lock per owner. Only the locked enemy receives damage.
local Build=require 'mifa_spell_build'
local Beam={}
local SPELL='SP_001'
-- The existing 101492 decal is 202 cm across at unit scale.
local FX,DECAL_SPAN,WIDTH=101492,202,14

function Beam.new(world,combat,can_cast,hit)
    local locks,serial={},0
    local api={}
    function api.current(source)
        local lock=source and locks[source.id]
        return lock and lock.source==source and lock or nil
    end
    local function identity(lock)
        return ('id=%d key=%s spell=%s source=%d target=%d'):format(lock.id,lock.key,SPELL,lock.source.id,lock.target.id)
    end
    local function geometry(lock)
        return (' x=%.3f y=%.3f tx=%.3f ty=%.3f angle=%.3f length=%.3f range=%.3f')
            :format(lock.x,lock.y,lock.tx,lock.ty,lock.angle,lock.length,lock.range)
    end
    local function close(lock,reason)
        if lock.ended then return end
        locks[lock.source.id]=nil
        lock.ended=reason
        if lock.fx then lock.fx:remove();lock.fx=nil end
        world.record('BEAM_END',identity(lock)..(' reason=%s pulses=%d'):format(reason,lock.pulses))
    end
    local function update(lock)
        local source,target=lock.source,lock.target
        if not combat.alive(source) or source.life~=lock.life then close(lock,'source_dead');return false end
        if not combat.alive(target) then close(lock,'target_dead');return false end
        if not combat.targetable(target) then close(lock,'target_untargetable');return false end
        if Build.spell_level(source.build,SPELL)==0 then close(lock,'spell_removed');return false end
        local p,q=source.unit:get_point(),target.unit:get_point()
        local x,y,tx,ty=p:get_x(),p:get_y(),q:get_x(),q:get_y()
        local dx,dy=tx-x,ty-y
        lock.range=Build.radius(source.build,SPELL)
        -- This prototype checks the closed reach circle. Rocks do not interrupt a lock.
        if dx*dx+dy*dy>lock.range^2 then close(lock,'target_out_of_range');return false end
        if x~=lock.x or y~=lock.y or tx~=lock.tx or ty~=lock.ty then
            lock.x,lock.y,lock.tx,lock.ty=x,y,tx,ty
            lock.length,lock.angle=math.sqrt(dx*dx+dy*dy),math.deg(math.atan(dy,dx))
            local mid=world.point((x+tx)/2,(y+ty)/2)
            if lock.fx then
                lock.fx:set_point(mid)
                lock.fx:set_facing(lock.angle)
            else
                lock.fx=y3.particle.create{type=FX,target=mid,height=42,angle=lock.angle,scale=1,time=-1,immediate=true}
            end
            lock.fx:set_scale(math.max(1,lock.length)/DECAL_SPAN,WIDTH/DECAL_SPAN,1)
        end
        return true
    end
    local function acquire(source)
        local target=combat.nearest(source,combat.enemies(),Build.radius(source.build,SPELL))
        if not target then return nil end
        serial=serial+1
        local lock={id=serial,key=('r%d.b%d'):format(world.round(),serial),pulses=0,
            source=source,target=target,life=source.life}
        locks[source.id]=lock
        if not update(lock) then return nil end
        world.record('BEAM_LOCK',identity(lock)..geometry(lock))
        world.actions.hero_cast(source,SPELL,lock.key,world.fx)
        return lock
    end
    function api.cast(source)
        if not can_cast(source) or Build.spell_level(source.build,SPELL)==0 then return nil end
        local lock=api.current(source)
        if lock and not update(lock) then lock=nil end
        local tick=world.tick()
        local credit=source.area_credit[SPELL] or 0
        if source.beam_attempt_tick==tick or source.beam_last_tick and credit<Build.cast_period then return nil end
        source.beam_attempt_tick=tick
        lock=lock or acquire(source)
        if not lock or lock.ended then return nil end
        source.beam_last_tick=tick
        source.area_credit[SPELL]=credit%Build.cast_period
        lock.pulses=lock.pulses+1
        local key=('%s.p%d'):format(lock.key,lock.pulses)
        local stats=combat.spell_stats(source,SPELL)
        world.record('BEAM_PULSE',identity(lock)..geometry(lock)..
            (' pulse=%d hitkey=%s level=%d damage=%.3f frequency=%.4f'):format(lock.pulses,key,stats.spell_level,stats.damage,stats.frequency))
        hit(lock,key,stats)
        return lock
    end
    function api.step(source,auto)
        local lock=api.current(source)
        if lock then update(lock) end
        if not can_cast(source) or Build.spell_level(source.build,SPELL)==0 then return end
        local tick=world.tick()
        if source.beam_clock_tick==tick or source.beam_last_tick==tick or not auto and not source.beam_last_tick then return end
        source.beam_clock_tick=tick
        local balance=Build.advance_credit(source.build,SPELL,source.area_credit[SPELL])
        local period=Build.cast_period
        if balance<period then source.area_credit[SPELL]=balance;return end
        -- Keep at most one ready pulse while manual casting. Empty automatic windows
        -- expire on the same clock as the other spells and do not stockpile damage.
        if not auto then
            if (source.area_credit[SPELL] or 0)<period then source.area_credit[SPELL]=balance end
            return
        end
        source.area_credit[SPELL]=balance
        if not api.cast(source) then source.area_credit[SPELL]=balance%period end
    end
    function api.remove(actor,reason)
        for seat=1,4 do
            local lock=locks[seat]
            if lock and (lock.source==actor or lock.target==actor) then close(lock,reason) end
        end
    end
    function api.clear(reason)
        for seat=1,4 do if locks[seat] then close(locks[seat],reason) end end
        if reason=='reset' or reason=='restart' then serial=0 end
    end
    function api.pause(value)
        for seat=1,4 do
            local lock=locks[seat]
            if lock then lock.fx:set_animation_speed(value and 0 or 1) end
        end
    end
    return api
end

return Beam
