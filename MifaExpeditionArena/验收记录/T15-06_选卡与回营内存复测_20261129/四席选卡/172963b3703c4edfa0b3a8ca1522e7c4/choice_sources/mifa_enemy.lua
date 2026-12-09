-- Both enemy types choose from the same active hero seats on the shared 20 Hz clock.
local Enemy = {}
local Spitter = require 'mifa_spitter'
local DAMAGE, REACH, COOLDOWN = 6, 150, 30
local PACK_WINDUP, MISS_RECOVERY = 10, 12
local FIRST, PERIOD, THINK = 10, 40, 5
local EDGE_CLEARANCE, PLAYER_CLEARANCE, UNIT_SPACING = 75, 650, 130
local ROAD_CLEARANCE=155 -- Reserve the centre lane around the MP_001 loop and both exits.
-- The ground-unit template has no unit ECA or abilities.
-- The training fixture immobilizes only its own instance. Crawlers receive native move orders.
local Templates=require 'mifa_enemy_templates'
local crawler = {name='灰壳爬兽',model=203042,hp=30,speed=165}
local natural_order = {'EN_001','EN_001','EN_005'}
-- Each pack approaches from one entry. Every offset is checked against the
-- same player clearance, obstacles, escape lanes, native paths and live crowd.
local formation={{0,0},{180,0},{0,180},{-180,0},{0,-180},{180,180},{-180,180},{-180,-180},{180,-180}}
local approach_lanes={0,1,-1,.5,-.5,.8}

local function square_distance(x,y,tx,ty)
    return (tx-x)^2 + (ty-y)^2
end

local function segment_touches_rock(x,y,tx,ty,rocks)
    local dx,dy=tx-x,ty-y
    local length=dx*dx+dy*dy
    for _,rock in ipairs(rocks) do
        local t=length>0 and ((rock.x-x)*dx+(rock.y-y)*dy)/length or 0
        t=math.max(0,math.min(1,t))
        if square_distance(x+t*dx,y+t*dy,rock.x,rock.y)<=rock.radius^2 then return true end
    end
    return false
end

