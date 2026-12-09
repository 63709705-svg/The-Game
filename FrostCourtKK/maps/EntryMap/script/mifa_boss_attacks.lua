-- BS_001 D prototype. Distances are centimetres, speed is cm per 20-Hz battle tick.
local terrain=require('mifa_spitter').first_terrain
local Attacks={}
local D={
    barrage={windup=28,speed=30,radius=47,damage=13,lifetime=61,body=15},
    tracking={windup=36,speed=19,radius=51,damage=16,lifetime=96,body=16,straight=9,turn=math.rad(4.5)},
    wait={74,65,57},fan={{-24,0,24},{-38,-18,0,18,38},{-42,-21,0,21,42}},max_tracking=2,
}
Attacks.config=D

-- Intersection of one moving point with a moving circle using relative displacement.
local function first_contact(x,y,dx,dy,hx,hy,hvx,hvy,r)
    local ox,oy=x-hx,y-hy
    local c=ox*ox+oy*oy-r*r
    if c<=0 then return 0 end
    local vx,vy=dx-hvx,dy-hvy
    local a,b=vx*vx+vy*vy,ox*vx+oy*vy
    if a==0 or b>=0 then return end
    local disc=b*b-a*c
    if disc<0 then return end
    local t=(-b-math.sqrt(disc))/a
    if t<=1 then return t end
