-- Area spells use centimetres, the 20 Hz battle clock and a cast-time stat snapshot.
local Area = {}
local MARCH, MARK, VORTEX, SOLAR = 'SP_005', 'SP_007', 'SP_013', 'SP_018'
local config = {
    [MARK] = {lifetime=40, offset=-160, trigger=75},
    [MARCH] = {lifetime=40, offset=160, trigger=75},
    [VORTEX] = {lifetime=30, interval=10},
    [SOLAR] = {lifetime=4}, -- visual only; the full pulse is resolved on its cast tick
}
-- The official 101492 ground decal sustains a unit square with 1.01 m half-extent.
-- Keep its boundary tied to gameplay even as the interior particles animate.
local FX = {boundary=101492, rune=102547, blast=102702, swirl=102533, pulse=102532, fade=102724}

local function position(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end

local function in_radius(x,y,target,radius)
    local tx,ty=position(target)
    return (tx-x)^2+(ty-y)^2<=radius^2
end
Area.in_radius=in_radius
local function inside(a,target,radius)
    return in_radius(a.x,a.y,target,radius)
end
Area.contains=inside

function Area.new(world,combat)
    local api={}
    local active,tails={},{}
    local last_round,serial,paused=nil,0,false
    local stepped_round,stepped_tick

    local function paint(a,kind,scale,height)
        return y3.particle.create{type=FX[kind],target=world.point(a.x,a.y),
            scale=scale,height=height,time=-1,immediate=true}
    end
    local function remove_parts(a)
        for _,fx in ipairs(a.effects) do fx:remove() end
        a.effects={}
    end
    local function record_end(a)
        world.record('AREA_END',('id=%d spell=%s source=%d reason=%s pulses=%d hits=%d began=%d')
            :format(a.id,a.spell,a.source.id,a.ended,a.pulse,a.hits,a.born))
    end
    local function close(a,reason)
        if a.ended then return end
        a.ended=reason
        if a.spell==VORTEX and world.feedback then world.feedback.loop_end(a.audio_key,reason) end
        if a.source.solar_area==a then a.source.solar_area=nil end
        remove_parts(a)
        -- Native deaths can close a room synchronously inside the last successful hit.
        if not a.firing then record_end(a) end
    end
    function api.cancel_owned(source,reason)
        if source.solar_area then close(source.solar_area,reason) end
        if source.departed or source.build.SP_005 then
            for _,a in ipairs(active) do
                if a.source==source and (source.departed or a.spell==MARCH) then close(a,reason) end
            end
            for i=#tails,1,-1 do
                if tails[i].owner==source then tails[i].effect:remove(); table.remove(tails,i) end
            end
        end
    end
    local function tail(a,kind,scale,height,duration)
        tails[#tails+1]={effect=paint(a,kind,scale,height),expires=world.tick()+duration,
            owner=a.spell==MARCH and a.source or nil}
    end
    local function ground_position(source,offset)
        local p=source.unit:get_point()
        local facing=(source.unit:get_facing()+(offset<0 and 180 or 0))%360
        -- At a wall or rock, shorten the offset on the same ray to the last clear point.
        local x,y=p:get_x(),p:get_y()
        for distance=20,math.abs(offset),20 do
            local q=p:get_point_offset_vector(facing,distance)
            local nx,ny=q:get_x(),q:get_y()
            if not world.layout.contains(nx,ny,0) then break end
            local clear=true
            for _,rock in ipairs(world.layout.obstacles) do
                if (nx-rock.x)^2+(ny-rock.y)^2<=rock.radius^2 then clear=false; break end
            end
            if not clear then break end
            x,y=nx,ny
        end
        return x,y
    end
    function api.cast(source,spell,target)
        local rule=config[spell]
        if not rule or paused or world.round_ended and world.round_ended()
            or not combat.alive(source) or source.team~='hero' then return nil end
        local stats=combat.spell_stats(source,spell)
        if not stats or (stats.spell_level or 0)<1 then return nil end
        local x,y
        if spell==SOLAR then
            x,y=position(source)
            if source.solar_area then close(source.solar_area,'next_pulse') end
        elseif rule.offset then
            x,y=ground_position(source,rule.offset)
        else
            if not target then target=combat.nearest(source,combat.spell_targets(),stats.cast_range) end
            if not combat.targetable(target) or target.team~='enemy' and target.team~='objective' then return nil end
            x,y=position(target)
            local sx,sy=position(source)
            if (sx-x)^2+(sy-y)^2>stats.cast_range^2 then return nil end
        end
        local round,tick=world.round(),world.tick()
        if last_round~=round then serial,last_round=0,round end
        serial=serial+1
        local a={id=serial,source=source,spell=spell,round=round,x=x,y=y,radius=stats.radius,
            snapshot=combat.element_snapshot(source,stats),damage=stats.damage,born=tick,expires=tick+rule.lifetime,level=stats.spell_level,
            trigger=rule.trigger and rule.trigger*stats.size_multiplier or 0,
            next_pulse=rule.interval and tick+rule.interval,pulse=0,hits=0,effects={}}
        if spell==MARCH then
            a.armed=not inside(a,source,a.trigger)
            a.aftershock_radius=stats.aftershock_radius
        end
        a.effects[1]=paint(a,'boundary',a.radius/101,3)
        if spell==SOLAR then
            source.solar_area=a
            a.effects[2]=paint(a,'pulse',a.radius/600,5)
        elseif rule.trigger then a.effects[2]=paint(a,'rune',a.trigger/450,6)
        else a.effects[2]=paint(a,'swirl',a.radius/600,7) end
        if spell==VORTEX then a.effects[3]=paint(a,'pulse',a.radius/600,5) end
        a.audio_key=('r%d.area.%d'):format(round,a.id)
        if world.feedback then
            if rule.trigger then world.feedback.cue('mark_cast',world.point(x,y),source.id,a.audio_key)
            elseif spell==VORTEX then
                world.feedback.loop_start(a.audio_key,world.point(x,y),source.id)
                world.feedback.visual(a.effects[3],'decoration',source.id)
            end
        end
        if a.snapshot.element1 and world.element_layer then
            local tint=world.element_layer(a.snapshot,world.point(x,y),a.radius/200)
            if tint then a.effects[#a.effects+1]=tint end
        end
        active[#active+1]=a
        local detail=('id=%d spell=%s source=%d target=%d life=%d level=%d x=%.2f y=%.2f radius=%.2f trigger=%.2f damage=%.3f expires=%d interval=%d boundary_fx=%d body_fx=%d instance=%s element1=%s element2=%s recipe=%s')
            :format(a.id,spell,source.id,spell==VORTEX and target.id or 0,source.life,a.level,x,y,a.radius,
                a.trigger,a.damage,a.expires,rule.interval or 0,FX.boundary,spell==SOLAR and FX.pulse or rule.trigger and FX.rune or FX.swirl,
                a.snapshot.instance,a.snapshot.element1 or 'none',a.snapshot.element2 or 'none',a.snapshot.recipe or 'none')
        if spell==MARCH then detail=detail..(' armed=%d aftershock_radius=%.2f'):format(a.armed and 1 or 0,a.aftershock_radius) end
        world.record('AREA_CAST',detail)
        return a
    end
    local function apply_pulse(a,targets,reason,activator)
        local needs_owner=a.spell==MARCH or a.spell==SOLAR
        a.firing=true
        a.pulse=a.pulse+1
        local detail=('id=%d spell=%s source=%d pulse=%d reason=%s activator=%d source_alive=%d')
            :format(a.id,a.spell,a.source.id,a.pulse,reason,activator or 0,combat.alive(a.source) and 1 or 0)
        if a.spell==MARCH then detail=detail..(' radius=%.2f'):format(a.radius) end
        world.record('AREA_PULSE',detail)
        for _,target in ipairs(targets) do
            if a.ended or world.round_ended and world.round_ended()
                or needs_owner and (a.interrupted or not combat.alive(a.source)) then break end
            if target~=a.source and combat.targetable(target) and inside(a,target,a.radius) then
                if combat.area_hit(a,a.pulse,target,a.damage) then a.hits=a.hits+1 end
            end
        end
        a.firing=false
        if a.ended then record_end(a) end
    end
    function api.fire_solar(a)
        if a.source.solar_area~=a or a.ended or a.pulse~=0 or paused or not combat.alive(a.source) then return end
        apply_pulse(a,combat.spell_targets(),'self')
    end
    local function advance_march(a,tick)
        if a.triggered or paused or world.round_ended and world.round_ended() then return end
        if not combat.alive(a.source) then close(a,'source_dead'); return end
        local touching=inside(a,a.source,a.trigger)
        if not touching then a.armed=true end
        local reason
        if touching and a.armed then reason='owner_contact'
        elseif tick<a.expires then return
        elseif a.aftershock_radius>0 then reason='aftershock'; a.radius=a.aftershock_radius
        else close(a,'expired'); return end
        a.triggered=true
        if world.feedback then world.feedback.cue('mark_fire',world.point(a.x,a.y),a.source.id,a.audio_key) end
        apply_pulse(a,combat.spell_targets(),reason,reason=='owner_contact' and a.source.id)
        if a.ended then return end
        if not (world.round_ended and world.round_ended()) then tail(a,'blast',a.radius/250,9,16) end
        close(a,reason)
    end
    local function advance(a)
        if a.round~=world.round() then close(a,'stale_round'); return end
        if a.source.departed or not a.source.player:is_alive() then close(a,'left'); return end
        local tick=world.tick()
        if tick<=a.born then return end
        if a.spell==MARCH then advance_march(a,tick); return end
        if a.spell==SOLAR then
            if not combat.alive(a.source) then close(a,'source_dead')
            elseif tick>=a.expires then close(a,'expired')
            else
                local x,y=position(a.source)
                if x~=a.x or y~=a.y then
                    a.x,a.y=x,y
                    local point=world.point(x,y)
                    for _,fx in ipairs(a.effects) do fx:set_point(point) end
                end
            end
            return
        end
        local targets=combat.spell_targets()
        if a.spell==MARK then
            local entrant
            for _,target in ipairs(targets) do
                if target.team=='enemy' and combat.targetable(target) and inside(a,target,a.trigger) then
                    entrant=target
                    break
                end
            end
            if not entrant and tick<a.expires then return end
            local reason=entrant and 'contact' or 'timeout'
            if world.feedback then world.feedback.cue('mark_fire',world.point(a.x,a.y),a.source.id,a.audio_key) end
            apply_pulse(a,targets,reason,entrant and entrant.id)
            if a.ended then return end
            tail(a,'blast',a.radius/250,9,16)
            close(a,reason)
        elseif tick>=a.next_pulse then
            apply_pulse(a,targets,'interval')
            if a.ended then return end
            a.next_pulse=a.next_pulse+config[VORTEX].interval
            if tick>=a.expires then
                tail(a,'fade',a.radius/350,5,12)
                close(a,'expired')
            else
                a.effects[3]:remove()
                a.effects[3]=paint(a,'pulse',a.radius/600,5)
                if world.feedback then world.feedback.visual(a.effects[3],'decoration',a.source.id) end
            end
        end
    end
    function api.step()
        if paused or world.round_ended and world.round_ended() then return end
        local round,tick=world.round(),world.tick()
        if stepped_round==round and stepped_tick==tick then return end
        stepped_round,stepped_tick=round,tick
        for i=#tails,1,-1 do
            if world.tick()>=tails[i].expires then tails[i].effect:remove(); table.remove(tails,i) end
        end
        for _,a in ipairs(active) do if not a.ended then advance(a) end end
        for i=#active,1,-1 do if active[i].ended then table.remove(active,i) end end
    end
    function api.instances() return active end
    function api.fx_count()
        local n=#tails
        for _,a in ipairs(active) do n=n+#a.effects end
        return n
    end
    function api.set_paused(value)
        if paused==value then return end
        paused=value
        local speed=value and 0 or 1
        for _,a in ipairs(active) do
            if value and a.firing then a.interrupted=true end
            for _,fx in ipairs(a.effects) do fx:set_animation_speed(speed) end
        end
        for _,t in ipairs(tails) do t.effect:set_animation_speed(speed) end
    end
    function api.clear(reason)
        for _,a in ipairs(active) do close(a,reason or 'reset') end
        for _,t in ipairs(tails) do t.effect:remove() end
        active,tails,paused={},{},false
        stepped_round,stepped_tick=nil,nil
    end
    return api
end
return Area
