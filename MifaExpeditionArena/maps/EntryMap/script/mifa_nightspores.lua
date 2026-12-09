-- EV_001. Ordinary spores use the MP_001 event regions and the shared battle clock.
local Spores={}
local PICKUP_RADIUS,GROUND_CLEARANCE=80,50
-- Allow for the same centimetre conversion error as melee contact in mifa_enemy.
local PICKUP_DISTANCE2=(PICKUP_RADIUS+.001)^2
local MARK_FX=100511

local function distance2(x,y,tx,ty)
    return (x-tx)^2+(y-ty)^2
end

local function region_sites(layout)
    local sites={}
    for ring=0,2 do
        local count=ring==0 and 1 or ring*6
        for i=1,count do
            local angle=2*math.pi*(i-1)/count
            for _,name in ipairs({'event_west','event_east'}) do
                local r=layout.regions[name]
                local radius=ring*r.radius/2
                sites[#sites+1]={x=math.floor(r.x+radius*math.cos(angle)+.5),
                    y=math.floor(r.y+radius*math.sin(angle)+.5)}
            end
        end
    end
    return sites
end

function Spores.new(ctx,combat,options)
    options=options or {}
    local expedition=ctx.expedition or {}
    local start=options.start_tick or expedition.spores_start or 6000
    local deadline=options.deadline or expedition.spores_deadline or 7800
    local per_player=options.per_player or 4
    assert(start<deadline and math.type(per_player)=='integer' and per_player>0)
    local api={}
    local phase,targets='waiting',{}
    local participants,total,collected,ended,last_scan=nil,0,0,nil,nil
    local xs,ys={},{}

    function api.start_round(count)
        assert(math.type(count)=='integer' and count>=0 and count<=4)
        if phase=='waiting' and not participants then participants=count end
    end
    local function roster_size()
        local count=0
        for seat=1,4 do
            local h=combat.hero(seat)
            if h and not h.departed and h.player:is_alive() then count=count+1 end
        end
        return count
    end
    local function retire(m)
        if m.effect then m.effect:remove();m.effect=nil end
    end
    local function release_marks()
        for _,m in ipairs(targets) do retire(m) end
        targets={}
    end
    local function finish(outcome)
        if phase~='active' then return end
        phase,ended=outcome,ctx.tick()
        release_marks()
        ctx.record('SPORE_END',('id=EV_001 outcome=%s collected=%d total=%d deadline=%d')
            :format(outcome,collected,total,deadline))
        if ctx.feedback and (outcome=='success' or outcome=='timeout') then
            ctx.feedback.cue(outcome=='success' and 'event_success' or 'event_failed',nil,0,'r'..ctx.round()..'.spores')
        end
        if outcome=='success' and ctx.on_nightspores_success then
            ctx.on_nightspores_success{event='EV_001',round=ctx.round(),tick=ended,collected=collected,total=total}
        end
    end
    local function reject_reason(p,units)
        local layout,x,y=ctx.layout,p.x,p.y
        if not layout.contains(x,y,GROUND_CLEARANCE) then return 'boundary' end
        for _,rock in ipairs(layout.obstacles) do
            if distance2(x,y,rock.x,rock.y)<=(rock.radius+GROUND_CLEARANCE)^2 then return 'obstacle' end
        end
        local boss=layout.regions.boss
        if boss and distance2(x,y,boss.x,boss.y)<=(boss.radius+GROUND_CLEARANCE)^2 then return 'boss' end
        for _,m in ipairs(targets) do
            if distance2(x,y,m.x,m.y)<=(2*PICKUP_RADIUS)^2 then return 'spacing' end
        end
        local dest=ctx.point(x,y)
        for _,u in ipairs(units) do
            if u:can_walk_to(u:get_point(),dest) then return nil end
        end
        return 'navigation'
    end
    local function open()
        phase='active'
        local desired=participants*per_player
        local units={}
        for seat=1,4 do
            local h=combat.hero(seat)
            if combat.alive(h) then units[#units+1]=h.unit end
        end
        -- Search the reserve sites when a candidate is obstructed, too close or unreachable.
        local sites=options.candidates or region_sites(ctx.layout)
        for i,p in ipairs(sites) do
            if #targets>=desired then break end
            local reason=reject_reason(p,units)
            if reason then
                ctx.record('SPORE_SITE_REJECT',('candidate=%d reason=%s'):format(i,reason))
            else
                local slot=#targets+1
                local effect=y3.particle.create{type=MARK_FX,target=ctx.point(p.x,p.y),height=26,
                    scale=.60,immediate=true,time=-1}
                targets[slot]={slot=slot,x=p.x,y=p.y,effect=effect}
                ctx.record('SPORE_SPAWN',('slot=%d x=%g y=%g candidate=%d'):format(slot,p.x,p.y,i))
            end
        end
        total=#targets
        if total<desired then
            ctx.record('SPORE_TARGET_REDUCED',('requested=%d reachable=%d'):format(desired,total))
        end
        ctx.record('SPORE_OPEN',('id=EV_001 participants=%d requested=%d total=%d start=%d deadline=%d')
            :format(participants,desired,total,start,deadline))
        if total==0 then finish('insufficient_sites') end
    end
    function api.before_combat()
        if phase~='waiting' or (ctx.choice_paused and ctx.choice_paused()) then return end
        if not participants then api.start_round(roster_size()) end
        local tick=ctx.tick()
        if tick>=start then
            if tick<=deadline then open()
            else phase='active';finish('timeout') end
        end
    end
    function api.after_combat()
        if phase~='active' or (ctx.choice_paused and ctx.choice_paused()) then return end
        local tick=ctx.tick()
        if tick>deadline then finish('timeout');return end
        if last_scan==tick then return end
        last_scan=tick
        for seat=1,4 do
            local h=combat.hero(seat)
            if combat.alive(h) then
                local p=h.unit:get_point()
                xs[seat],ys[seat]=p:get_x(),p:get_y()
            else xs[seat]=nil end
        end
        local i=1
        while i<=#targets do
            local m=targets[i]
            local collector,best=nil,PICKUP_DISTANCE2
            for seat=1,4 do
                if xs[seat] then
                    local d=distance2(xs[seat],ys[seat],m.x,m.y)
                    if d<=PICKUP_DISTANCE2 and (not collector or d<best) then collector,best=seat,d end
                end
            end
            if collector then
                table.remove(targets,i)
                collected=collected+1
                retire(m)
                ctx.record('SPORE_PICKUP',('slot=%d player=%d collected=%d total=%d')
                    :format(m.slot,collector,collected,total))
            else i=i+1 end
        end
        if collected==total then finish('success')
        elseif tick==deadline then finish('timeout') end
    end
    function api.state()
        return {event='EV_001',phase=phase,participants=participants,total=total,collected=collected,
            remaining=total-collected,targets=targets,tick=ctx.tick(),deadline=deadline,ended=ended}
    end
    function api.clear(reason)
        if phase=='active' then finish(reason or 'cancelled') end
        phase,participants,total,collected,ended,last_scan='cleared',nil,0,0,nil,nil
    end
    function api.reset(reason,count)
        api.clear(reason or 'reset')
        phase='waiting'
        if count then api.start_round(count) end
    end
    return api
end
return Spores