end
Attacks.first_contact=first_contact
local function position(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end
function Attacks.new(world,combat)
    local view=require('mifa_boss_attacks_view').new(world)
    local api={}
    local actor,phase,next_attack,seq,group,cycle,paused=nil,1,0,0,0,0,false
    local warnings,shots,history={},{},{}
    local function event(kind,s,detail)
        world.record(kind,('key=%s id=%d group=%d source=%d target=%d life=%d stage=%d kind=%s x=%.3f y=%.3f dx=%.7f dy=%.7f radius=%d %s')
            :format(s.key,s.id,s.group,s.source.id,s.target_id,s.target_life,s.stage,s.kind,s.x,s.y,s.dx,s.dy,s.radius,detail or ''))
    end
    local function cancel(s,why)
        if s.ended then return end
        s.ended=true;view.release_warning(s)
        event('BOSS_WARN_CANCEL',s,'reason='..why)
    end
    local function finish(s,why,hit)
        if s.ended then return end
        s.ended=true;combat.close_ranged(s.source,s.key);view.finish(s)
        event('BOSS_SHOT_END',s,('reason=%s hit=%d'):format(why,hit and hit.id or 0))
    end
    local function tracking_count()
        local n=0
        for _,list in ipairs({warnings,shots}) do
            for _,s in ipairs(list) do if not s.ended and s.kind=='tracking' then n=n+1 end end
        end
        return n
    end
    local function lane(kind,angle,x,y)
        local cfg=D[kind]
        local dx,dy=math.cos(angle),math.sin(angle)
        local span=cfg.speed*(cfg.straight or cfg.lifetime)
        local clip=terrain(world.layout,x,y,dx*span,dy*span,cfg.body)
        return {kind=kind,x=x,y=y,dx=dx,dy=dy,radius=cfg.radius,span=math.min(1,clip)*span}
    end
    local function warn(s,target,tick)
        seq=seq+1
        local cfg=D[s.kind]
        s.source,s.target,s.round,s.stage,s.id,s.group=actor,target,world.round(),phase,seq,group
        s.target_id,s.target_life,s.ox,s.oy=target.id,target.life,s.x,s.y
        s.warned,s.fire_at,s.speed,s.damage=tick,tick+cfg.windup,cfg.speed,cfg.damage
        s.key=('r%d.v%d.%d'):format(s.round,actor.id,seq)
        warnings[#warnings+1]=s
        view.warning(s)
        return s
    end
    local function record_warning(s)
        event('BOSS_WARN',s,('at=%d fire_at=%d span=%.3f speed=%d damage=%d hud_created=%d hud_edges=%d hud_prepared=%d')
            :format(s.warned,s.fire_at,s.span,s.speed,s.damage,s.hud_created or 0,s.edges and #s.edges or 0,s.hud_prepared or 0))
    end
    local function schedule(tick,target)
        local measure=arg.lua_mifa_art=='yes' and arg.lua_mifa_capture=='yes'
        local started=measure and python.debug_ns_timestamp()
        local x,y=position(actor)
        local tx,ty=position(target)
        local angle=math.atan(ty-y,tx-x)
        actor.unit:set_facing(math.deg(angle),0)
        group,cycle=group+1,cycle+1
        local barrage=phase~=2 or cycle%2==1
        local tracking=(phase==2 and not barrage or phase==3 and cycle%2==1) and tracking_count()<D.max_tracking
        if barrage then
            local first=#warnings+1
            for _,deg in ipairs(D.fan[phase]) do warn(lane('barrage',angle+math.rad(deg),x,y),target,tick) end
            local drawn=measure and python.debug_ns_timestamp()
            view.reveal_fan()
            if measure then
                world.record('ART_FAN_TIMING',('group=%d lock_ns=%s geometry_ns=%s reveal_ns=%s')
                    :format(group,tostring(started),tostring(drawn),tostring(python.debug_ns_timestamp())))
            end
            -- Submit the projected fan before allocating the directional particles.
            for i=first,#warnings do
                view.warning_arrow(warnings[i])
                record_warning(warnings[i])
            end
            view.cue('barrage',group,actor.unit:get_point())
        end
        if tracking then
            local s=warn(lane('tracking',angle,x,y),target,tick)
            view.warning_arrow(s)
            record_warning(s)
            view.cue('tracking',group,actor.unit:get_point())
        end
        world.boss_action(barrage and 'barrage' or 'tracking')
        next_attack=tick+D.wait[phase]
    end
    local function target_valid(s)
        return s.target.life==s.target_life and combat.targetable(s.target)
    end
    local function fire(s,tick)
        if not combat.open_ranged(s.source,s.key) then cancel(s,'ticket');return end
        s.fired=tick;s.expires=tick+D[s.kind].lifetime
        view.fire(s);shots[#shots+1]=s
        event('BOSS_FIRE',s,('fired=%d expires=%d speed=%d damage=%d'):format(tick,s.expires,s.speed,s.damage))
    end
    local function advance(s,tick,heroes)
        if s.kind=='tracking' then
            if not target_valid(s) then finish(s,'target_invalid');return end
            if tick-s.fired>=D.tracking.straight then
                local hx,hy=position(s.target)
                local angle=math.atan(s.dy,s.dx)
                local diff=(math.atan(hy-s.y,hx-s.x)-angle+math.pi)%(2*math.pi)-math.pi
                angle=angle+math.max(-D.tracking.turn,math.min(D.tracking.turn,diff))
                s.dx,s.dy=math.cos(angle),math.sin(angle)
            end
        end
        local vx,vy=s.dx*s.speed,s.dy*s.speed
        local first,reason=terrain(world.layout,s.x,s.y,vx,vy,D[s.kind].body)
        local hit
        for _,hero in ipairs(heroes) do
            if combat.targetable(hero) then
                local hx,hy=position(hero)
                local prev=history[hero.id]
                local px,py=hx,hy
                -- A native reborn/teleport is discontinuous. Ordinary movement is swept.
                if prev and prev.life==hero.life and (hx-prev.x)^2+(hy-prev.y)^2<=75^2 then px,py=prev.x,prev.y end
                local t=first_contact(s.x,s.y,vx,vy,px,py,hx-px,hy-py,s.radius)
                if t and (t<first or t==first and hit and hero.id<hit.id) then first,hit,reason=t,hero,'hit' end
            end
        end
        local t=math.min(1,first)
        s.x,s.y=s.x+vx*t,s.y+vy*t
        view.move(s)
        if hit then
            local ok,why=combat.ranged(s.source,hit,s.damage,s.key)
            finish(s,ok and 'hit' or why,hit)
        elseif reason then finish(s,reason)
        elseif tick+1>=s.expires then finish(s,'timeout') end
    end
    local delay_first_fan=false
    local capture_fan=false
    function api.prepare_intro()
        if not actor then view.prepare(true) end
    end
    function api.start(source,initial)
        if actor then api.clear('restart') end
        delay_first_fan=false
        capture_fan=arg.lua_mifa_overlap=='yes' and arg.lua_mifa_capture=='yes'
        actor,phase,seq,group,cycle,paused=source,initial or 1,source.issued_ranged or 0,0,0,false
        next_attack=world.tick()+12
    end
    function api.change_phase(value)
        if value==phase then return end
        for _,s in ipairs(warnings) do cancel(s,'phase') end
        warnings={};phase,cycle=value,0
        delay_first_fan=value==2 and arg.lua_mifa_overlap=='yes' and arg.lua_mifa_delay_five_way=='yes'
        next_attack=world.tick()+12
    end
    function api.step(tick,allow_new)
        if not actor or paused then return end
        if not combat.alive(actor) then api.clear('boss_dead');return end
        view.prepare()
        local heroes=combat.heroes()
        if allow_new and tick>=next_attack then
            local target=combat.nearest(actor,heroes)
            if target and delay_first_fan then
                delay_first_fan=false
                next_attack=tick+32
                world.record('OVERLAP_DELAY_FAN',('due=%d shifted=%d'):format(tick,next_attack))
            elseif target then schedule(tick,target) end
        elseif phase==2 and cycle%2==1 and tick>=next_attack-4 and tracking_count()<D.max_tracking then
            local target=combat.nearest(actor,heroes)
            if target then
                local x,y=position(actor)
                local tx,ty=position(target)
                local s=lane('tracking',math.atan(ty-y,tx-x),x,y)
                s.target,s.target_id=target,target.id
                view.preview_tracking(s)
            end
        elseif tick>=next_attack-(cycle==0 and 12 or 3) and (phase~=2 or cycle%2==0)
            and view.can_preview_fan(phase,#D.fan[phase],tick) then
            local target=combat.nearest(actor,heroes)
            if target then
                local x,y=position(actor)
                local tx,ty=position(target)
                local angle=math.atan(ty-y,tx-x)
                local lanes={}
                for i,deg in ipairs(D.fan[phase]) do lanes[i]=lane('barrage',angle+math.rad(deg),x,y) end
                view.preview_fan(lanes)
            end
        end
        local pending={}
        for _,s in ipairs(warnings) do
            if not target_valid(s) then cancel(s,'target_invalid')
            elseif tick>=s.fire_at then fire(s,tick)
            else
                if s.hud_due and tick>=s.hud_due then view.show_deferred(s)
                elseif tick~=s.warned and tick%3==0 then view.draw(s) end
                pending[#pending+1]=s
            end
        end
        warnings=pending
        if capture_fan and #pending==5 and pending[1].stage==2 and tick>=pending[1].warned+3 then
            capture_fan=false
            view.capture_fan(pending)
        end
        local flying={}
        for _,s in ipairs(shots) do
            if not s.ended then advance(s,tick,heroes) end
            if not s.ended then flying[#flying+1]=s end
        end
        shots=flying
        history={}
        for _,h in ipairs(heroes) do
            local x,y=position(h)
            history[h.id]={life=h.life,x=x,y=y}
        end
    end
    function api.set_paused(value)
        if paused==value then return end
        paused=value
        if value then view.stop_audio() end
        for _,s in ipairs(warnings) do if s.arrow then s.arrow:set_animation_speed(value and 0 or 1) end end
        for _,s in ipairs(shots) do if s.fx then s.fx:set_animation_speed(value and 0 or 1) end end
    end
    function api.clear(reason)
        for _,s in ipairs(warnings) do cancel(s,reason or 'clear') end
        for _,s in ipairs(shots) do finish(s,reason or 'clear') end
        warnings,shots,history={},{},{}
        view.clear_warning_pool()
        view.stop_audio();actor=nil
    end
    function api.state()
        local function copy(list)
            local result={}
            for _,s in ipairs(list) do
                local item={}
                for _,k in ipairs({'id','key','group','stage','kind','target_id','target_life','x','y','ox','oy','dx','dy',
                    'radius','span','speed','damage','warned','fire_at','fired','expires'}) do item[k]=s[k] end
                result[#result+1]=item
            end
            return result
        end
        return {warnings=copy(warnings),shots=copy(shots),pending_count=#warnings,shot_count=#shots,
            homing_count=tracking_count(),paused=paused,next_attack=next_attack}
    end
    return api
end
return Attacks
