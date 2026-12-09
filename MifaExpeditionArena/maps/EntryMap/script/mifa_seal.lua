-- EV_002 training event. World coordinates are centimetres, time uses the battle clock.
local Seal = {}
local HZ=require('mifa_spell_build').hz
local BODY,SPACE=80,55
local MODEL,HP,TEMPLATE=100065,30,201339863
local BREAK_FX,BREAK_TICKS=102702,16

local function dist2(x,y,u,v) return (x-u)^2+(y-v)^2 end
local function road_distance2(x,y,a,b)
    local dx,dy=b[1]-a[1],b[2]-a[2]
    local length=dx*dx+dy*dy
    local along=length>0 and ((x-a[1])*dx+(y-a[2])*dy)/length or 0
    local t=math.min(1,math.max(0,along))
    return dist2(x,y,a[1]+t*dx,a[2]+t*dy)
end

function Seal.new(ctx,combat,test)
    local api={}
    local START=ctx.expedition and ctx.expedition.seal_start or 20*HZ
    local LIMIT=ctx.expedition and ctx.expedition.seal_deadline or 110*HZ
    local stage,remaining,ended='waiting',0,nil
    local marks,by_actor,extra={},{},{}
    local bursts={}
    local release=ctx.expedition and ctx.expedition.seal_release
    local deferred={}
    local layout=ctx.layout

    local function retire_bursts(all)
        for i=#bursts,1,-1 do
            local b=bursts[i]
            if all or ctx.tick()>=b.expires then
                b.effect:remove()
                table.remove(bursts,i)
            end
        end
    end

    local function appearance(m,a,phase,hp,fx)
        m.appearance=phase
        ctx.record('SEAL_ART_STATE',('slot=%d actor=%d model=%d phase=%s hp=%.2f fx=%d x=%d y=%d')
            :format(m.slot,a.id,MODEL,phase,hp,fx or 0,m.x,m.y))
    end

    local function eligible(p,picked,hero)
        local x,y=p.x,p.y
        if not layout.contains(x,y,BODY+SPACE) then return false,'boundary' end
        for _,rock in ipairs(layout.obstacles) do
            if dist2(x,y,rock.x,rock.y)<=(rock.radius+BODY+SPACE)^2 then return false,'rock' end
        end
        for _,road in ipairs(layout.roads) do
            for j=2,#road do
                if road_distance2(x,y,road[j-1],road[j])<=(layout.road_half_width+BODY+SPACE)^2 then
                    return false,'passage'
                end
            end
        end
        for _,q in ipairs(picked) do
            if dist2(x,y,q.x,q.y)<(2*(BODY+SPACE))^2 then return false,'spacing' end
        end
        local spawn=layout.regions.spawn
        if not hero or not hero:can_walk_to(ctx.point(spawn.x,spawn.y),ctx.point(x,y)) then
            return false,'unreachable'
        end
        return true
    end

    local function sites()
        local pool={}
        for _,p in ipairs(extra) do pool[#pool+1]=p end
        local west,east=layout.regions.event_west,layout.regions.event_east
        pool[#pool+1]={id='west_outer',x=west.x-west.radius,y=west.y}
        pool[#pool+1]={id='east_center',x=east.x,y=east.y}
        pool[#pool+1]={id='east_outer',x=east.x+east.radius,y=east.y}
        -- Interleave both authored event regions. The rings provide fallback positions
        -- when a road, a newly placed prop or native navigation excludes a site's centre.
        for ring=0,2 do
            local count=ring==0 and 1 or 12
            for i=1,count do
                local a=2*math.pi*(i-1)/count
                for _,name in ipairs({'event_west','event_east'}) do
                    local r=layout.regions[name]
                    local rad=ring*r.radius/2
                    pool[#pool+1]={id=name..'_'..ring..'_'..i,
                        x=math.floor(r.x+rad*math.cos(a)+.5),y=math.floor(r.y+rad*math.sin(a)+.5)}
                end
            end
        end
        local picked={}
        local hero
        for _,id in ipairs(ctx.roster()) do
            local u=ctx.hero(id)
            if u and u:is_exist() and u:is_alive() then hero=u; break end
        end
        for _,p in ipairs(pool) do
            local ok,reason=eligible(p,picked,hero)
            if ok then
                picked[#picked+1]=p
                if #picked==3 then break end
            else
                ctx.record('SEAL_REJECT',('site=%s x=%d y=%d reason=%s'):format(p.id,p.x,p.y,reason))
            end
        end
        return picked
    end

    local function clear(reason)
        for _,m in ipairs(marks) do
            if m.actor then
                by_actor[m.actor]=nil
                combat.remove(m.actor,reason)
                m.actor=nil
            end
        end
        marks,by_actor={},{}
    end
    local function finish(result)
        if stage~='active' then return end
        stage,ended=result,ctx.tick()
        ctx.record('SEAL_END',('id=EV_002 outcome=%s left=%d elapsed=%d deadline=%d')
            :format(result,remaining,ended-START,LIMIT))
        if ctx.feedback and (result=='success' or result=='timeout') then
            local cue=result=='success' and 'event_success' or 'event_failed'
            ctx.feedback.cue(cue,nil,0,'r'..ctx.round()..'.seal')
        end
        clear(result)
        if result=='success' and ctx.on_seal_success then
            ctx.on_seal_success({event='EV_002',round=ctx.round(),tick=ended})
        end
    end
    local function open()
        local points=sites()
        stage,remaining='active',3
        if #points~=3 then finish('insufficient_sites'); return end
        ctx.record('SEAL_OPEN',('id=EV_002 count=3 start=%d deadline=%d'):format(START,LIMIT))
        for i,p in ipairs(points) do
            local unit=y3.unit.create_unit(y3.player.get_by_id(31),TEMPLATE,ctx.point(p.x,p.y),180)
            if not unit then finish('spawn_failed'); return end
            unit:set_point(ctx.point(p.x,p.y),false)
            unit:replace_model(MODEL)
            unit:set_scale(1)
            unit:set_name(('缚兽封像 %d'):format(i))
            unit:set_name_show_type('单位名')
            unit:set_blood_bar_type(65537)
            unit:set_alert_range(0)
            for _,flag in ipairs({'禁止普攻','禁止移动','禁止施法','无法被攻击'}) do unit:add_state(flag) end
            local a=combat.register_objective(unit,'OB_009',HP)
            local m={slot=i,site=p.id,x=p.x,y=p.y,actor=a,hp=HP}
            marks[i],by_actor[a]=m,m
            ctx.record('SEAL_SPAWN',('object=OB_009 slot=%d site=%s actor=%d unit=%d model=%d x=%d y=%d hp=%d')
                :format(i,p.id,a.id,unit:get_id(),unit:get_model(),p.x,p.y,HP))
            appearance(m,a,'intact',HP)
        end
    end
    local function release_beast(order)
        local m=order.mark
        for ring=0,3 do
            local points=ring==0 and 1 or 8
            for i=1,points do
                local angle=(i-1)*math.pi/4
                local x=m.x+math.floor(160*ring*math.cos(angle)+.5)
                local y=m.y+math.floor(160*ring*math.sin(angle)+.5)
                local clear=true
                for _,other in ipairs(marks) do
                    if other.actor and dist2(x,y,other.x,other.y)<(BODY+SPACE)^2 then clear=false;break end
                end
                if clear then
                    local actor,reason=ctx.spawn_seal_enemy(x,y,{kind=release.kind,seal_release=true})
                    if actor then
                        ctx.record('SEAL_RELEASE',('slot=%d seal=%d ordinal=%d target=%d kind=%s x=%d y=%d')
                            :format(m.slot,order.seal,order.ordinal,actor.id,actor.kind,x,y))
                        return true
                    end
                    if reason=='cap' then
                        order.retry=ctx.tick()+HZ
                        return false,reason
                    end
                end
            end
        end
        order.retry=ctx.tick()+HZ
        return false
    end
    function api.on_death(a)
        local m=by_actor[a]
        if not m or stage~='active' then return end
        if a.last_kind~='spell' then
            -- A removed or externally killed prop cannot be claimed as a player spell kill.
            finish('object_lost')
            return
        end
        -- Retire the target's receipt before removing its native unit, whose
        -- lifetime callbacks may be dispatched again during this battle tick.
        by_actor[a],m.actor=nil,nil
        remaining=remaining-1
        combat.remove(a,'destroyed')
        local effect=y3.particle.create{type=BREAK_FX,target=ctx.point(m.x,m.y),height=28,
            scale=.62,time=-1,immediate=true}
        if effect then
            bursts[#bursts+1]={effect=effect,expires=ctx.tick()+BREAK_TICKS}
        end
        appearance(m,a,'destroyed',0,effect and BREAK_FX)
        ctx.record('SEAL_BREAK',('slot=%d actor=%d source=%d cast=%s left=%d'):format(m.slot,a.id,a.last_source,a.last_key,remaining))
        if release then
            for ordinal=1,release.count do
                local order={mark=m,seal=a.id,ordinal=ordinal}
                local released,reason=release_beast(order)
                if not released then
                    deferred[#deferred+1]=order
                    ctx.record('SEAL_RELEASE_WAIT',('slot=%d seal=%d ordinal=%d reason=%s'):format(m.slot,a.id,ordinal,reason or 'no_site'))
                end
            end
        end
        if remaining==0 then finish('success') end
    end
    function api.before_combat()
        if stage=='waiting' and ctx.tick()>=START then open() end
    end
    function api.after_combat()
        retire_bursts(false)
        for i=#deferred,1,-1 do
            local order=deferred[i]
            if ctx.tick()>=order.retry and release_beast(order) then table.remove(deferred,i) end
        end
        if stage~='active' then return end
        for _,m in ipairs(marks) do
            if m.actor then
                local unit=m.actor.unit
                if not unit:is_exist() or not unit:is_alive() then finish('object_lost'); return end
                local hp=unit:get_hp()
                if hp~=m.hp then
                    m.hp=hp
                    if m.appearance~='damaged' then
                        y3.game.set_object_color(unit,244,131,86,55)
                        unit:set_name(('缚兽封像 %d · 受损'):format(m.slot))
                        appearance(m,m.actor,'damaged',hp)
                    end
                    ctx.record('SEAL_DAMAGED',('slot=%d hp=%.2f'):format(m.slot,hp))
                end
            end
        end
        -- Combat has resolved all projectiles and deaths for this tick. A last
        -- lethal hit at LIMIT already locked success in on_death.
        if ctx.tick()>=LIMIT then finish('timeout') end
    end
    function api.state()
        return {phase=stage,remaining=remaining,targets=marks,tick=ctx.tick(),deadline=LIMIT,ended=ended}
    end
    function api.clear(reason)
        retire_bursts(true)
        deferred={}
        if stage=='active' then finish(reason or 'cleared') else clear(reason or 'cleared') end
        stage,remaining,ended,extra='cleared',0,nil,{}
    end
    function api.reset(reason)
        api.clear(reason or 'reset')
        stage='waiting'
    end
    if test then
        function api.test_window(start_tick,end_tick)
            assert(stage=='waiting' and start_tick<end_tick)
            START,LIMIT=start_tick,end_tick
        end
        function api.test_candidates(list)
            assert(stage=='waiting')
            extra=list
        end
    end
    return api
end
return Seal
