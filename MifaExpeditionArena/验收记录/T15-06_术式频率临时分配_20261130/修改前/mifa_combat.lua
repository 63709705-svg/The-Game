-- Native damage, cast receipts and simulation time share one combat instance per arena.
local Combat = {}
local Build = require 'mifa_spell_build'
local Area = require 'mifa_area_spells'
local Elements = require 'mifa_elements'
local SPELL = {speed_per_tick=60,lifetime=60,friendly_percent=10}
local AREA_SPELLS={'SP_007','SP_013'}
local EXPANDED_AUTO_SPELLS={'SP_007','SP_013','SP_006'}
local CREDIT_SCALE=10000

local function position(actor)
    local p = actor.unit:get_point()
    return p:get_x(), p:get_y()
end

-- Entry distance for the projectile center along this tick's segment. A circle already touching starts at zero.
local function entry_distance(dx, dy, ux, uy, length, radius)
    if dx*dx + dy*dy <= radius*radius then return 0 end
    local along = dx*ux + dy*uy
    if along <= 0 or along > length + radius then return nil end
    local across = dx*uy - dy*ux
    if math.abs(across) > radius then return nil end
    local entry = math.max(0, along - math.sqrt(math.max(0, radius*radius - across*across)))
    if entry <= length then return entry end
end

local function show_friendly_hit(source, target, loss)
    y3.player.with_local(function(viewer)
        local seat = viewer:get_id()
        local amount = ('%.2f'):format(loss):gsub('0+$',''):gsub('%.$','')
        if seat == source.id then
            y3.ui.display_message(viewer, ('误伤 P%d · %s 伤害'):format(target.id,amount), 1.5, false)
        elseif seat == target.id then
            y3.ui.display_message(viewer, ('被 P%d 误伤 · %s 伤害'):format(source.id,amount), 1.5, false)
        end
    end)
end

