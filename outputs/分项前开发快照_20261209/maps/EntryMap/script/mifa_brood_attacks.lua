-- BS_002 prototype values in centimetres and 20 Hz battle ticks.
local Brood={tongue_half_width=82}
local clip_ray=require('mifa_spitter').first_terrain
local Outline=require 'mifa_brood_outline'
local Whirl=require 'mifa_owned_whirl'
local function point(u)
    local p=u:get_point()
    return p:get_x(),p:get_y()
end
function Brood.new(world,combat)
    local api={}
    local whirl=Whirl.new(world,combat)
    local outline=Outline.new(world,combat)
    local actor,warning
    local phase,group,seq,due,paused=1,0,0,0,false
    local function drop_warning()
        if not warning then return end
        for _,effect in ipairs(warning.marks) do effect:remove() end
        warning=nil
    end
    local function clear_attacks(reason)
        if warning then world.record('BROOD_CANCEL',('group=%d kind=%s reason=%s'):format(warning.group,warning.kind,reason)) end
        drop_warning()
        whirl.clear(reason)
        outline.clear()
    end
    local function hit(source,target,amount,id,kind)
        seq=seq+1
        local key=('r%d.v%d.%d'):format(world.round(),source.id,seq)
        if combat.open_ranged(source,key) then
            local ok=combat.ranged(source,target,amount,key)
            combat.close_ranged(source,key)
            if ok then world.record('BROOD_HIT',('group=%d kind=%s seat=%d key=%s'):format(id,kind,target.id,key)) end
        end
    end
    local function mark(w,x,y,fx,scale)
        local effect=y3.particle.create{type=fx,target=world.point(x,y),height=26,scale=scale,immediate=true,time=-1,
            angle=math.deg(math.atan(w.dy,w.dx))}
        if effect then w.marks[#w.marks+1]=effect end
    end
    local function lock(target,tick)
        local x,y=point(actor.unit)
        local tx,ty=point(target.unit)
        local vx,vy=tx-x,ty-y
        local d=math.sqrt(vx*vx+vy*vy)
        group=group+1
        local kind=phase>=2 and group%2==0 and 'whirl' or 'tongue'
        local dx,dy
        if d==0 then
            local facing=math.rad(actor.unit:get_facing())
            dx,dy=math.cos(facing),math.sin(facing)
        else dx,dy=vx/d,vy/d end
        local frac=clip_ray(world.layout,x,y,dx*1080,dy*1080,28)
        local span=1080*math.min(1,frac)
        local w={id=group,group=group,kind=kind,stage=phase,target_id=target.id,target_life=target.life,
                 radius=kind=='tongue' and Brood.tongue_half_width or Whirl.radius,
                 x=x,y=y,dx=dx,dy=dy,span=span,warned=tick,fire_at=tick+(kind=='tongue' and 24 or 32),marks={}}
        warning=w
        actor.unit:set_facing(math.deg(math.atan(dy,dx)),0)
        if kind=='tongue' then
            for at=65,span,95 do mark(w,x+dx*at,y+dy*at,101743,.48) end
            if span>40 then mark(w,x+dx*span,y+dy*span,101743,.72) end
        else
            local reach=math.min(span,d)
            w.x,w.y=x+dx*reach,y+dy*reach
            for i=1,8 do
                local angle=i*math.pi/4
                mark(w,w.x+w.radius*math.cos(angle),w.y+w.radius*math.sin(angle),101743,.43)
            end
        end
        if world.feedback then world.feedback.cue(kind=='tongue' and 'barrage' or 'tracking',world.point(w.x,w.y),actor.id,'brood.'..group) end
        if world.boss_action then world.boss_action(kind) end
        world.record('BROOD_WARN',('kind=%s group=%d stage=%d target=%d x=%.2f y=%.2f dx=%.7f dy=%.7f span=%.2f due=%d'):format(
            kind,group,phase,target.id,w.x,w.y,dx,dy,span,w.fire_at))
        due=tick+({105,94,78})[phase]
    end
    function api.start(source,initial)
        actor,phase,group,seq,paused=source,initial,0,source.issued_ranged or 0,false
        due=world.tick()+18
    end
    function api.prepare_intro() outline.prepare() end
    function api.step(tick,allow)
        if not actor or paused then return end
        outline.prepare()
        if warning and tick>=warning.fire_at then
            local w=warning
            world.record('BROOD_FIRE',('kind=%s group=%d stage=%d due=%d'):format(w.kind,w.group,phase,w.fire_at))
            if w.kind=='whirl' then whirl.start(actor,w)
            else
                for _,h in ipairs(combat.heroes()) do
                    local x,y=point(h.unit)
                    local ax,ay=x-w.x,y-w.y
                    local along=ax*w.dx+ay*w.dy
                    if combat.targetable(h) and along>=-1e-5 and along<=w.span+1e-5 and math.abs(ax*w.dy-ay*w.dx)<=w.radius+1e-5 then
                        hit(actor,h,14+(phase-1)*2,w.group,'tongue')
                    end
                end
            end
            drop_warning()
        end
        whirl.step(tick,hit)
        if not warning and allow and tick>=due then
            local nearest=combat.nearest(actor,combat.heroes())
            if nearest then lock(nearest,tick) end
        end
        outline.draw('tongue',warning and warning.kind=='tongue' and warning or nil)
        outline.draw('whirl',warning and warning.kind=='whirl' and warning or whirl.state())
    end
    function api.change_phase(next_phase)
        clear_attacks('phase')
        phase,due=next_phase,world.tick()+17
    end
    function api.set_paused(value)
        if paused==value then return end
        paused=value
        if value then clear_attacks('pause') else due=world.tick()+18 end
    end
    function api.clear(reason)
        clear_attacks(reason);actor=nil;paused=false
    end
    function api.state()
        local wind=whirl.state()
        return {warnings=warning and {warning} or {},shots=wind and {wind} or {},pending_count=warning and 1 or 0,
                shot_count=wind and 1 or 0,homing_count=0,paused=paused,next_attack=due}
    end
    return api
end
return Brood
