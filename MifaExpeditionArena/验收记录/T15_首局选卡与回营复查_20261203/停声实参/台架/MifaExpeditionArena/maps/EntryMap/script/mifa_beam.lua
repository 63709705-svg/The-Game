-- Each beam slot keeps its own enemy and hit receipts on the owner's shared clock.
local Build=require 'mifa_spell_build'
local Beam={}
local SPELL='SP_001'
-- The existing 101492 decal is 202 cm across at unit scale.
local FX,DECAL_SPAN,WIDTH=101492,202,14

function Beam.new(world,combat,can_cast,hit,aura_hit)
    local locks,serial={},0
    local api={}
    local aura=require('mifa_beam_aura').new(world,combat,can_cast,aura_hit)
    function api.current(source,slot)
        local group=source and locks[source.id]
        local lock=group and group[slot or 1]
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
        local group=locks[lock.source.id]
        if group and group[lock.slot]==lock then
            group[lock.slot]=nil
            if not next(group) then locks[lock.source.id]=nil end
        end
        lock.ended=reason
        aura.close(lock,reason)
        if lock.fx then lock.fx:remove();lock.fx=nil end
        if world.beam_view then world.beam_view.remove(lock) end
        world.record('BEAM_END',identity(lock)..(' reason=%s pulses=%d slot=%d'):format(reason,lock.pulses,lock.slot))
    end
    local function update(lock,active_tick)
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
        local moved=x~=lock.x or y~=lock.y or tx~=lock.tx or ty~=lock.ty
        if moved then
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
        if lock.aura then aura.update(lock,active_tick) end
        if moved and world.beam_view then world.beam_view.track(lock) end
        return true
    end
    local function acquire(source,slot,target,selected_hp)
        serial=serial+1
        local lock={id=serial,slot=slot,key=('r%d.b%d'):format(world.round(),serial),pulses=0,
            source=source,target=target,life=source.life}
        local group=locks[source.id] or {}
        group[slot],locks[source.id]=lock,group
        if not update(lock) then return nil end
        local detail=identity(lock)..geometry(lock)
        if selected_hp then detail=detail..(' priority=highest_hp target_hp=%.3f'):format(selected_hp) end
        world.record('BEAM_LOCK',detail..(' slot=%d'):format(slot))
        return lock
    end
    local function refresh(source,active_tick)
        local group=locks[source.id]
        if not group then return end
        for slot=1,Build.max_beams do
            local lock=group[slot]
            if lock then update(lock,active_tick) end
        end
    end
    local function fill(source,count)
        local group=locks[source.id]
        local range=Build.radius(source.build,SPELL)
        local hunt=(source.build.AU_003 or 0)>0
        if count==1 then
            if group and group[1] then return end
            local target,hp
            if hunt then target,hp=combat.highest_hp_enemy(source,range)
            else target=combat.nearest(source,combat.enemies(),range) end
            if target then return acquire(source,1,target,hp) end
            return
        end
        local missing=false
        for slot=1,count do
            if not group or not group[slot] then missing=true;break end
        end
        if not missing then return end
        -- Reserve all survivors before ranking. A vacancy cannot steal a later slot's target.
        local ranked=combat.ranked_beam_enemies(source,range,hunt)
        local occupied={}
        if group then for _,lock in pairs(group) do occupied[lock.target]=true end end
        local index,first=1,nil
        for slot=1,count do
            if not group or not group[slot] then
                while ranked[index] and occupied[ranked[index].actor] do index=index+1 end
                local candidate=ranked[index]
                if not candidate then break end
                local lock=acquire(source,slot,candidate.actor,hunt and candidate.hp or nil)
                first=first or lock
                index=index+1
            end
        end
        return first
    end
    function api.cast(source)
        if not can_cast(source) or Build.spell_level(source.build,SPELL)==0 then return nil end
        refresh(source)
        local tick=world.tick()
        local credit=source.area_credit[SPELL] or 0
        if source.beam_attempt_tick==tick or source.beam_last_tick and credit<Build.cast_period then return nil end
        source.beam_attempt_tick=tick
        local count=Build.beam_count(source.build)
        local acquired=fill(source,count)
        local group=locks[source.id]
        if not group then return nil end
        if acquired then world.actions.hero_cast(source,SPELL,acquired.key,world.fx) end
        source.beam_last_tick=tick
        source.area_credit[SPELL]=credit%Build.cast_period
        local stats=combat.spell_stats(source,SPELL)
        local window
        if stats.aura_damage>0 then
            window={blocked={}}
            -- Reserve every original direct target before any slot hits, including lethal hits.
            for _,lock in pairs(group) do window.blocked[lock.target]=true end
        end
        local first
        for slot=1,count do
            -- A previous hit may remove a target, kill the owner, pause or settle the round.
            if not can_cast(source) then break end
            local lock=group[slot]
            if lock and (slot==1 or update(lock)) then
                first=first or lock
                lock.pulses=lock.pulses+1
                local key=('%s.p%d'):format(lock.key,lock.pulses)
                world.record('BEAM_PULSE',identity(lock)..geometry(lock)..
                    (' pulse=%d hitkey=%s level=%d damage=%.3f frequency=%.4f slot=%d beams=%d total_damage=%.3f rank=%d')
                    :format(lock.pulses,key,stats.spell_level,stats.damage,stats.frequency,slot,count,stats.beam_total_damage,count-1))
                local applied=hit(lock,key,stats)
                if applied and window and not lock.ended and can_cast(source) and update(lock) then
                    aura.pulse(lock,key,stats.aura_damage,window)
                end
            end
        end
        return first
    end
    function api.step(source,auto)
        refresh(source,true)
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
    local function close_matching(actor,reason)
        for seat=1,4 do
            local group=locks[seat]
            if group then
                for slot=1,Build.max_beams do
                    local lock=group[slot]
                    if lock and (not actor or lock.source==actor or lock.target==actor) then close(lock,reason) end
                end
            end
        end
    end
    api.remove=close_matching
    function api.clear(reason)
        close_matching(nil,reason)
        if reason=='reset' or reason=='restart' then serial=0 end
    end
    function api.pause(value)
        for seat=1,4 do
            local group=locks[seat]
            if group then
                for _,lock in pairs(group) do
                    lock.fx:set_animation_speed(value and 0 or 1)
                    if lock.aura then lock.aura.fx:set_animation_speed(value and 0 or 1) end
                end
            end
        end
    end
    return api
end

return Beam