function Combat.new(ctx)
    local api = {}
    local auto_spells=ctx.expanded_spells and EXPANDED_AUTO_SPELLS or AREA_SPELLS
    local actions=require('mifa_unit_actions').new(ctx)
    ctx.actions=actions
    local actors, guests, heroes, pending = {}, {}, {}, {}
    local objectives = {}
    local ranged_tickets, absent_roles = {}, {}
    local boss_actor
    local impacts = {}
    local next_enemy, next_cast = 10, 0
    local auto = true
    local bursts, finished, paused = {}, false, false

    local function report_cancel(ticket,reason)
        ctx.record('BURST_CANCEL',('source=%d burst=%d shot=2 due=%d reason=%s')
            :format(ticket.source.id,ticket.first,ticket.due,reason))
    end
    local function cancel_bursts(source,reason)
        if api.cardinal then api.cardinal.cancel(source) end
        for i=#bursts,1,-1 do
            if not source or bursts[i].source==source then
                report_cancel(table.remove(bursts,i),reason)
            end
        end
    end
    function api.pending_bursts()
        return #bursts+(api.cardinal and api.cardinal.pending() or 0)
    end

    local function registered(actor)
        return actor and actor.round == ctx.round() and actors[actor.id] == actor
    end
    function api.alive(actor)
        return registered(actor) and not actor.locked and not actor.departed and not actor.ghost
            and actor.unit:is_exist() and actor.unit:is_alive()
            and (not actor.player or actor.player:is_alive())
    end
    function api.targetable(actor)
        return api.alive(actor) and not actor.unit:has_state('无敌')
    end
    local function died(actor)
        if not registered(actor) or actor.death_recorded then return end
        actor.locked, actor.death_recorded, actor.deaths = true, true, actor.deaths+1
        actions.died(actor)
        if actor.team=='hero' then cancel_bursts(actor,'source_dead') end
        if actor.team=='objective' then
            if ctx.on_objective_death then ctx.on_objective_death(actor) end
            return
        end
        if actor.team == 'enemy' then
            actor.retire_at = ctx.tick()+20
            api.elements.remove_target(actor,'target_dead')
        end
        ctx.record('UNIT_DIED', ('key=%s kind=%s source=%d target=%d team=%s deaths=%d hits=%d life=%d')
            :format(actor.last_key or 'native', actor.last_kind or 'native', actor.last_source or 0,
                actor.id, actor.team, actor.deaths, actor.hits, actor.life))
        if actor==boss_actor then
            if ctx.boss_died then ctx.boss_died(actor) end
        elseif actor.team=='enemy' and ctx.on_enemy_death then
            local x,y=actor.death_x,actor.death_y
            if not x and actor.unit:is_exist() then x,y=position(actor) end
            if x then ctx.on_enemy_death(actor,x,y) end
        elseif actor.team=='hero' and ctx.on_hero_death then
            ctx.on_hero_death(actor)
        end
    end
    local function register(unit, team, id, hp, kind, player)
        local actor = {unit=unit, team=team, id=id, round=ctx.round(), kind=kind, player=player,
            locked=false, hits=0, deaths=0, life=1, issued_melee=0, applied_melee=0, issued_ranged=0, extra_hits={}}
        actors[id] = actor
        -- All encounter XP comes from collected shards. The native enemy template
        -- otherwise also awards personal XP and the hero gains hidden HP per level.
        if ctx.expedition and team~='hero' then unit:set_reward_exp(0) end
        unit:set_attr('最大生命', hp)
        unit:set_attr('生命恢复', 0)
        unit:set_attr('百分比生命恢复', 0)
        unit:set_hp(hp)
        actor.listener = unit:event('单位-死亡', function(_,data)
            -- Lethal scripted damage reports the actual HP change before publishing the death.
            if not actor.applying then
                if actor.team=='enemy' and data and data.source_unit then
                    for _,h in ipairs(heroes) do
                        if h.unit==data.source_unit then actor.last_source=h.id; break end
                    end
                end
                died(actor)
            end
        end)
        actions.register(actor)
        return actor
    end
    local function on_revive(actor)
        if not registered(actor) or not actor.death_recorded then return end
        if actor.departed or (ctx.round_ended and ctx.round_ended()) then
            actor.unit:stop()
            for _,flag in ipairs({'无法控制','禁止移动','无法被选中','隐藏'}) do actor.unit:add_state(flag) end
            ctx.record('HERO_REVIVE_IGNORED',('player=%d life=%d reason=%s')
                :format(actor.id,actor.life,actor.departed and 'left' or 'round_ended'))
            return
        end
        actor.locked, actor.death_recorded, actor.ghost = false, false, false
        actor.last_key, actor.last_kind, actor.last_source = nil, nil, nil
        actor.life=actor.life+1
        actions.revive(actor)
        if ctx.on_hero_revive then ctx.on_hero_revive(actor) end
        ctx.record('HERO_REVIVED', ('player=%d life=%d departed=%d'):format(actor.id,actor.life,actor.departed and 1 or 0))
    end
    function api.revive(actor, point)
        if not registered(actor) or actor.team ~= 'hero' or not actor.death_recorded
            or actor.departed or not actor.player:is_alive() or not actor.unit:is_exist()
            or (ctx.round_ended and ctx.round_ended()) then return false end
        actor.unit:reborn(point)
        if not actor.unit:is_alive() then return false end
        -- Complete within this battle tick even if the native event is dispatched later.
        on_revive(actor)
        return api.alive(actor)
    end
    function api.register_hero(slot)
        assert(math.type(slot.id)=='integer' and slot.id>=1 and slot.id<=4 and not actors[slot.id], 'invalid or occupied hero seat')
        local actor = register(slot.unit, 'hero', slot.id, 100, 'CH_001', slot.player)
        actor.build, actor.cast_credit, actor.area_credit = Build.new(nil,ctx.expanded_spells), 0, {}
        actor.departed = absent_roles[slot.id] or false
        actor.revive_listener = slot.unit:event('单位-复活',function() on_revive(actor) end)
        heroes[#heroes+1] = actor
        table.sort(heroes,function(a,b) return a.id<b.id end)
        return actor
    end
    function api.register_enemy(unit, kind, hp)
        local actor = register(unit, 'enemy', next_enemy, hp or 30, kind or 'EN_001')
        next_enemy = next_enemy + 1
        guests[#guests+1] = actor
        return actor
    end
    function api.register_boss(unit,hp)
        assert(not boss_actor,'boss already registered')
        boss_actor=api.register_enemy(unit,'BS_001',hp)
        boss_actor.is_boss=true
        return boss_actor
    end
    function api.register_objective(unit, kind, hp)
        local actor=register(unit,'objective',next_enemy,hp,kind)
        next_enemy=next_enemy+1
        objectives[#objectives+1]=actor
        return actor
    end
    function api.hero(id)
        local actor = actors[id]
        return actor and actor.team == 'hero' and actor or nil
    end
    function api.spell_stats(actor,spell)
        if not registered(actor) or actor.team~='hero' then return nil end
        return Build.stats(actor.build,spell)
    end
    function api.element_snapshot(source,stats)
        local elements={table.unpack(stats.elements or {})}
        local p=source.unit:get_point()
        local facing=p:get_point_offset_vector(source.unit:get_facing(),100)
        return {spell=stats.spell_id,spell_level=stats.spell_level,source_id=source.id,
            instance=('r%d.p%d.%s'):format(source.round,source.id,stats.spell_id),
            elements=elements,element1=elements[1],element2=elements[2],recipe=stats.reaction,reaction=stats.reaction,
            facing_dx=facing:get_x()-p:get_x(),facing_dy=facing:get_y()-p:get_y()}
    end
    function api.preview_upgrade(actor,option)
        if not registered(actor) or actor.team~='hero' then return nil end
        return Build.preview(actor.build,option)
    end
    function api.apply_upgrade(actor,option)
        if not registered(actor) or actor.team~='hero' or actor.departed or not actor.player:is_alive() then return false end
        return Build.apply(actor.build,option)
    end
    function api.set_ghost(actor, value)
        if not registered(actor) or actor.team~='hero' or type(value)~='boolean' then return false end
        if not value and actor.ghost_unit then return false end
        actor.ghost=value
        if value then cancel_bursts(actor,'source_dead') end
        ctx.record('HERO_GHOST',('player=%d active=%d'):format(actor.id,value and 1 or 0))
        return true
    end
    function api.leave_seat(id, reason)
        if not id or id<1 or id>4 then return false end
        if reason=='native_leave' or reason=='native_disconnect' then absent_roles[id]=true end
        local actor=api.hero(id)
        if not actor or actor.departed then return false end
        actor.departed=true
        cancel_bursts(actor,'left')
        if actor.unit:is_exist() and actor.unit:is_alive() then actor.unit:stop() end
        ctx.record('HERO_LEFT',('player=%d reason=%s'):format(id,reason or 'left'))
        if ctx.on_hero_left then ctx.on_hero_left(actor.id) end
        return true
    end
    function api.has_left(id) return absent_roles[id]==true end
    y3.game:event('玩家-离开游戏',function(_,data) api.leave_seat(data.player:get_id(),'native_leave') end)
    y3.game:event('玩家-掉线',function(_,data) api.leave_seat(data.player:get_id(),'native_disconnect') end)
    local function live_list(list)
        local live = {}
        for _, actor in ipairs(list) do
            if api.alive(actor) then live[#live+1] = actor end
        end
        return live
    end
    function api.heroes()
        local available={}
        for _,actor in ipairs(heroes) do
            if api.targetable(actor) then available[#available+1]=actor end
        end
        return available
    end
    function api.enemies() return live_list(guests) end
    function api.spell_targets()
        local result={}
        for _,group in ipairs({heroes,guests,objectives}) do
            for _,actor in ipairs(group) do
                if api.targetable(actor) then result[#result+1]=actor end
            end
        end
        table.sort(result,function(a,b) return a.id<b.id end)
        return result
    end
    function api.nearest(from, candidates, range, best)
        if not api.alive(from) then return nil end
        local x, y = position(from)
        local distance2 = (range or math.huge)^2
        if best then
            local bx,by=position(best)
            distance2=(bx-x)^2+(by-y)^2
        end
        for _, candidate in ipairs(candidates) do
            if api.targetable(candidate) and candidate.team ~= from.team then
                local tx, ty = position(candidate)
                local d2 = (tx-x)^2 + (ty-y)^2
                if d2 < distance2 or (d2 == distance2 and (not best or candidate.id < best.id)) then
                    best, distance2 = candidate, d2
                end
            end
        end
        return best
    end
    local function melee_blocked(x, y, tx, ty)
        local dx, dy = tx-x, ty-y
        local length2 = dx*dx + dy*dy
        for _, rock in ipairs(ctx.layout.obstacles) do
            local f = length2 == 0 and 0 or math.max(0, math.min(1, ((rock.x-x)*dx+(rock.y-y)*dy)/length2))
            if (rock.x-x-f*dx)^2 + (rock.y-y-f*dy)^2 <= rock.radius^2 then return true end
        end
        return false
    end
    local function apply(key, kind, source, target, amount, radius, shot, status)
        local function reject(reason)
            ctx.record('HIT_REJECTED', ('key=%s kind=%s source=%d target=%d reason=%s'):format(
                tostring(key), tostring(kind), source and source.id or 0, target and target.id or 0, reason))
            return false, reason
        end
        if type(key) ~= 'string' or key == '' or not key:match('^[%w_.:-]+$') then return reject('invalid_key') end
        local ranged = kind=='ranged' and source and ranged_tickets[key]==source
        if source and source==boss_actor and kind=='ranged' and
            (finished or paused or not ranged or not api.alive(source)) then return reject('closed_boss_projectile') end
        if not registered(target) or (not ranged and not status and not registered(source)) then return reject('stale_actor') end
        if kind=='status' or key:match('^r%d+%.e%d+%.p%d+$') then
            if not status or kind~='status' or finished or paused or source.team~='hero' or target.team~='enemy'
                or status.round~=ctx.round() or not api.elements.authorizes(status,target,amount,key) then return reject('closed_status') end
            if status.last_applied_key==key then return reject('duplicate') end
        end
        -- Projectiles own their one-shot receipt. Finalized cast IDs cannot be reopened via resolve().
        local spell_round, spell_no = key:match('^r(%d+)%.s(%d+)$')
        local melee_round, melee_owner, melee_no = key:match('^r(%d+)%.m(%d+)%.(%d+)$')
        local enemy = source.team == 'enemy' and source or target
        if spell_round then
            if tonumber(spell_round) ~= ctx.round() then return reject('stale_round') end
            if not shot then return reject(tonumber(spell_no) <= next_cast and 'duplicate' or 'unknown_cast') end
            if shot.resolved or shot.key ~= key then return reject('duplicate') end
        elseif melee_round then
            if tonumber(melee_round) ~= ctx.round() or tonumber(melee_owner) ~= source.id then return reject('stale_actor') end
            melee_no = tonumber(melee_no)
            if kind ~= 'melee' or melee_no > source.issued_melee then return reject('unknown_attack') end
            if melee_no <= source.applied_melee then return reject('duplicate') end
        elseif key:match('^r%d+%.a%d+%.p%d+%.t%d+$') then
            if not shot or not shot.area or shot.key~=key then return reject('closed_area') end
        elseif kind=='ranged' or key:match('^r%d+%.v%d+%.%d+$') then
            if not ranged then return reject('closed_projectile') end
        elseif not status and enemy.extra_hits[key] then return reject('duplicate') end
        if not api.alive(target) then return reject('target_dead') end
        if kind ~= 'melee' and kind ~= 'spell' and kind ~= 'ranged' and kind~='status' then return reject('invalid_kind') end
        local friendly = kind == 'spell' and shot and shot.hit_actor == target and source ~= target
            and source.team == 'hero' and target.team == 'hero'
        local objective = target.team=='objective' and kind=='spell' and shot and shot.hit_actor==target
        if (kind == 'melee' or kind=='ranged') and (source.team ~= 'enemy' or target.team ~= 'hero')
            or kind == 'spell' and (source.team ~= 'hero' or target.team ~= 'enemy' and not objective and not friendly) then
            return reject('faction')
        end
        if target.unit:has_state('无敌') then return reject('invulnerable') end
        if not shot and not ranged and not status and not api.alive(source) then return reject('source_dead') end
        if type(amount) ~= 'number' or amount ~= amount or amount <= 0 or amount == math.huge then return reject('invalid_damage') end
        local tx, ty = position(target)
        if kind == 'melee' then
            if type(radius) ~= 'number' or radius <= 0 or radius ~= radius or radius == math.huge then return reject('invalid_range') end
            local x, y = position(source)
            if (tx-x)^2+(ty-y)^2 > radius^2 then return reject('range') end
            if melee_blocked(x,y,tx,ty) then return reject('blocked') end
        end
        if status then status.last_applied_key=key
        elseif shot then shot.resolved = true
        elseif ranged then ranged_tickets[key] = nil
        elseif melee_no then source.applied_melee = melee_no
        else enemy.extra_hits[key] = true end
        target.hits = target.hits + 1
        local before = target.unit:get_hp()
        local damage = friendly and amount*SPELL.friendly_percent/100 or amount
        local after = math.max(0, before-damage)
        local cast = shot and shot.id or 0
        local source_moving = api.alive(source) and source.unit:is_moving()
        local contact = ('key=%s kind=%s source=%d target=%d cast=%d'):format(key, kind, source.id, target.id, cast)
        if shot then
            contact = contact .. (' aim=%d relation=%s spell=%s'):format(shot.aim,shot.relation,shot.spell)
        elseif status then
            contact=contact..(' spell=%s instance=%s status=%d pulse=%d'):format(status.spell,status.instance,status.id,status.pulse)
        end
        ctx.record('HIT_RESOLVED', ('%s x=%.2f y=%.2f moving=%d target_moving=%d source_alive=%d'):format(
            contact, tx, ty, source_moving and 1 or 0, target.unit:is_moving() and 1 or 0, api.alive(source) and 1 or 0))
        -- Y3 can round a small positive remainder to zero inside set_hp and
        -- dispatch death immediately. Both native writes belong to this hit.
        target.applying = true
        if after == 0 then
            target.locked = true
            target.unit:kill_by((not ctx.enemy_lifetimes or registered(source)) and source.unit:is_exist() and source.unit or nil)
        else
            target.unit:set_hp(after)
        end
        local exists = target.unit:is_exist()
        local actual = exists and target.unit:get_hp() or 0
        target.applying = false
        local lethal = not exists or actual<=0 or not target.unit:is_alive()
        target.locked = lethal
        if lethal then
            target.last_key, target.last_source, target.last_kind = key, source.id, kind
            if target.team=='enemy' then target.death_x,target.death_y=tx,ty end
        end
        ctx.record('DAMAGE_APPLIED', ('%s before=%.2f after=%.2f actual=%.2f amount=%.2f hits=%d')
            :format(contact, before, after, actual, before-actual, target.hits))
        if ctx.feedback and kind~='status' and actual<before then
            ctx.feedback.cue('hit',ctx.point(tx,ty),source.id,key)
            if target.team=='hero' then
                y3.player.with_local(function(viewer)
                    if viewer:get_id()==target.id then ctx.feedback.cue('hurt',nil,target.id,key) end
                end)
            end
        end
        if lethal then
            died(target)
        else
            if target==boss_actor and ctx.boss_hp_changed then ctx.boss_hp_changed(target,actual,key) end
            if shot and shot.snapshot and shot.snapshot.element1 and target.team=='enemy' then
                local dx,dy=shot.dx,shot.dy
                if dx==0 and dy==0 then dx,dy=shot.snapshot.facing_dx,shot.snapshot.facing_dy end
                api.elements.direct(source,target,shot.snapshot,amount,dx,dy,key)
            end
        end
        if friendly then
            local loss = before-actual
            ctx.record('FRIENDLY_FIRE', ('%s base=%.3f ratio=%.2f amount=%.3f procs=0')
                :format(contact,amount,SPELL.friendly_percent/100,loss))
            show_friendly_hit(source,target,loss)
            if ctx.on_friendly_fire then ctx.on_friendly_fire(source,target,loss,shot) end
        end
        return true, 'applied'
    end
    function api.resolve(key, kind, source, target, amount, radius)
        return apply(key, kind, source, target, amount, radius)
    end
    function api.status_hit(status,target,amount,key)
        if type(status)~='table' or not status.source then return false,'closed_status' end
        return apply(key,'status',status.source,target,amount,nil,nil,status)
    end
    function api.area_hit(zone,pulse,target,damage)
        if finished or paused or not zone or zone.ended or zone.round~=ctx.round() or not registered(zone.source)
            or zone.source.team~='hero' or zone.source.departed or not zone.source.player:is_alive()
            or zone.source==target or not api.targetable(target) or math.type(pulse)~='integer'
            or pulse<1 or zone.pulse~=pulse or damage~=zone.damage or type(damage)~='number' or damage<=0
            or (zone.spell~='SP_007' and zone.spell~='SP_013') then return false,'ineligible' end
        local active=false
        for _,live in ipairs(api.area.instances()) do if live==zone then active=true;break end end
        if not active then return false,'closed_area' end
        local x,y=position(target)
        if (x-zone.x)^2+(y-zone.y)^2>zone.radius^2 then return false,'range' end
        zone.hit_pulses=zone.hit_pulses or {}
        if (zone.hit_pulses[target.id] or 0)>=pulse then return false,'duplicate' end
        zone.hit_pulses[target.id]=pulse
        local key=('r%d.a%d.p%d.t%d'):format(zone.round,zone.id,pulse,target.id)
        local relation=target.team=='hero' and 'ally' or target.team
        local contact={key=key,id=zone.id,aim=target.id,spell=zone.spell,area=true,hit_actor=target,relation=relation,
            source=zone.source,target=target,can_proc=false,snapshot=zone.snapshot,dx=x-zone.x,dy=y-zone.y}
        return apply(key,'spell',zone.source,target,damage,nil,contact)
    end
    function api.open_ranged(source,key)
        if not api.alive(source) or type(key)~='string' or
            (source~=boss_actor and source.kind~='EN_005') or source==boss_actor and (paused or finished) then return false end
        local round,id,seq=key:match('^r(%d+)%.v(%d+)%.(%d+)$')
        seq=tonumber(seq)
        if tonumber(round)~=ctx.round() or tonumber(id)~=source.id or not seq or seq<=source.issued_ranged then return false end
        source.issued_ranged=seq
        ranged_tickets[key]=source
        return true
    end
    function api.close_ranged(source,key)
        if ranged_tickets[key]~=source or not source then return false end
        ranged_tickets[key]=nil
        return true
    end
    function api.ranged(source,target,amount,key)
        return apply(key,'ranged',source,target,amount)
    end
    function api.melee(source, target, amount, radius, key)
        if not key then
            if not registered(source) then return false, 'stale_actor' end
            source.issued_melee = source.issued_melee + 1
            key = ('r%d.m%d.%d'):format(ctx.round(), source.id, source.issued_melee)
        end
        local ok, reason = apply(key, 'melee', source, target, amount, radius)
        return ok, reason, key
    end
    local function orb_targets(x,y,range,hunt,exclude)
        local options={}
        for _,group in ipairs({guests,objectives}) do
            for _,a in ipairs(group) do
                if a~=exclude and api.targetable(a) then
                    local tx,ty=position(a)
                    local d2=(tx-x)^2+(ty-y)^2
                    if d2<=range^2 then options[#options+1]={actor=a,d2=d2,hp=a.unit:get_hp()} end
                end
            end
        end
        table.sort(options,function(a,b)
            if hunt then
                if a.hp~=b.hp then return a.hp>b.hp end
            elseif a.d2~=b.d2 then return a.d2<b.d2 end
            return a.actor.id<b.actor.id
        end)
        return options
    end
    local function launch(shot,tx,ty)
        local stats=shot.stats
        next_cast = next_cast + 1
        shot.id,shot.round=next_cast,ctx.round()
        shot.spell,shot.key=shot.spell or 'SP_003',('r%d.s%d'):format(shot.round,next_cast)
        shot.burst=shot.burst or next_cast
        shot.fx=ctx.element_projectile_type and ctx.element_projectile_type(shot.snapshot,ctx.fx) or ctx.fx
        shot.expires=ctx.tick()+(shot.lifetime or SPELL.lifetime)
        -- Logical expiry and release own this effect, even across a 20-second selection pause.
        local socket=shot.generation==0 and not shot.direction and actions.socket(shot.source) or nil
        shot.effect = y3.particle.create {type=shot.fx, target=socket and shot.source.unit or ctx.point(shot.x,shot.y),
            socket=socket,detach=socket~=nil,height=78,scale=shot.scale,time=-1,immediate=true}
        shot.release_socket=socket
        if ctx.feedback and shot.effect then ctx.feedback.projectile(shot.effect,shot.source.id,shot.generation) end
        if shot.generation==0 and (not shot.direction or shot.direction==1) then
            actions.hero_cast(shot.source,shot.spell,shot.key,shot.fx)
            if ctx.feedback then ctx.feedback.cue('orb_cast',shot.source.unit:get_point(),shot.source.id,shot.key) end
        end
        pending[#pending+1] = shot
        ctx.record('CAST_COMMITTED', ('key=%s kind=spell source=%d target=%d cast=%d x=%.2f y=%.2f tx=%.2f ty=%.2f moving=%d expires=%d damage=%.3f radius=%.3f frequency=%.4f scale=%.5f burst=%d shot=%d shots=%d fx=%s spell=%s generation=%d parent=%d instance=%s element1=%s element2=%s recipe=%s level=%d')
            :format(shot.key,shot.source.id,shot.aim,shot.id,shot.x,shot.y,tx,ty,
                api.alive(shot.source) and shot.source.unit:is_moving() and 1 or 0,shot.expires,
                shot.damage,shot.radius,stats.frequency,shot.scale,shot.burst,shot.ordinal,stats.burst_count,tostring(shot.fx),shot.spell,shot.generation,shot.parent or 0,
                shot.snapshot.instance,shot.snapshot.element1 or 'none',shot.snapshot.element2 or 'none',shot.snapshot.recipe or 'none',shot.snapshot.spell_level))
        return shot
    end
    local function emit(source,target,ticket)
        if finished or paused or (ctx.round_ended and ctx.round_ended())
            or not api.alive(source) or source.team ~= 'hero' then return nil end
        local x,y=position(source)
        local stats=ticket and ticket.stats or Build.stats(source.build)
        if stats.spell_level<1 then return nil end
        if not target then
            local hunt=(stats.ranks.AU_009 or 0)>0
            if hunt then
                local ranked=orb_targets(x,y,stats.cast_range,true)
                target=ranked[1] and ranked[1].actor
            else
                target=api.nearest(source,guests,stats.cast_range)
                if #objectives>0 then target=api.nearest(source,objectives,stats.cast_range,target) end
            end
        end
        if not api.targetable(target) or (target.team ~= 'enemy' and target.team ~= 'objective') then return nil end
        local tx,ty=position(target)
        if (tx-x)^2+(ty-y)^2 > stats.cast_range^2 then return nil end
        return launch({source=source,target=target,aim=target.id,x=x,y=y,stats=stats,snapshot=api.element_snapshot(source,stats),damage=stats.damage,radius=stats.radius,
            scale=stats.projectile_scale,impact_scale=stats.impact_scale,generation=0,ordinal=ticket and 2 or 1,
            burst=ticket and ticket.first},tx,ty)
    end
    function api.cast(source,target)
        local shot=emit(source,target)
        if shot and shot.stats.burst_count==2 then
            local due=ctx.tick()+shot.stats.burst_gap_ticks
            bursts[#bursts+1]={source=source,life=source.life,round=shot.round,first=shot.id,due=due,stats=shot.stats}
            ctx.record('BURST_QUEUED',('source=%d burst=%d shot=2 due=%d life=%d')
                :format(source.id,shot.id,due,source.life))
        end
        return shot
    end
    function api.cast_spell(source,spell,target)
        if spell=='SP_003' then return api.cast(source,target) end
        if spell=='SP_006' then return api.cardinal and api.cardinal.cast(source) end
        if (spell~='SP_007' and spell~='SP_013') or finished or paused or not api.alive(source) or source.team~='hero'
            or (ctx.round_ended and ctx.round_ended()) or Build.spell_level(source.build,spell)==0 then return nil end
        local zone=api.area.cast(source,spell,target)
        if zone then actions.hero_cast(source,spell,('r%d.a%d'):format(zone.round,zone.id),ctx.fx) end
        return zone
    end
    local function fire_due_bursts()
        -- Casts are appended in battle order. A delayed shot cannot enqueue another.
        while bursts[1] and bursts[1].due<=ctx.tick() do
            local ticket=table.remove(bursts,1)
            local source=ticket.source
            if finished or ticket.round~=ctx.round() or (ctx.round_ended and ctx.round_ended()) then
                report_cancel(ticket,'round_ended')
            elseif source.departed or not source.player:is_alive() then
                report_cancel(ticket,'left')
            elseif source.life~=ticket.life or not api.alive(source) then
                report_cancel(ticket,'source_dead')
            elseif not emit(source,nil,ticket) then
                report_cancel(ticket,'no_target')
            end
        end
    end
    local function release(shot, reason)
        if shot.effect then shot.effect:remove(); shot.effect=nil end
        if reason then
            shot.cancel_reason=reason
            ctx.record('SHOT_CANCEL', ('key=%s kind=spell source=%d target=%d cast=%d reason=%s')
                :format(shot.key,shot.source.id,shot.aim,shot.id,reason))
        end
    end
    local function split(shot,reason)
        if shot.spell~='SP_003' then return end
        local rank=shot.stats.ranks.AU_008 or 0
        if rank==0 or shot.generation>=Build.split.max_generation then return end
        local cfg=Build.split
        local count=cfg.count+rank-1
        local options=orb_targets(shot.x,shot.y,cfg.range,(shot.stats.ranks.AU_009 or 0)>0,shot.hit_actor)
        local heading=math.atan(shot.dy or 0,shot.dx or 1)
        ctx.record('ORB_SPLIT',('parent=%d source=%d generation=%d count=%d reason=%s x=%.2f y=%.2f')
            :format(shot.id,shot.source.id,shot.generation,count,reason,shot.x,shot.y))
        for i=1,count do
            local target=options[i] and options[i].actor
            local angle=heading+math.rad(cfg.fan_degrees)*((i-1)/(count-1)-.5)
            local tx,ty=shot.x+cfg.range*math.cos(angle),shot.y+cfg.range*math.sin(angle)
            if target then
                tx,ty=position(target)
                if tx~=shot.x or ty~=shot.y then angle=math.atan(ty-shot.y,tx-shot.x) end
            end
            launch({source=shot.source,target=target,aim=target and target.id or 0,
                x=shot.x,y=shot.y,dx=math.cos(angle),dy=math.sin(angle),exclude=shot.hit_actor,
                generation=shot.generation+1,parent=shot.id,burst=shot.burst,ordinal=0,stats=shot.stats,snapshot=shot.snapshot,
                damage=shot.damage*cfg.damage_ratio,radius=shot.radius*cfg.size_ratio,
                scale=shot.scale*cfg.size_ratio,impact_scale=shot.impact_scale*cfg.size_ratio},tx,ty)
        end
    end
    local function first_contact(shot, ux, uy, length)
        local first, travel, hit_x, hit_y
        local function consider(actor)
            if actor == shot.source or actor==shot.exclude or not api.targetable(actor) then return end
            local x, y = position(actor)
            local entry = entry_distance(x-shot.x,y-shot.y,ux,uy,length,shot.radius)
            if entry and (not first or entry < travel or entry == travel and actor.id < first.id) then
                first, travel, hit_x, hit_y = actor, entry, x, y
            end
        end
        for _, hero in ipairs(heroes) do consider(hero) end
        for _, enemy in ipairs(guests) do consider(enemy) end
        for _, objective in ipairs(objectives) do consider(objective) end
        return first, travel, hit_x, hit_y
    end
    local function advance(shot)
        local homing=shot.generation==0 and not shot.direction
        if homing and not api.alive(shot.target) then release(shot,'target_dead'); return end
        if ctx.tick()>=shot.expires then
            release(shot,'expired')
            split(shot,'expired')
            return
        end
        local ux,uy,length,distance=shot.dx,shot.dy,shot.speed_per_tick or SPELL.speed_per_tick,math.huge
        if shot.remaining then length=math.min(length,shot.remaining) end
        if homing then
            local tx,ty=position(shot.target)
            local dx,dy=tx-shot.x,ty-shot.y
            distance=math.sqrt(dx*dx+dy*dy)
            ux,uy=0,0
            if distance>0 then ux,uy=dx/distance,dy/distance end
            shot.dx,shot.dy=ux,uy
            length=math.min(distance,SPELL.speed_per_tick)
        end
        local hit, travel, hit_x, hit_y = first_contact(shot,ux,uy,length)
        if hit then
            shot.x, shot.y = shot.x+ux*travel, shot.y+uy*travel
            shot.hit_actor = hit
            shot.relation = hit.team == 'hero' and 'ally' or hit.team
            shot.can_proc = shot.relation == 'enemy'
            ctx.record('SPELL_CONTACT',('cast=%d source=%d target=%d aim=%d relation=%s radius=%.3f travel=%.3f x=%.3f y=%.3f tx=%.3f ty=%.3f')
                :format(shot.id,shot.source.id,hit.id,shot.aim,shot.relation,shot.radius,travel,shot.x,shot.y,hit_x,hit_y))
            release(shot)
            if apply(shot.key,'spell',shot.source,hit,shot.damage,nil,shot) then
                local impact_type=ctx.element_impact_type and ctx.element_impact_type(shot.snapshot,ctx.fx) or ctx.fx
                local fx=y3.particle.create {type=impact_type,target=ctx.point(shot.x,shot.y),scale=shot.impact_scale,height=80,time=-1,immediate=true}
                impacts[#impacts+1]={fx=fx,expires=ctx.tick()+24}
                if shot.relation~='ally' then split(shot,'hit') end
            end
            return
        end
        if length == distance then release(shot,'target_invulnerable'); return end
        shot.x, shot.y = shot.x+ux*length, shot.y+uy*length
        if shot.remaining then
            shot.remaining=shot.remaining-length
            if shot.remaining<=0 then release(shot,'range'); return end
        end
        if shot.effect then
            shot.effect:set_point(ctx.point(shot.x,shot.y))
            if shot.release_socket and not shot.in_flight then shot.effect:set_height(78);shot.in_flight=true end
        end
        return true
    end
    function api.projectiles() return pending end
    local function clear_impacts(all)
        for i=#impacts,1,-1 do
            if all or ctx.tick()>=impacts[i].expires then
                impacts[i].fx:remove()
                table.remove(impacts,i)
            end
        end
    end
    local function clear_encounter(reason)
        actions.clear_flashes()
        api.elements.clear(reason)
        api.area.clear(reason)
        clear_impacts(true)
        cancel_bursts(nil,reason)
        for _,shot in ipairs(pending) do release(shot,reason) end
        pending,ranged_tickets={},{}
        for i=#guests,1,-1 do api.remove(guests[i],reason) end
        for i=#objectives,1,-1 do api.remove(objectives[i],reason) end
        if ctx.enemy_lifetimes then ctx.enemy_lifetimes.clear(reason) end
    end
    function api.begin_boss()
        local ranged=0
        for _ in pairs(ranged_tickets) do ranged=ranged+1 end
        local previous={enemies=#guests,objectives=#objectives,projectiles=#pending,areas=#api.area.instances(),
            bursts=#bursts,impacts=#impacts,ranged=ranged}
        clear_encounter('boss_entry')
        return previous
    end
    function api.finish_round()
        auto,finished=false,true
        clear_encounter('round_ended')
    end
    function api.set_autocast(on) auto = on == true end
    function api.step()
        if finished or paused then return end
        actions.step()
        if api.cardinal then api.cardinal.step() end
        clear_impacts(false)
        fire_due_bursts()
        for _,hero in ipairs(heroes) do
            local credit=hero.cast_credit+Build.rate_units(hero.build)
            local due=credit//(Build.hz*100)
            hero.cast_credit=credit%(Build.hz*100)
            if auto then for i=1,due do api.cast(hero) end end
            if auto and api.alive(hero) then
                for _,spell in ipairs(auto_spells) do
                    if Build.spell_level(hero.build,spell)>0 then
                        local rate=spell=='SP_006' and Build.cardinal.frequency*(Build.rate_units(hero.build)/100)
                            or Build.stats(hero.build,spell).frequency
                        local balance=(hero.area_credit[spell] or 0)+math.floor(rate*CREDIT_SCALE+.5)
                        local period=Build.hz*CREDIT_SCALE
                        hero.area_credit[spell]=balance%period
                        for _=1,balance//period do api.cast_spell(hero,spell) end
                    end
                end
            end
        end
        -- Children start moving on the next battle tick. Existing projectiles
        -- resolve first in their original cast order even when a hit splits.
        local current=pending
        pending={}
        local active = {}
        for _, shot in ipairs(current) do
            if advance(shot) then active[#active+1] = shot end
        end
        for _,child in ipairs(pending) do active[#active+1]=child end
        pending = active
        api.area.step()
        api.elements.step()
        -- Keep one second of death animation, then release the unit, event and targeting entry.
        for i=#guests,1,-1 do
            local actor = guests[i]
            if not actor.unit:is_exist() or (actor.retire_at and ctx.tick() >= actor.retire_at) then
                api.remove(actor, 'retired')
            elseif not actor.locked and not actor.unit:is_alive() then
                died(actor)
            end
        end
    end
    function api.remove(actor, reason)
        if not registered(actor) then return end
        actions.remove(actor)
        if actor==boss_actor then boss_actor=nil end
        if actor.team=='enemy' then api.elements.remove_target(actor,reason or 'removed') end
        if actor.team=='hero' then cancel_bursts(actor,reason or 'removed') end
        if actor.listener then actor.listener:remove(); actor.listener=nil end
        if actor.revive_listener then actor.revive_listener:remove(); actor.revive_listener=nil end
        actors[actor.id] = nil
        actor.locked = true
        actor.extra_hits = nil
        local kept=false
        if ctx.enemy_lifetimes and actor.team=='enemy' then
            local pending_shot=false
            if actor.kind=='EN_005' then
                for _,owner in pairs(ranged_tickets) do if owner==actor then pending_shot=true;break end end
            end
            kept=ctx.enemy_lifetimes.retire(actor,reason,pending_shot)
        end
        if not kept and actor.unit:is_exist() then actor.unit:remove() end
        if actor.team == 'enemy' or actor.team=='objective' then
            local list=actor.team=='enemy' and guests or objectives
            for i, guest in ipairs(list) do
                if guest == actor then table.remove(list,i); break end
            end
        end
        local detail=('target=%d team=%s reason=%s'):format(actor.id,actor.team,reason or 'removed')
        if ctx.enemy_lifetimes and actor.team=='enemy' then detail=detail..(' unit=%d retained=%d'):format(actor.unit:get_id(),kept and 1 or 0) end
        ctx.record(actor.team=='objective' and 'SEAL_REMOVED' or 'ACTOR_REMOVED',detail)
    end
    function api.clear(reason)
        reason=reason or 'reset'
        if api.cardinal then api.cardinal.reset() end
        api.elements.clear(reason)
        api.area.clear(reason)
        clear_impacts(true)
        cancel_bursts(nil,reason)
        for _, shot in ipairs(pending) do release(shot, reason) end
        -- Unsubscribe every actor before removing units. Only scripted damage publishes rewards/deaths.
        for _, hero in ipairs(heroes) do api.remove(hero,reason) end
        for i=#guests,1,-1 do api.remove(guests[i],reason) end
        for i=#objectives,1,-1 do api.remove(objectives[i],reason) end
        if ctx.enemy_lifetimes then ctx.enemy_lifetimes.clear(reason) end
        actors, guests, heroes, pending = {}, {}, {}, {}
        ranged_tickets = {}
        next_enemy, next_cast, auto, finished, paused = 10, 0, true, false, false
    end
    if ctx.expanded_spells then
        api.cardinal=require('mifa_cardinal').new(ctx,api,launch,function(source)
            return not paused and not finished and not (ctx.round_ended and ctx.round_ended())
                and api.alive(source) and source.team=='hero'
        end)
    end
    api.area=Area.new(ctx,api)
    api.elements=Elements.new(ctx,api)
    api.area_instances=api.area.instances
    api.area_fx_count=api.area.fx_count
    function api.set_paused(value)
        if paused==value then return end
        paused=value
        actions.pause(value)
        api.area.set_paused(value)
        api.elements.set_paused(value)
        for _,impact in ipairs(impacts) do impact.fx:set_animation_speed(value and 0 or 1) end
    end
    return api
end
return Combat
