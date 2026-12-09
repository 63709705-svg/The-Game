-- MP_002 environment uses the active battle clock and the same body clearance as combat displacement.
local Field={}
local terrain=require('mifa_spitter').first_terrain
Field.rules={spring_period=160,spring_warn=22,spring_damage_pct=12,spring_push=170,
    thorn_slow_pct={35,22,10,0},ice_carry=.72,max_native_step=80}

local function location(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end
local function inside(zone,x,y)
    local a,b=zone.rx or zone.radius,zone.ry or zone.radius
    return ((x-zone.x)/a)^2+((y-zone.y)/b)^2<=1
end
local function containing(zones,x,y)
    for _,z in ipairs(zones) do if inside(z,x,y) then return z end end
end
local function boss(actor)
    return actor.is_boss or type(actor.kind)=='string' and actor.kind:match('^BS_%d+$')
end

function Field.new(world,combat)
    local api={}
    local cfg,layout=Field.rules,world.layout
    local active,phase,last,t0=false,'off',nil,0
    local players,thorns,springs={},{},{}
    local firing,firing_pulse
    world.frost_spring_open=function(zone,pulse) return active and firing==zone and firing_pulse==pulse end
    local view=require('mifa_frost_field_view').new(world)
    local function safe_move(actor,x,y,dx,dy)
        local d=math.sqrt(dx*dx+dy*dy)
        if d<.1 then return x,y end
        local radius=actor.unit:get_collision_radius()
        local t,reason=terrain(layout,x,y,dx,dy,radius,layout.obstacle_nav_padding)
        local f=reason and math.max(0,t-.5/d) or 1
        if f>0 then
            actor.unit:set_point(world.point(x+f*dx,y+f*dy),false)
            return location(actor)
        end
        return x,y
    end
    local function slow(row,amount)
        if row.delta==amount then return end
        if row.actor.unit:is_exist() then row.actor.unit:add_attr('移动速度',amount-row.delta,'增益') end
        row.delta=amount
    end
    local function release(id)
        if players[id] then slow(players[id],0); players[id]=nil end
    end
    local function clear_warnings()
        for _,z in ipairs(layout.springs) do
            local r=springs[z.id]
            if r then view.clear_warning(z.id); r.warning=nil end
        end
    end
    function api.reset()
        if not active then return end
        for id=1,4 do release(id) end
        clear_warnings(); view.reset()
        active,phase,last=false,'off',nil
        springs,thorns={},{}
        world.record('FROST_CLEAR','map=MP_002 warnings=0 actors=0')
    end
    function api.start(map_id)
        api.reset()
        if map_id~='MP_002' then return end
        active,phase,t0=true,'field',world.tick()
        for _,z in ipairs(layout.thorns) do thorns[z.id]=0 end
        for _,z in ipairs(layout.springs) do springs[z.id]={warn_at=t0+60+z.offset,pulses=0} end
        view.start(layout)
        world.record('FROST_START',('map=MP_002 ice=%d thorns=%d springs=%d'):format(#layout.ice,#layout.thorns,#layout.springs))
    end
    function api.begin_boss(tick)
        if not active or phase=='boss' then return end
        clear_warnings()
        phase='boss'
        for _,z in ipairs(layout.springs) do springs[z.id].warn_at=tick+60+z.offset end
    end
    local function walk(actor,row)
        local x,y=location(actor)
        local ice=containing(layout.ice,x,y)
        if ice and row.x and row.ice==ice.id then
            -- Subtract the previous post-slide position to recover the engine's current WASD or mouse movement.
            local dx,dy=x-row.x,y-row.y
            if dx*dx+dy*dy<=cfg.max_native_step^2 then
                local carry=cfg.ice_carry
                row.vx,row.vy=carry*row.vx+(1-carry)*dx,carry*row.vy+(1-carry)*dy
                if math.abs(row.vx)+math.abs(row.vy)<.25 then row.vx,row.vy=0,0 end
                x,y=safe_move(actor,x,y,row.vx-dx,row.vy-dy)
            else row.vx,row.vy=0,0 end
        elseif ice and row.x then
            local dx,dy=x-row.x,y-row.y
            if dx*dx+dy*dy<=cfg.max_native_step^2 then row.vx,row.vy=dx,dy else row.vx,row.vy=0,0 end
        else row.vx,row.vy=0,0 end
        local next_ice=ice and ice.id
        if row.ice~=next_ice then
            world.record('FROST_ICE',('player=%d area=%s vx=%.2f vy=%.2f'):format(actor.id,next_ice or 'off',row.vx,row.vy))
        end
        row.x,row.y,row.ice=x,y,next_ice
        local z=containing(layout.thorns,x,y)
        local next_thorn=z and z.id
        if z and row.thorn~=z.id and thorns[z.id]<#cfg.thorn_slow_pct then
            thorns[z.id]=thorns[z.id]+1
            local rate=cfg.thorn_slow_pct[thorns[z.id]]
            view.trample(z,rate)
            world.record('FROST_TRAMPLE',('player=%d area=%s entries=%d slow_pct=%d'):format(actor.id,z.id,thorns[z.id],rate))
        end
        row.thorn=next_thorn
    end
    local function erupt(actor,z,n)
        if not combat.targetable(actor) then return end
        local x,y=location(actor)
        if not inside(z,x,y) then return end
        if boss(actor) then world.record('FROST_SPRING_IMMUNE',('spring=%s target=%d kind=%s'):format(z.id,actor.id,actor.kind));return end
        local ok,hp,actual,maxhp=combat.spring_hit(z,n,actor)
        if not ok then return end
        local dx,dy=x-z.x,y-z.y
        local d=math.sqrt(dx*dx+dy*dy)
        if d<.01 then dx,dy,d=1,0,1 end
        local tx,ty=x,y
        if active and combat.alive(actor) then tx,ty=safe_move(actor,x,y,cfg.spring_push*dx/d,cfg.spring_push*dy/d) end
        local row=actor.team=='hero' and players[actor.id]
        if row then row.x,row.y,row.vx,row.vy=tx,ty,0,0 end
        if (tx-x)^2+(ty-y)^2>.0001 then actor.displacement_revision=(actor.displacement_revision or 0)+1 end
        world.record('FROST_SPRING_HIT',('spring=%s pulse=%d target=%d team=%s hp=%.2f max_hp=%.2f amount=%.2f after=%.2f pushed=%.2f')
            :format(z.id,n,actor.id,actor.team,hp,maxhp,hp-actual,actual,math.sqrt((tx-x)^2+(ty-y)^2)))
    end
    function api.step(tick)
        if not active or tick==last then return end
        last=tick
        for id=1,4 do
            local h=combat.hero(id)
            local r=players[id]
            if r and (r.actor~=h or r.life~=h.life or not combat.alive(h)) then release(id);r=nil end
            if combat.alive(h) then
                if not r then r={actor=h,life=h.life,delta=0,vx=0,vy=0};players[id]=r end
                walk(h,r)
            end
        end
        -- A later seat can flatten a shared bush while another player stands in it.
        for id=1,4 do
            local r=players[id]
            if r then
                local pct=r.thorn and cfg.thorn_slow_pct[thorns[r.thorn]] or 0
                slow(r,pct==0 and 0 or -r.actor.unit:get_attr('移动速度','基础')*pct/100)
            end
        end
        for _,z in ipairs(layout.springs) do
            if not active then break end
            local r=springs[z.id]
            if r.warning and tick>=r.warning then
                local due=r.warning
                r.warning=nil;r.pulses=r.pulses+1;r.warn_at=tick+cfg.spring_period-cfg.spring_warn
                view.fire(z,tick);world.record('FROST_SPRING_FIRE',('spring=%s pulse=%d due=%d tick=%d'):format(z.id,r.pulses,due,tick))
                firing,firing_pulse=z,r.pulses
                for _,h in ipairs(combat.heroes()) do if active then erupt(h,z,r.pulses) end end
                for _,enemy in ipairs(combat.enemies()) do if active then erupt(enemy,z,r.pulses) end end
                firing,firing_pulse=nil,nil
            elseif not r.warning and tick>=r.warn_at then
                r.warning=tick+cfg.spring_warn
                view.warn(z);world.record('FROST_SPRING_WARN',('spring=%s tick=%d due=%d radius=%d'):format(z.id,tick,r.warning,z.radius))
            end
        end
        if active then view.step(tick) end
    end
    function api.state()
        return {active=active,phase=phase,players=players,thorns=thorns,springs=springs,view=view.state()}
    end
    return api
end
return Field