function Enemy.new(ctx)
    local api={}
    local legacy=arg.lua_mifa_legacy_enemy_models=='yes'
    local test_lives=arg.lua_mifa_enemy_life_combat=='yes' or arg.lua_mifa_camp_memory=='yes'
    local lifetimes=ctx.expedition and not legacy and test_lives and require('mifa_enemy_lifetime').new(ctx.record)
    ctx.enemy_lifetimes=lifetimes
    local ranged=Spitter.new(ctx)
    api.set_paused=ranged.set_paused
    api.visible_lanes=ranged.visible_lanes
    local active={}
    local spawning,ai=true,true
    local attempt,cursor,spawned=0,1,0
    local points=ctx.layout.enemy_spawn_points
    local live_heroes=ctx.heroes
    local function spawn_heroes()
        return ctx.expedition and ctx.expedition.living_heroes() or live_heroes()
    end
    -- A spawn search or one AI pass reads the same four native positions many times.
    -- A successful melee hit rebuilds this snapshot before the next enemy chooses.
    local function hero_positions(heroes,include_protected)
        local positions={}
        for _,h in ipairs(heroes) do
            if ctx.targetable(h) or include_protected and ctx.alive(h) then
                local point=h.unit:get_point()
                positions[#positions+1]={hero=h,point=point,x=point:get_x(),y=point:get_y()}
            end
        end
        return positions
    end
    local function closest_hero(x,y,heroes)
        local chosen,dist=nil,math.huge
        for _,p in ipairs(heroes) do
            local d=square_distance(x,y,p.x,p.y)
            if d<dist or (d==dist and chosen and p.hero.id<chosen.hero.id) then chosen,dist=p,d end
        end
        return chosen and chosen.hero,math.sqrt(dist),chosen
    end
    function api.cap()
        if ctx.expedition then return ctx.expedition.parameters(ctx.tick()).cap end
        return 3+2*#live_heroes()
    end
    function api.targets()
        local actors={}
        for _,mob in ipairs(active) do
            if ctx.alive(mob.actor) then actors[#actors+1]=mob.actor end
        end
        return actors
    end
    function api.target(enemy)
        for _,mob in ipairs(active) do
            if mob.actor==enemy and ctx.alive(enemy) then return mob.current end
        end
    end
    function api.ranged_counts() return ranged.counts() end
    local function valid(x,y,fixture,heroes,crowd)
        if not ctx.layout.contains(x,y,EDGE_CLEARANCE) then return false,'wall' end
        for _,rock in ipairs(ctx.layout.obstacles) do
            if square_distance(x,y,rock.x,rock.y)<=(rock.radius+EDGE_CLEARANCE)^2 then return false,'rock' end
        end
        local safe=ctx.layout.regions.spawn
        if not fixture and square_distance(x,y,safe.x,safe.y)<=(safe.radius+EDGE_CLEARANCE)^2 then
            return false,'safe_zone'
        end
        if not fixture and ctx.expedition and ctx.layout.road_distance(x,y)<=ROAD_CLEARANCE then
            return false,'road_lane'
        end
        local h,d,nearest=closest_hero(x,y,heroes)
        if not h then return false,'no_hero' end
        if not fixture and d<PLAYER_CLEARANCE then return false,'near_player' end
        if not fixture then
            for i,mob in ipairs(active) do
                -- Memoize only positions actually reached by this synchronous search.
                local loc=crowd[i]
                if loc==nil then
                    if ctx.alive(mob.actor) then
                        local point=mob.actor.unit:get_point()
                        loc={x=point:get_x(),y=point:get_y()}
                    else loc=false end
                    crowd[i]=loc
                end
                if loc and square_distance(x,y,loc.x,loc.y)<UNIT_SPACING^2 then return false,'occupied' end
            end
        end
        local dest=ctx.point(x,y)
        if not h.unit:can_walk_to(nearest.point,dest) then return false,'unwalkable' end
        return true,'ok'
    end
    function api.valid(x,y,opts)
        return valid(x,y,opts and opts.fixture==true,hero_positions(spawn_heroes(),ctx.expedition~=nil),{})
    end
    local function create(x,y,opts)
        local kind=opts.kind or 'EN_001'
        if kind~='EN_001' and kind~='EN_005' then return nil,'unknown_kind' end
        local style=kind=='EN_005' and Spitter.style or crawler
        local owner,point=y3.player.get_by_id(31),ctx.point(x,y)
        local unit,template,model_path,reused
        if lifetimes and not opts.fixture then unit,template,model_path,reused=lifetimes.take(owner,style.model,point) end
        if not unit then unit,template,model_path=Templates.create(owner,style.model,point,legacy) end
        if not unit then return nil,'create_failed' end
        if kind=='EN_001' then y3.game.set_object_color(unit,102,118,138,44) end
        unit:set_name(style.name)
        unit:set_blood_bar_type(65537)
        unit:set_name_show_type('单位名')
        if not reused or not unit:has_state('禁止普攻') then unit:add_state('禁止普攻') end
        if not reused or not unit:has_state('禁止施法') then unit:add_state('禁止施法') end
        unit:set_alert_range(0)
        unit:set_attr('移动速度',style.speed)
        unit:set_attr('生命恢复',0)
        unit:set_attr('百分比生命恢复',0)
        local actor=ctx.register_enemy(unit,kind,opts.hp or style.hp)
        actor.base_move_speed=unit:get_attr('移动速度')
        local detail=('target=%d template=%d model=%d hp=%.2f invulnerable=%d kind=%s model_path=%s')
            :format(actor.id,template,unit:get_model(),unit:get_hp(),unit:has_state('无敌') and 1 or 0,kind,model_path)
        if lifetimes then
            detail=detail..(' unit=%d managed=%d reused=%d'):format(unit:get_id(),reused~=nil and 1 or 0,reused and 1 or 0)
        end
        ctx.record('ENEMY_CREATED',detail)
        active[#active+1]={actor=actor,stationary=opts.stationary==true,grouped=opts.pack_slot~=nil,
            lane=opts.pack_slot and approach_lanes[opts.pack_slot],next_attack=ctx.tick(),next_path=0}
        return actor
    end
    function api.spawn(x,y,opts)
        opts=opts or {}
        local ok,reason=api.valid(x,y,opts)
        if not ok then return nil,reason end
        return create(x,y,opts)
    end
    if ctx.mobload_test then
        -- Verify static geometry and the native walk route before a dense crowd
        -- surrounds the reference hero. Live enemies still use native movement.
        function api.prepare_load_site(x,y)
            local ok=api.valid(x,y,{fixture=true})
            if ok then
                return function(kind) return create(x,y,{kind=kind}) end
            end
        end
    end
    function api.reset()
        ranged.reset()
        active={}
        spawning,ai,attempt,cursor,spawned=true,true,0,1,0
    end
    function api.set_spawning(value)
        spawning=value==true
    end
    function api.set_ai(value)
        ai=value==true
        ranged.set_ai(ai)
        if not ai then
            for _,mob in ipairs(active) do
                if ctx.alive(mob.actor) then mob.actor.unit:stop() end
                mob.next_path=0
                mob.walking=false
                mob.strike_at=nil
                mob.current, mob.target, mob.target_life = nil, nil, nil
            end
        end
    end
    local function spawn_beat(directive)
        attempt=attempt+1
        local heroes=spawn_heroes()
        local count,cap=#api.targets(),directive and directive.cap or 3+2*#heroes
        local function event(name,reason,p,nearest,actor)
            ctx.record(name,('attempt=%d point=%s x=%d y=%d nearest=%.2f alive=%d cap=%d target=%d reason=%s kind=%s')
                :format(attempt,p and p.id or 'none',p and p.x or 0,p and p.y or 0,nearest or -1,
                    count+(actor and 1 or 0),cap,actor and actor.id or 0,reason,actor and actor.kind or 'none'))
            if directive then
                directive.result,directive.actor_id,directive.alive_before=reason,actor and actor.id or 0,count
                ctx.record('EXPEDITION_SPAWN',('attempt=%d stage=%d online=%d living=%d interval=%d next_tick=%d cap=%d alive_before=%d ranged=%d melee=%d selected=%s actor=%d result=%s point=%s road_cm=%.2f floor=%d pack=%d slot=%d ranged_alive=%d ranged_cap=%d')
                    :format(attempt,directive.stage,directive.online,directive.living,directive.interval,directive.next_tick,
                        cap,count,directive.ranged,directive.melee,directive.kind,actor and actor.id or 0,reason,p and p.id or 'none',
                        p and ctx.layout.road_distance(p.x,p.y) or -1,directive.floor,directive.pack,directive.pack_slot,directive.ranged_alive,directive.ranged_cap))
            end
        end
        if #heroes==0 then event('ENEMY_SPAWN_SKIP','no_hero'); return end
        if count>=cap then event('ENEMY_SPAWN_SKIP','cap'); return end
        local positions,crowd=hero_positions(heroes,ctx.expedition~=nil),{}
        -- Prefer the players' neighbourhood. Within one distance band rotate in map order.
        local ordered={}
        for offset=0,#points-1 do
            local index=(cursor+offset-1)%#points+1
            local p=points[index]
            local _,distance=closest_hero(p.x,p.y,positions)
            ordered[#ordered+1]={p=p,index=index,offset=offset,distance=distance,band=math.floor(distance/350)}
        end
        table.sort(ordered,function(a,b)
            if directive and directive.anchor and (a.index==directive.anchor)~=(b.index==directive.anchor) then
                return a.index==directive.anchor
            end
            if a.band==b.band then return a.offset<b.offset end
            return a.band<b.band
        end)
        for _,c in ipairs(ordered) do
            for offset=0,(directive and #formation-1 or 0) do
                local p=c.p
                local nearest=c.distance
                if directive then
                    local delta=formation[(directive.pack_slot-1+offset)%#formation+1]
                    p={x=p.x+delta[1],y=p.y+delta[2],id=p.id}
                end
                if valid(p.x,p.y,false,positions,crowd) then
                    local actor,reason=create(p.x,p.y,{kind=directive and directive.kind or natural_order[spawned%#natural_order+1],pack_slot=directive and directive.pack_slot})
                    if directive then
                        local _,distance=closest_hero(p.x,p.y,positions)
                        nearest=distance
                    end
                    if actor then
                        cursor=c.index%#points+1; spawned=spawned+1
                        if directive then directive.entry_index=c.index;ctx.expedition.accept(directive) end
                    end
                    event(actor and 'ENEMY_SPAWN' or 'ENEMY_SPAWN_SKIP',reason or 'ok',p,nearest,actor)
                    return
                end
            end
        end
        event('ENEMY_SPAWN_SKIP','no_valid_point')
    end
    local function think(mob,tick,heroes)
        if mob.stationary then return end
        local actor=mob.actor
        local pos=actor.unit:get_point()
        local x,y=pos:get_x(),pos:get_y()
        local h,dist,nearest=closest_hero(x,y,heroes)
        local changed=mob.current~=h or (h and mob.target_life~=h.life)
        if changed then
            mob.strike_at=nil
            ctx.record('ENEMY_TARGET',('enemy=%d player=%d distance=%.2f previous=%d kind=%s life=%d')
                :format(actor.id,h and h.id or 0,h and dist or -1,mob.target or 0,actor.kind,h and h.life or 0))
            mob.current,mob.target,mob.target_life=h,h and h.id,h and h.life
            if not h then
                actor.unit:stop()
                mob.walking, mob.next_path=false,0
            end
        end
        if actor.kind=='EN_005' then ranged.think(mob,tick,h,dist); return end
        if not h then return end
        local dest=nearest.point
        local tx,ty=nearest.x,nearest.y
        local reachable_hit=dist<=REACH and not segment_touches_rock(x,y,tx,ty,ctx.layout.obstacles)
        if mob.grouped then
            if mob.strike_at then
                if tick<mob.strike_at then return end
                mob.strike_at=nil
                if not reachable_hit then
                    mob.next_attack=tick+MISS_RECOVERY
                    ctx.record('ENEMY_MELEE_MISS',('enemy=%d player=%d distance=%.2f'):format(actor.id,h.id,dist))
                end
            elseif reachable_hit and tick>=mob.next_attack then
                actor.unit:stop();mob.walking=false
                actor.unit:set_facing(pos:get_angle_with(dest),0)
                actor.unit:play_animation('attack1',1,0,-1,false,true)
                mob.strike_at=tick+PACK_WINDUP
                ctx.record('ENEMY_MELEE_WINDUP',('enemy=%d player=%d resolve=%d distance=%.2f'):format(actor.id,h.id,mob.strike_at,dist))
                return
            end
        end
        if reachable_hit then
            if mob.walking then actor.unit:stop();mob.walking=false end
            if tick>=mob.next_attack then
                local ok,_,key=ctx.melee(actor,h,DAMAGE,REACH)
                if ok then
                    mob.next_attack=tick+COOLDOWN
                    actor.unit:set_facing(pos:get_angle_with(dest),0)
                    if not mob.grouped then actor.unit:play_animation('attack1',1,0,-1,false,true) end
                    if ctx.actions then ctx.actions.native_clip(actor,'melee','attack1',key) end
                    ctx.record('ENEMY_MELEE',('enemy=%d player=%d distance=%.2f damage=%d next=%d')
                        :format(actor.id,h.id,dist,DAMAGE,mob.next_attack))
                    return true
                end
            end
        elseif changed or not mob.walking or (tick>=mob.next_path and
            (not actor.unit:is_moving() or square_distance(mob.goal_x,mob.goal_y,tx,ty)>=65^2)) then
            local goal=dest
            if mob.grouped and dist>REACH+60 and mob.lane~=0 then
                local offset=mob.lane*math.min(225,(dist-REACH)*.65)
                local gx,gy=tx-(ty-y)/dist*offset,ty+(tx-x)/dist*offset
                if ctx.layout.contains(gx,gy,EDGE_CLEARANCE) then
                    local flank=ctx.point(gx,gy)
                    if actor.unit:can_walk_to(pos,flank) then goal=flank end
                end
            end
            actor.unit:move_to_pos(goal)
            mob.goal_x,mob.goal_y,mob.next_path,mob.walking=tx,ty,tick+10,true
        end
    end
    function api.step(tick)
        -- Combat owns death callbacks, the death animation delay, and removal of native units.
        local ranged_alive=0
        for i=#active,1,-1 do
            local actor=active[i].actor
            if not ctx.alive(actor) then table.remove(active,i)
            elseif actor.kind=='EN_005' then ranged_alive=ranged_alive+1 end
        end
        if ctx.expedition then
            ctx.expedition.step(tick)
            local d=spawning and ctx.expedition.decision(tick,#active,ranged_alive)
            if d then spawn_beat(d) end
        elseif spawning and tick>=FIRST and (tick-FIRST)%PERIOD==0 then
            spawn_beat()
        end
        if ai and tick%THINK==0 then
            local heroes=live_heroes()
            local positions=hero_positions(heroes,false)
            for _,mob in ipairs(active) do
                if think(mob,tick,positions) then positions=hero_positions(heroes,false) end
            end
        end
        ranged.step(tick)
    end
    return api
end
return Enemy

