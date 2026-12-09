-- EV_004 counts ordinary enemies killed in the marked circle on the battle clock.
local Rite={radius=300,kills_per_seat=2}
local INSIDE2=(Rite.radius+.001)^2 -- Y3 converts native positions to centimetres.
local ORDINARY={EN_001=true,EN_005=true,EN_012=true}
local RIM_FX,CENTER_FX,SEGMENTS=101743,100237,16

function Rite.new(world,combat,options)
    options=options or {}
    local expedition=world.expedition or {}
    local start=options.start_tick or expedition.rite_start or 8000
    local deadline=options.deadline or expedition.rite_deadline or 9200
    assert(start<deadline)
    local api={}
    local phase,participants,total,collected,ended='waiting',nil,0,0,nil
    local center,targets,marks,seen=nil,{},{},{}

    function api.start_round(count)
        assert(math.type(count)=='integer' and count>=0 and count<=4)
        if phase=='waiting' and not participants then participants=count end
    end
    local function retire()
        for _,fx in ipairs(marks) do fx:remove() end
        marks,targets,seen={},{},{}
        center=nil
    end
    local function finish(outcome)
        if phase~='active' then return end
        phase,ended=outcome,world.tick()
        retire()
        world.record('FIRE_RITE_END',('id=EV_004 outcome=%s collected=%d total=%d deadline=%d')
            :format(outcome,collected,total,deadline))
        if world.feedback and (outcome=='success' or outcome=='timeout') then
            world.feedback.cue(outcome=='success' and 'event_success' or 'event_failed',nil,0,'r'..world.round()..'.rite')
        end
        if outcome=='success' and world.on_fire_rite_success then
            world.on_fire_rite_success{event='EV_004',round=world.round(),tick=ended,collected=collected,total=total}
        end
    end
    local function reachable(p)
        local layout=world.layout
        local clearance=Rite.radius+50
        if not layout.contains(p.x,p.y,clearance) then return false end
        for _,rock in ipairs(layout.obstacles) do
            if (p.x-rock.x)^2+(p.y-rock.y)^2<=(clearance+rock.radius)^2 then return false end
        end
        local boss=layout.regions.boss
        if boss and (p.x-boss.x)^2+(p.y-boss.y)^2<=(clearance+boss.radius)^2 then return false end
        local dest=world.point(p.x,p.y)
        for seat=1,4 do
            local h=combat.hero(seat)
            if combat.alive(h) and h.unit:can_walk_to(h.unit:get_point(),dest) then return true end
        end
        return false
    end
    local function mark(fx,x,y,height,scale,angle)
        local effect=y3.particle.create{type=fx,target=world.point(x,y),height=height,scale=scale,
            angle=angle,immediate=true,time=-1}
        if effect then marks[#marks+1]=effect end
    end
    local function open()
        phase='active'
        total=participants*Rite.kills_per_seat
        if total==0 then finish('no_participants');return end
        local r=world.layout.regions
        for _,p in ipairs(options.candidates or {r.event_west,r.event_east}) do
            if reachable(p) then center={x=p.x,y=p.y};break end
        end
        if not center then finish('unreachable');return end
        targets[1]=center
        mark(CENTER_FX,center.x,center.y,15,.55,0)
        for i=0,SEGMENTS-1 do
            local angle=i*360/SEGMENTS
            local a=math.rad(angle)
            mark(RIM_FX,center.x+Rite.radius*math.cos(a),center.y+Rite.radius*math.sin(a),7,.3,angle+90)
        end
        world.record('FIRE_RITE_OPEN',('id=EV_004 participants=%d total=%d x=%g y=%g radius=%d start=%d deadline=%d')
            :format(participants,total,center.x,center.y,Rite.radius,start,deadline))
    end
    function api.before_combat()
        if phase~='waiting' or (world.choice_paused and world.choice_paused()) then return end
        if not participants then
            local n=0
            for seat=1,4 do
                local h=combat.hero(seat)
                if h and not h.departed and h.player:is_alive() then n=n+1 end
            end
            api.start_round(n)
        end
        local tick=world.tick()
        if tick>deadline then phase='active';finish('timeout')
        elseif tick>=start then open() end
    end
    function api.on_enemy_death(actor,x,y)
        if phase~='active' or collected>=total or (world.choice_paused and world.choice_paused()) then return false end
        local tick=world.tick()
        if tick>deadline or not actor or actor.team~='enemy' or not ORDINARY[actor.kind] or
            not actor.death_recorded or actor.round~=world.round() or actor.death_tick~=tick or
            not actor.last_source or not combat.hero(actor.last_source) then return false end
        if (seen[actor.id] or 0)>=actor.life then return false end
        seen[actor.id]=actor.life
        if (x-center.x)^2+(y-center.y)^2>INSIDE2 then return false end
        collected=collected+1
        world.record('FIRE_RITE_KILL',('target=%d life=%d kind=%s player=%d x=%.3f y=%.3f collected=%d total=%d')
            :format(actor.id,actor.life,actor.kind,actor.last_source,x,y,collected,total))
        return true
    end
    function api.after_combat()
        if phase~='active' or (world.choice_paused and world.choice_paused()) then return end
        -- All deaths for this combat tick precede deadline resolution and reward selection.
        if collected>=total then finish('success')
        elseif world.tick()>=deadline then finish('timeout') end
    end
    function api.state()
        return {event='EV_004',phase=phase,participants=participants,total=total,collected=collected,
            remaining=total-collected,radius=Rite.radius,center=center,targets=targets,tick=world.tick(),deadline=deadline,ended=ended}
    end
    function api.clear(reason)
        if phase=='active' then finish(reason or 'cancelled') end
        phase,participants,total,collected,ended='cleared',nil,0,0,nil
    end
    function api.reset(reason,count)
        api.clear(reason or 'reset')
        phase='waiting'
        if count then api.start_round(count) end
    end
    return api
end
return Rite
