-- Step 10 prototype. Distances use cm, times use 20 Hz battle ticks, slows use percent.
local Elements={}
local first_terrain=require('mifa_spitter').first_terrain
local BURN,SLOW,COMBO='EL_1','EL_4','RX_04'
local rules={burn_ticks=30,burn_interval=10,burn_divisor=3,slow_ticks=40,
    slow_base=20,slow_per_level=1,slow_cap=45,boss_slow_cap=15,knock_cm=120,contact_margin=.5}
Elements.rules=rules

local function is_boss(actor)
    return actor.is_boss==true or type(actor.kind)=='string' and actor.kind:match('^BS_%d+$')~=nil
end
local function finite(n) return type(n)=='number' and n==n and math.abs(n)<math.huge end
local function earlier(a,b)
    if a.target.id~=b.target.id then return a.target.id<b.target.id end
    if a.source.id~=b.source.id then return a.source.id<b.source.id end
    if a.instance~=b.instance then return a.instance<b.instance end
    return a.element<b.element
end
local function native_speed(target)
    return target and target.unit:is_exist() and target.unit:get_attr('移动速度') or 0
end

function Elements.new(world,combat)
    local api={}
    local packs={}
    local next_id,id_round=0,nil
    local pending,paused=nil,false

    local function entry(target)
        local pack=packs[target]
        if not pack then
            pack={target=target,states={},slow=0,speed_delta=0,base_speed=native_speed(target)}
            packs[target]=pack
        end
        return pack
    end
    function api.state(target)
        local pack=packs[target]
        local result={burns={},slows={},slow_percent=pack and pack.slow or 0,
            base_speed=pack and pack.base_speed or target and target.base_move_speed or native_speed(target),
            speed=native_speed(target)}
        if not pack then return result end
        if pack.last_knock then
            result.last_knock={}
            for k,v in pairs(pack.last_knock) do result.last_knock[k]=v end
        end
        for _,s in ipairs(pack.states) do
            local group=s.element==BURN and result.burns or result.slows
            group[#group+1]={id=s.id,source_id=s.source.id,spell=s.spell,instance=s.instance,element=s.element,
                started=s.started,refreshed=s.refreshed,expires=s.expires,strength=s.strength,pulse=s.pulse,
                next_tick=s.next_tick,spell_level=s.spell_level,round=s.round}
        end
        return result
    end
    local function notify(target,reason)
        if world.on_element_state then world.on_element_state(target,api.state(target),reason) end
    end
    local function report(event,s,reason)
        world.record(event,('state=%d element=%s source=%d target=%d instance=%s spell=%s level=%d strength=%.6f started=%d refreshed=%d expires=%d next_tick=%d pulse=%d hit=%s reason=%s')
            :format(s.id,s.element,s.source.id,s.target.id,s.instance,s.spell,s.spell_level,s.strength,
                s.started,s.refreshed,s.expires,s.next_tick or 0,s.pulse,s.hit,reason))
    end
    local function slowest(pack)
        local percent=0
        for _,s in ipairs(pack.states) do
            if s.element==SLOW then percent=math.max(percent,s.strength) end
        end
        if percent==pack.slow then return end
        local target=pack.target
        if pack.slow==0 and percent>0 then pack.base_speed=native_speed(target) end
        pack.slow=percent
        -- Own only our additive speed modifier. Unrelated native buffs remain removable independently.
        if target.unit:is_exist() then
            local delta=-(pack.base_speed*percent/100)
            target.unit:add_attr('移动速度',delta-pack.speed_delta,'增益')
            pack.speed_delta=delta
        end
        world.record('ELEMENT_SLOW',('target=%d effective=%.2f base=%.4f speed=%.4f boss=%d')
            :format(target.id,percent,pack.base_speed,native_speed(target),is_boss(target) and 1 or 0))
    end
    local function add(pack,source,snapshot,element,strength,hit)
        local tick,round=world.tick(),world.round()
        local duration=element==BURN and rules.burn_ticks or rules.slow_ticks
        for _,s in ipairs(pack.states) do
            if s.source.id==source.id and s.instance==snapshot.instance and s.element==element then
                s.expires,s.refreshed,s.hit=tick+duration,tick,hit
                -- A weaker hit can renew this player's spell, without erasing the
                -- winning potency or moving the next scheduled burn farther away.
                if strength>=s.strength then s.strength,s.spell_level=strength,snapshot.spell_level end
                report('ELEMENT_REFRESH',s,'same_instance')
                return
            end
        end
        if id_round~=round then id_round,next_id=round,0 end
        next_id=next_id+1
        local s={id=next_id,source=source,target=pack.target,instance=snapshot.instance,spell=snapshot.spell,
            round=round,element=element,spell_level=snapshot.spell_level,strength=strength,started=tick,
            refreshed=tick,expires=tick+duration,next_tick=element==BURN and tick+rules.burn_interval or nil,
            pulse=0,hit=hit}
        pack.states[#pack.states+1]=s
        report('ELEMENT_APPLY',s,'direct')
    end
    local function knock(pack,source,snapshot,dx,dy,key)
        local target=pack.target
        local unit=target.unit
        local start=unit:get_point()
        local x,y=start:get_x(),start:get_y()
        local k={source=source.id,target=target.id,spell=snapshot.spell,hit_key=key,
            from_x=x,from_y=y,to_x=x,to_y=y,limit=rules.knock_cm,distance=0,reason='no_direction',
            body_radius=unit:get_collision_radius(),dx=0,dy=0}
        if is_boss(target) then
            k.reason='boss_immune'
        elseif target.kind=='EN_012' then
            k.reason='rooted'
        elseif finite(dx) and finite(dy) and dx*dx+dy*dy>1e-12 then
            local norm=math.sqrt(dx*dx+dy*dy)
            local vx,vy=dx/norm*rules.knock_cm,dy/norm*rules.knock_cm
            k.dx,k.dy=dx/norm,dy/norm
            local t,why=first_terrain(world.layout,x,y,vx,vy,k.body_radius,world.layout.obstacle_nav_padding)
            local fraction=why and math.max(0,t-rules.contact_margin/rules.knock_cm) or 1
            if fraction>0 then
                unit:set_point(world.point(x+vx*fraction,y+vy*fraction),false)
                local p=unit:get_point()
                k.to_x,k.to_y=p:get_x(),p:get_y()
                k.distance=math.sqrt((k.to_x-x)^2+(k.to_y-y)^2)
                if k.distance>.01 then target.displacement_revision=(target.displacement_revision or 0)+1 end
            end
            k.reason=why or 'clear'
        end
        pack.last_knock=k
        world.record('ELEMENT_KNOCK',('source=%d target=%d spell=%s hit=%s from_x=%.3f from_y=%.3f to_x=%.3f to_y=%.3f distance=%.3f limit=%.2f reason=%s body_radius=%.3f dx=%.6f dy=%.6f')
            :format(k.source,k.target,k.spell,key,k.from_x,k.from_y,k.to_x,k.to_y,k.distance,k.limit,k.reason,k.body_radius,k.dx,k.dy))
        if world.on_element_knock then world.on_element_knock(target,k) end
    end
    -- Combat owns direct-hit receipts; this call only follows successful direct HP damage.
    function api.direct(source,target,snapshot,amount,dx,dy,key)
        if paused or (world.round_ended and world.round_ended()) or not snapshot or not source or not target
            or target.team~='enemy' or source.team~='hero' or source.departed or not source.player:is_alive()
            or source.round~=world.round() or target.round~=world.round() or source.id~=snapshot.source_id
            or not combat.targetable(target) or not finite(amount) or amount<=0
            or type(snapshot.instance)~='string' or type(snapshot.spell)~='string'
            or not finite(snapshot.spell_level) or type(key)~='string' then return false end
        local burn=snapshot.element1==BURN or snapshot.element2==BURN
        local slow=snapshot.element1==SLOW or snapshot.element2==SLOW
        if not burn and not slow then return false end
        local pack=entry(target)
        if burn then
            local strength=amount/rules.burn_divisor*(1+(snapshot.element_damage_bonus_pct or 0)/100)
            add(pack,source,snapshot,BURN,strength,key)
        end
        if slow then
            local cap=is_boss(target) and rules.boss_slow_cap or rules.slow_cap
            add(pack,source,snapshot,SLOW,math.min(cap,rules.slow_base+rules.slow_per_level*snapshot.spell_level),key)
            slowest(pack)
        end
        if burn and slow and snapshot.recipe==COMBO then knock(pack,source,snapshot,dx,dy,key) end
        notify(target,'direct')
        return true
    end
    function api.authorizes(s,target,amount,key)
        return s~=nil and s==pending and s.round==world.round() and s.target==target
            and s.element==BURN and amount==s.strength and s.pending_key~=nil and s.pending_key==key
    end
    local function remove(pack,s,why)
        for i,value in ipairs(pack.states) do
            if value==s then table.remove(pack.states,i);break end
        end
        report('ELEMENT_EXPIRE',s,why)
        if s.element==SLOW then slowest(pack) end
        if #pack.states==0 then packs[pack.target]=nil end
    end
    function api.remove_target(target,reason)
        local pack=packs[target]
        if not pack then return end
        for _,s in ipairs(pack.states) do report('ELEMENT_EXPIRE',s,reason or 'target_dead') end
        pack.states={}
        slowest(pack)
        packs[target]=nil
        notify(target,reason or 'target_dead')
    end
    function api.step()
        if paused or (world.round_ended and world.round_ended()) then return end
        local tick=world.tick()
        local due={}
        for _,pack in pairs(packs) do
            for _,s in ipairs(pack.states) do
                if tick>=s.expires or s.next_tick and tick>=s.next_tick then due[#due+1]=s end
            end
        end
        -- Simultaneous damage uses target id, seat and stable spell instance. A
        -- lethal first tick immediately retires its target's remaining receipts.
        table.sort(due,earlier)
        for _,s in ipairs(due) do
            local pack=packs[s.target]
            if pack then
                if s.round~=world.round() or not combat.alive(s.target) then
                    api.remove_target(s.target,'target_dead')
                else
                    if s.next_tick and tick>=s.next_tick and s.next_tick<=s.expires then
                        s.pulse=s.pulse+1
                        s.next_tick=s.next_tick+rules.burn_interval
                        local key=('r%d.e%d.p%d'):format(s.round,s.id,s.pulse)
                        s.pending_key,pending=key,s
                        world.record('ELEMENT_TICK',('state=%d element=%s source=%d target=%d instance=%s spell=%s key=%s pulse=%d amount=%.6f source_alive=%d source_left=%d')
                            :format(s.id,s.element,s.source.id,s.target.id,s.instance,s.spell,key,s.pulse,s.strength,
                                combat.alive(s.source) and 1 or 0,(s.source.departed or not s.source.player:is_alive()) and 1 or 0))
                        local applied,why=combat.status_hit(s,s.target,s.strength,key)
                        pending,s.pending_key=nil,nil
                        if not applied then world.record('ELEMENT_TICK_SKIPPED',('key=%s reason=%s'):format(key,tostring(why))) end
                    end
                    if packs[s.target]==pack and tick>=s.expires then
                        remove(pack,s,'expired')
                        notify(s.target,'expired')
                    end
                end
            end
        end
    end
    function api.set_paused(value) paused=value==true end
    function api.clear(reason)
        local targets={}
        for target in pairs(packs) do targets[#targets+1]=target end
        table.sort(targets,function(a,b) return a.id<b.id end)
        for _,target in ipairs(targets) do api.remove_target(target,reason or 'reset') end
        pending,paused=nil,false
    end
    return api
end
return Elements
