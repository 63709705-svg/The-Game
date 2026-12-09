-- Shared run XP. All pickup decisions run on the synchronized simulation clock.
local Progression = {}
-- D prototype values. The source catalog confirms shared XP but leaves distances,
-- enemy payouts, the XP curve and player-count scaling unspecified.
local D = {
    drop_radius=96, pickup_radius=240, scan_ticks=2, flight_ticks=6, ground_clearance=12,
    enemy_xp={EN_001=4,EN_005=6}, first_threshold=10, threshold_step=5,
}
local Build = require 'mifa_spell_build'
local window_input = arg.lua_mifa_input_pair == 'yes'
local CHOICE_TICKS = (window_input and 240 or 20)*Build.hz
local ATTUNE_NODES={7,14}
local expanded_offers={'SP_006','SP_007','SP_013','SP_003','SP_011','SP_018'}
local late_offers={table.unpack(expanded_offers)}
table.insert(late_offers,3,'SP_005')
local beam_offers={table.unpack(late_offers)}
table.insert(beam_offers,5,'SP_001')
local orbit_offers={table.unpack(beam_offers)}
orbit_offers[#orbit_offers+1]='SP_002'
local wings_offers={'SP_004',table.unpack(orbit_offers)}
local field_offers={'SP_008','SP_012','SP_010',table.unpack(wings_offers)}
local trail_offers={'SP_009','SP_014','SP_015',table.unpack(field_offers)}
local full_offers={table.unpack(trail_offers)}
local function add_late_trio(first,second,third)
    local choices={first,second,third,'SP_003'}
    for _,spell in ipairs(full_offers) do
        if spell~='SP_003' then choices[#choices+1]=spell end
    end
    for _,spell in ipairs({first,second,third}) do full_offers[#full_offers+1]=spell end
    return choices
end
local mesh_offers=add_late_trio('SP_016','SP_017','SP_019')
local guard_offers=add_late_trio('SP_020','SP_021','SP_022')
local final_offers=add_late_trio('SP_023','SP_024','SP_025')
local late_trios={SP_006=field_offers,SP_007=trail_offers,SP_013=mesh_offers}
local seal_imprints_by_spell={SP_005={'AU_072'},SP_006={'AU_014'},SP_009={'AU_077','AU_076'},SP_014={'AU_067'}}
local beam_seal_pairs={{'AU_003','AU_002'},{'AU_062','AU_003'},{'AU_002','AU_062'}}
local spells_for_attunement={}
for _,spell in ipairs(Build.spells) do spells_for_attunement[spell]=true end
-- Y3 exposes fixed world positions in centimetres as doubles (e.g. 160.000000009313).
-- Index, arbitrate and test the closed disc on the same 0.001 cm integer grid.
local UNITS_PER_CM=1000
local PICKUP_UNITS=D.pickup_radius*UNITS_PER_CM
local function grid_units(cm)
    return math.floor(cm*UNITS_PER_CM+0.5)
end

-- Long-map D curves. The two-minute training fixtures keep the original progression.
local PACE_FIRST={baseline=10,tuned=22}
local PACE_STEP,PACE_RAMP_LEVELS=2,8
local LATE_LEVEL,LATE_STEP=14,8

local function cell_key(x,y)
    return x..':'..y
end

local function copy_orb(o)
    return {id=o.id,round=o.round,source=o.source,kind=o.kind,x=o.x,y=o.y,amount=o.amount,value=o.amount,
        collector=o.flight and o.flight.winner,flight_remaining=o.flight and o.flight.remaining}
end

local function copy_reward(q)
    return {id=q.id,batch_id=q.batch_id,player_id=q.player_id,seq=q.seq,level=q.level,
        kind=q.kind,offer_kind=q.offer_kind,spell_id=q.spell_id,node=q.node,options={table.unpack(q.options)}}
end

function Progression.new(world,combat,options)
    local api={}
    options=options or {}
    local choices_enabled=options.choices~=false
    local round=world.round()
    local level,xp,total,serial=1,0,0,0
    local indexed,buckets,queues,sequences={},{},{},{}
    local flying={}
    local batches,receipts,active,clock={},{},nil,0
    local seal_reward='unearned'
    local finished=false
    local pace_first=options.pace and assert(PACE_FIRST[options.pace],'unknown growth pace')
    local pace_cap=pace_first and pace_first+PACE_RAMP_LEVELS*PACE_STEP
    local pace_players
    local attune_pending,attune_issued,attune_serial={},{},0
    local queue_batch

    local function online(id)
        local h=combat.hero(id)
        if h and h.round==round and not h.departed and h.player and h.player:is_alive() then return h end
    end
    local function player_count()
        local n=0
        for id=1,4 do if online(id) then n=n+1 end end
        return math.max(1,n)
    end
    local function threshold(at_level)
        if not pace_first then return D.first_threshold+(at_level-1)*D.threshold_step end
        if at_level==1 then return pace_first end
        local base=math.min(pace_cap,pace_first+(at_level-1)*PACE_STEP)
        if options.pace=='tuned' then base=base+math.max(0,at_level-LATE_LEVEL)*LATE_STEP end
        local seats=pace_players or player_count()
        return math.floor((base*(100+20*(seats-1))+50)/100)
    end
    function api.state()
        return {round=round,level=level,xp=xp,threshold=threshold(level),required=threshold(level),total=total}
    end
    local function changed(event)
        if world.on_progression_change then world.on_progression_change(event,api.state()) end
    end
    function api.paused()
        return active~=nil or #batches>0
    end
    local function candidates(hero,kind,at_level,spell,node)
        local choices,ids,seen={},{},{}
        if kind=='attune' then
            for _,element in ipairs(Build.elements) do
                local card=Build.preview_attune(hero.build,spell,node,element)
                if card then ids[#ids+1],choices[#choices+1]=element,card end
            end
            return ids,choices,'attune'
        end
        local function collect(list,is_imprint)
            for _,id in ipairs(list) do
                if #ids==3 then break end
                local unlocked=true
                if is_imprint then
                    if options.unlocked_imprint then unlocked=options.unlocked_imprint(hero.id,id)
                    else unlocked=id~='AU_009' or options.debug_imprints==true end
                end
                if not seen[id] and unlocked then
                    local card=combat.preview_upgrade(hero,id)
                    if card then
                        ids[#ids+1],choices[#choices+1],seen[id]=id,card,true
                    end
                end
            end
        end
        if kind=='event' then
            if hero.build.expanded_spells and not options.legacy_choices then
                if Build.spell_level(hero.build,'SP_001')>0 or Build.spell_level(hero.build,'SP_009')>0
                    or Build.spell_level(hero.build,'SP_014')>0 then
                    -- Give the latest eligible spell its branches, with room for an orb choice.
                    local slots=hero.build.slots
                    for i=#slots,1,-1 do
                        local imprints=slots[i]=='SP_001' and beam_seal_pairs[(at_level-14)%3+1] or seal_imprints_by_spell[slots[i]]
                        if imprints then collect(imprints,true) end
                        if #ids>0 then break end
                    end
                    collect({'AU_007'},true)
                    collect({'AU_003','AU_002','AU_062','AU_014','AU_072','AU_077','AU_076','AU_067'},true)
                else
                    collect({'AU_014','AU_072'},true)
                end
            end
            collect(options.legacy_choices and {'AU_007'} or Build.imprints,true)
            if #ids>0 or options.legacy_choices then return ids,choices,'imprint' end
            collect(options.general_options or Build.order,false)
            return ids,choices,'generic'
        end
        local spell_offer=pace_first and at_level%4~=0 or not pace_first and at_level%2==1
        if not options.legacy_choices and at_level>=3 and spell_offer then
            if at_level==3 and hero.build.starter_spell then collect({hero.build.starter_spell},false) end
            if hero.build.expanded_spells then
                local ordered={}
                -- The level-nine rotation opens on Missile/Solar/Cardinal; Solar leads at ten.
                local count=at_level<6 and 4 or at_level<9 and 5 or #expanded_offers
                local start=at_level>=9 and at_level-5 or at_level-3
                local pool=expanded_offers
                local slots=hero.build.slots
                local pair_offers
                if slots[2]=='SP_007' and slots[3]=='SP_006' then pair_offers=guard_offers
                elseif slots[2]=='SP_006' and slots[3]=='SP_007' then pair_offers=final_offers end
                if at_level>=25 then
                    pool=full_offers
                    count,start=#pool,at_level-25
                elseif at_level>=22 then
                    pool=pair_offers or late_trios[slots[2]] or field_offers
                    count,start=#pool,0
                elseif at_level>=11 then
                    if at_level>=19 then pool=wings_offers
                    elseif at_level>=17 then pool=orbit_offers
                    elseif at_level>=14 then pool=beam_offers
                    else pool=late_offers end
                    count,start=#pool,at_level-11
                    -- Stagger this branch by one trio so a player can upgrade owned spells and reserve the fourth slot.
                    if at_level>=17 and slots[2]=='SP_013' then start=start+3 end
                    if at_level>=17 and pair_offers then start=start+1 end
                end
                for i=1,count do
                    ordered[i]=pool[(start+i-1)%count+1]
                end
                collect(ordered,false)
            else
                collect({'SP_007','SP_013','SP_003'},false)
            end
        end
        collect(options.general_options or Build.order,false)
        return ids,choices,'level'
    end
    local function refresh_member(b,seat,reward,hero)
        local ids,previews,offer_kind=candidates(hero,b.kind,b.level,reward.spell_id,reward.node)
        reward.options,reward.offer_kind=ids,offer_kind
        if #ids>0 then
            local previous=b.members[seat]
            b.members[seat]={reward=reward,choices=previews,revision=previous and previous.revision+1 or 1}
            world.record('CHOICE_OFFER',('batch=%s player=%d reward=%s kind=%s options=%s'):format(b.id,seat,reward.id,offer_kind,table.concat(ids,',')))
            return true
        end
        table.remove(queues[seat],1)
        b.members[seat]=nil
        world.record('CHOICE_UNAVAILABLE',('batch=%s player=%d reward=%s reason=no_options'):format(b.id,seat,reward.id))
        return false
    end
    function api.on_spell_level(seat,spell,before,after)
        local hero=online(seat)
        if finished or not choices_enabled or not hero or not hero.build or type(before)~='number'
            or type(after)~='number' or after<=before or Build.spell_level(hero.build,spell)~=after then return false end
        if not spells_for_attunement[spell] then return false end
        attune_issued[seat]=attune_issued[seat] or {}
        local issued=attune_issued[seat][spell] or {}
        attune_issued[seat][spell]=issued
        local eligible=false
        for _,node in ipairs(ATTUNE_NODES) do
            if before<node and after>=node and not issued[node] then
                issued[node]=true
                local slots=hero.build.attunements and hero.build.attunements[spell] or {}
                local enabled=node==7 or not options.dual_attune or options.dual_attune(seat,spell)
                if enabled and #slots<(node==7 and 1 or 2) then
                    attune_pending[seat]=attune_pending[seat] or {}
                    table.insert(attune_pending[seat],{spell_id=spell,node=node})
                    world.record('ATTUNE_THRESHOLD',('player=%d spell=%s node=%d before=%d after=%d')
                        :format(seat,spell,node,before,after))
                    eligible=true
                end
            end
        end
        return eligible
    end
    local function flush_rewards()
        if seal_reward=='pending' then
            seal_reward='queued'
            queue_batch(('r%d.EV_002'):format(round),'event')
        end
        -- Pack the same node across seats. A seat with multiple eligible spells gets
        -- a separate reward for each, even when they hit the threshold on one tick.
        for _,node in ipairs(ATTUNE_NODES) do
            while true do
                local members={}
                for seat=1,4 do
                    for i,entry in ipairs(attune_pending[seat] or {}) do
                        if entry.node==node then members[seat]=table.remove(attune_pending[seat],i);break end
                    end
                end
                if not next(members) then break end
                attune_serial=attune_serial+1
                queue_batch(('r%d.attune%d.%d'):format(round,attune_serial,node),'attune',members)
            end
        end
        attune_pending={}
    end
    local function activate()
        if finished or (world.all_heroes_down and world.all_heroes_down()) then return end
        if not active and (seal_reward=='pending' or next(attune_pending)) then flush_rewards() end
        while not active and #batches>0 do
            local b=table.remove(batches,1)
            local ids={}
            for seat=1,4 do
                local reward=b.rewards[seat]
                local hero=online(seat)
                if reward and hero and queues[seat] and queues[seat][1]==reward then
                    if refresh_member(b,seat,reward,hero) then
                        ids[#ids+1]=seat
                    end
                end
            end
            if #ids>0 then
                b.deadline=clock+CHOICE_TICKS
                active=b
                world.record('CHOICE_OPEN',('batch=%s level=%d clock=%d deadline=%d seats=%s')
                    :format(b.id,b.level,clock,b.deadline,table.concat(ids,',')))
                changed('choice_open')
            end
        end
    end
    local function close_if_ready()
        if not active then return end
        for _,m in pairs(active.members) do
            if not m.selected and not m.left then return end
        end
        local closed=active
        active=nil
        world.record('CHOICE_CLOSE',('batch=%s level=%d clock=%d queued=%d'):format(closed.id,closed.level,clock,#batches))
        changed('choice_close')
        activate()
    end
    function api.choice_state(seat)
        local s={active=active~=nil,round=round,seat=seat,clock=clock,submitted=false,
            remaining_ticks=0,seconds=0,choices={},members={},waiting={}}
        if not active then return s end
        s.batch_id,s.level,s.kind=active.id,active.level,active.kind
        s.remaining_ticks=math.max(0,active.deadline-clock)
        s.seconds=math.ceil(s.remaining_ticks/Build.hz)
        for id=1,4 do
            local m=active.members[id]
            if m then
                s.members[#s.members+1]={seat=id,submitted=m.selected~=nil,selected=m.selected,left=m.left==true}
                if not m.selected and not m.left then s.waiting[#s.waiting+1]=id end
                if id==seat and not m.left then
                    s.seq,s.reward_id,s.submitted,s.selected=m.reward.seq,m.reward.id,m.selected~=nil,m.selected
                    s.offer_kind,s.revision=m.reward.offer_kind,m.revision
                    s.spell_id,s.node=m.reward.spell_id,m.reward.node
                    for i,card in ipairs(m.choices) do
                        local copy={}
                        for k,v in pairs(card) do copy[k]=v end
                        s.choices[i]=copy
                    end
                end
            end
        end
        return s
    end
    local function apply_choice(seat,kind,origin)
        local m=active.members[seat]
        if not m or m.left or m.selected or not online(seat) then return false,'not_waiting' end
        local reward=m.reward
        if not queues[seat] or queues[seat][1]~=reward then return false,'wrong_reward' end
        local legal=false
        for _,candidate in ipairs(reward.options) do if candidate==kind then legal=true;break end end
        if not legal then return false,'invalid_option' end
        local hero=combat.hero(seat)
        local ok,change
        if reward.kind=='attune' then ok,change=Build.attune(hero.build,reward.spell_id,reward.node,kind)
        else ok,change=combat.apply_upgrade(hero,kind) end
        if not ok then
            if reward.kind=='attune' or not combat.preview_upgrade(hero,kind) then
                if refresh_member(active,seat,reward,combat.hero(seat)) then return false,'offer_changed' end
                return false,'no_options'
            end
            return false,'unavailable'
        end
        m.selected=kind
        table.remove(queues[seat],1)
        receipts[seat]=receipts[seat] or {}
        receipts[seat][reward.id]={batch=active.id,option=kind}
        world.record('CHOICE_APPLIED',('batch=%s reward=%s seq=%d player=%d option=%s origin=%s clock=%d before=%.4f after=%.4f rank=%d')
            :format(active.id,reward.id,reward.seq,seat,kind,origin,clock,change.before,change.after,change.after_rank))
        if change.category=='spell_level' then
            api.on_spell_level(seat,kind,change.before,change.after)
        elseif reward.kind=='attune' then
            world.record('ATTUNE_APPLIED',('batch=%s reward=%s player=%d spell=%s node=%d element=%s reaction=%s')
                :format(active.id,reward.id,seat,reward.spell_id,reward.node,kind,change.reaction or 'none'))
        end
        if world.on_choice_award then world.on_choice_award(seat,kind,change) end
        changed('choice_selected')
        return true,'applied',kind
    end
    function api.submit(seat,request_round,batch,reward,option,origin)
        if finished or (world.all_heroes_down and world.all_heroes_down()) then return false,'round_ended' end
        if request_round~=round then return false,'wrong_round' end
        if math.type(seat)~='integer' or seat<1 or seat>4 or not online(seat) then return false,'offline' end
        if type(batch)~='string' or type(reward)~='string' or type(option)~='string' then return false,'invalid_request' end
        origin=origin or 'ui'
        if origin~='ui' and origin~='local_test' then return false,'invalid_origin' end
        local receipt=receipts[seat] and receipts[seat][reward]
        if receipt and receipt.batch==batch then return option==receipt.option,'already_submitted',receipt.option end
        if not active or active.id~=batch then return false,'wrong_batch' end
        local m=active.members[seat]
        if not m or m.left then return false,'not_waiting' end
        if m.reward.id~=reward then return false,'wrong_reward' end
        local ok,why,chosen=apply_choice(seat,option,origin)
        if ok or why=='no_options' then close_if_ready() end
        return ok,why,chosen
    end
    local function pick_unit(h)
        if not h then return nil end
        local u=h.ghost_unit or h.unit
        if u and u:is_exist() and u:is_alive() and (h.ghost or not h.locked) then return u end
    end
    function api.queue(id)
        local copy={}
        if online(id) then
            for i,q in ipairs(queues[id] or {}) do copy[i]=copy_reward(q) end
        end
        return copy
    end
    function api.leave_seat(id)
        attune_pending[id]=nil
        local q=queues[id]
        local m=active and active.members[id]
        if not q and not m then return end
        queues[id]=nil
        if m and not m.left then
            m.left=true
            world.record('CHOICE_LEFT',('batch=%s player=%d clock=%d'):format(active.id,id,clock))
        end
        world.record('XP_REWARD_LEFT',('player=%d count=%d'):format(id,q and #q or 0))
        changed('leave')
        close_if_ready()
    end
    function api.control_step()
        if finished then return end
        clock=clock+1
        for id=1,4 do
            if queues[id] and not online(id) then api.leave_seat(id) end
        end
        if active and clock>=active.deadline then
            for seat=1,4 do
                local m=active.members[seat]
                if m and not m.left and not m.selected then
                    local _,reason=apply_choice(seat,m.choices[1].id,'timeout')
                    if reason=='offer_changed' then apply_choice(seat,active.members[seat].choices[1].id,'timeout') end
                end
            end
            close_if_ready()
        end
    end
    function api.orbs()
        local list={}
        for _,orb in pairs(indexed) do list[#list+1]=orb end
        table.sort(list,function(a,b) return a.serial<b.serial end)
        for i,orb in ipairs(list) do list[i]=copy_orb(orb) end
        return list
    end
    local function navigable(x,y)
        local pad=D.ground_clearance
        if not world.layout.contains(x,y,pad) then return false end
        for _, rock in ipairs(world.layout.obstacles) do
            if (x-rock.x)^2+(y-rock.y)^2<=(rock.radius+pad)^2 then return false end
        end
        local point=world.point(x,y)
        local has_walker=false
        for id=1,4 do
            local h=online(id)
            local walker=pick_unit(h)
            if walker then
                has_walker=true
                if walker:can_walk_to(walker:get_point(),point) then return true end
            end
        end
        -- With every hero down, keep the drop on this flat map's known open ground for the next life.
        return not has_walker
    end
    local function drop_position(actor,x,y)
        local function candidate(ox,oy)
            -- Point.create caches its input Lua coordinates. Read the native handle, as unit:get_point does.
            local handle=world.point(ox,oy).handle
            ox,oy=handle:get_x(),handle:get_y()
            if (ox-x)^2+(oy-y)^2<=D.drop_radius^2 and navigable(ox,oy) then return ox,oy end
        end
        local angle_slot=(actor.id*5+round*3)%16
        local size_slot=(actor.id+round)%3
        for ring=0,2 do
            local radius=D.drop_radius*(1+(size_slot+ring)%3)/3
            for turn=0,15 do
                local angle=((angle_slot+turn*5)%16)*math.pi/8
                local ox=x+radius*math.cos(angle)
                local oy=y+radius*math.sin(angle)
                local px,py=candidate(ox,oy)
                if px then return px,py end
            end
        end
        return candidate(x,y)
    end
    local function ground(orb)
        orb.gx,orb.gy=grid_units(orb.x),grid_units(orb.y)
        orb.cell=cell_key(orb.gx//PICKUP_UNITS,orb.gy//PICKUP_UNITS)
        buckets[orb.cell]=buckets[orb.cell] or {}
        buckets[orb.cell][orb.id]=orb
    end
    local function lift(orb)
        local bucket=buckets[orb.cell]
        bucket[orb.id]=nil
        if not next(bucket) then buckets[orb.cell]=nil end
        orb.cell=nil
    end
    function api.on_enemy_death(actor,x,y)
        if finished then return nil,'round_ended' end
        if not actor or actor.team~='enemy' or actor.round~=round or not actor.death_recorded then return nil,'not_current_death' end
        if actor.xp_orb_id then return nil,'already_dropped' end
        local amount=D.enemy_xp[actor.kind]
        if not amount then return nil,'unknown_enemy' end
        local ox,oy=drop_position(actor,x,y)
        if not ox then
            world.record('XP_ORB_INVALID',('source=%d kind=%s death_x=%.2f death_y=%.2f reason=no_legal_point')
                :format(actor.id,actor.kind,x,y))
            return nil,'no_legal_point'
        end
        serial=serial+1
        local id=('r%d.e%d.l%d'):format(round,actor.id,actor.life)
        local orb={id=id,round=round,serial=serial,source=actor.id,kind=actor.kind,x=ox,y=oy,
            amount=amount,created=world.tick()}
        actor.xp_orb_id=id
        indexed[id]=orb
        ground(orb)
        world.record('XP_ORB_DROP',('id=%s source=%d kind=%s x=%.2f y=%.2f death_x=%.2f death_y=%.2f amount=%d offset=%.2f')
            :format(id,actor.id,actor.kind,ox,oy,x,y,amount,math.sqrt((ox-x)^2+(oy-y)^2)))
        if world.on_orb_spawn then world.on_orb_spawn(copy_orb(orb)) end
        return copy_orb(orb)
    end
    queue_batch=function(batch,kind,members)
        local group={id=batch,kind=kind,level=level,rewards={},members={}}
        for seat=1,4 do
            local hero=online(seat)
            local entry=members and members[seat]
            if hero and (not members or entry) then
                local seq=(sequences[seat] or 0)+1
                local spell,node=entry and entry.spell_id,entry and entry.node
                local ids,_,offer_kind=candidates(hero,kind,level,spell,node)
                local reward={id=('r%d.p%d.q%d'):format(round,seat,seq),player_id=seat,seq=seq,level=level,
                    batch_id=batch,kind=kind,offer_kind=offer_kind,spell_id=spell,node=node,options=ids}
                queues[seat]=queues[seat] or {}
                queues[seat][#queues[seat]+1]=reward
                sequences[seat]=seq
                group.rewards[seat]=reward
                local receipt=('player=%d seq=%d batch=%s level=%d reward=%s'):format(seat,seq,batch,level,reward.id)
                if kind=='attune' then world.record('ATTUNE_QUEUED',receipt..(' spell=%s node=%d'):format(spell,node))
                else world.record(kind=='level' and 'XP_REWARD_QUEUED' or 'SEAL_REWARD_QUEUED',receipt) end
            end
        end
        if choices_enabled and next(group.rewards) then batches[#batches+1]=group end
    end
    local function grant_level()
        level=level+1
        local batch=('r%d.level%d'):format(round,level)
        world.record('XP_LEVEL',('batch=%s level=%d xp=%d threshold=%d'):format(batch,level,xp,threshold(level)))
        queue_batch(batch,'level')
    end
    function api.on_seal_success(fact)
        if finished or seal_reward~='unearned' or fact.round~=round or fact.tick~=world.tick() or fact.event~='EV_002' then return end
        seal_reward='pending'
    end
    local function settle(entry)
        local orb=entry.orb
        if indexed[orb.id]~=orb then return false,'gone' end
        -- Claim and unlink before publishing anything that could re-enter a pickup callback.
        indexed[orb.id],flying[orb.id],orb.flight=nil,nil,nil
        if pace_first and not pace_players then
            -- Freeze the roster for this run's curve at its first real pickup.
            pace_players=player_count()
            world.record('XP_PACE',('profile=%s seats=%d first=%d step=%d cap=%d extra_seat_percent=20 late_from=%d late_step=%d')
                :format(options.pace,pace_players,pace_first,PACE_STEP,pace_cap,LATE_LEVEL,options.pace=='tuned' and LATE_STEP or 0))
        end
        world.record('XP_PICKUP',('id=%s player=%d contenders=%s count=%d amount=%d x=%.3f y=%.3f'):format(
            orb.id,entry.winner,table.concat(entry.seats,','),#entry.seats,orb.amount,orb.x,orb.y))
        xp,total=xp+orb.amount,total+orb.amount
        while xp>=threshold(level) do
            xp=xp-threshold(level)
            grant_level()
        end
        world.record('XP_TEAM',('id=%s player=%d gained=%d level=%d xp=%d threshold=%d total=%d')
            :format(orb.id,entry.winner,orb.amount,level,xp,threshold(level),total))
        if world.on_orb_remove then world.on_orb_remove(copy_orb(orb),'pickup',entry.winner,api.state()) end
        changed('pickup')
        return true,'picked'
    end
    local function consider(entry,id,gx,gy)
        local dx,dy=entry.orb.gx-gx,entry.orb.gy-gy
        local d=dx*dx+dy*dy
        if d>PICKUP_UNITS*PICKUP_UNITS then return end
        entry.seats[#entry.seats+1]=id
        if not entry.winner or d<entry.distance or (d==entry.distance and id<entry.winner) then
            entry.winner,entry.distance=id,d
        end
    end
    local function attract(entry)
        local orb=entry.orb
        local unit=pick_unit(online(entry.winner))
        if not unit or orb.flight or indexed[orb.id]~=orb then return false,'ineligible' end
        local target=unit:get_point()
        local x,y=target:get_x(),target:get_y()
        lift(orb)
        entry.remaining=D.flight_ticks
        orb.flight,flying[orb.id]=entry,entry
        world.record('XP_ATTRACT',('id=%s player=%d contenders=%s count=%d x=%.3f y=%.3f target_x=%.3f target_y=%.3f')
            :format(orb.id,entry.winner,table.concat(entry.seats,','),#entry.seats,orb.x,orb.y,x,y))
        if entry.distance==0 then
            orb.x,orb.y=x,y
            return settle(entry)
        end
        return true,'attracting'
    end
    local function advance(entry)
        local orb=entry.orb
        local unit=pick_unit(online(entry.winner))
        if not unit then
            flying[orb.id],orb.flight=nil,nil
            ground(orb)
            world.record('XP_ATTRACT_LOST',('id=%s player=%d x=%.3f y=%.3f'):format(orb.id,entry.winner,orb.x,orb.y))
            return
        end
        local target=unit:get_point()
        local x,y=target:get_x(),target:get_y()
        if entry.remaining==1 or (grid_units(orb.x)==grid_units(x) and grid_units(orb.y)==grid_units(y)) then
            orb.x,orb.y=x,y
            return settle(entry)
        end
        -- Close the remaining gap over the remaining battle frames, tracking the current control unit.
        orb.x,orb.y=orb.x+(x-orb.x)/entry.remaining,orb.y+(y-orb.y)/entry.remaining
        entry.remaining=entry.remaining-1
        if world.on_orb_move then world.on_orb_move(orb.id,orb.x,orb.y) end
    end
    function api.try_pickup(orb_id,seat)
        if finished or (world.all_heroes_down and world.all_heroes_down()) then return false,'round_ended' end
        if api.paused() then return false,'paused' end
        local orb=indexed[orb_id]
        if not orb then return false,'gone' end
        if orb.flight then return false,'in_flight' end
        if world.tick()<=orb.created then return false,'newborn' end
        if not pick_unit(online(seat)) then return false,'ineligible' end
        local entry={orb=orb,seats={}}
        for id=1,4 do
            local unit=pick_unit(online(id))
            if unit then
                local p=unit:get_point()
                consider(entry,id,grid_units(p:get_x()),grid_units(p:get_y()))
            end
        end
        if not entry.winner then return false,'out_of_range' end
        if entry.winner~=seat then return false,'another_collector' end
        local ok,why=attract(entry)
        activate()
        return ok,why
    end
    function api.activate_pending()
        -- Combat can break a seal before this tick's shared XP pickups are counted.
        -- Append the event after every level from those pickups, then open the first batch.
        activate()
    end
    local function scan_ground(ordered)
        local touched={}
        for id=1,4 do
            local unit=pick_unit(online(id))
            if unit then
                local pos=unit:get_point()
                local gx,gy=grid_units(pos:get_x()),grid_units(pos:get_y())
                local cx,cy=gx//PICKUP_UNITS,gy//PICKUP_UNITS
                for ox=-1,1 do
                    for oy=-1,1 do
                        local bucket=buckets[cell_key(cx+ox,cy+oy)]
                        if bucket then
                            for key,orb in pairs(bucket) do
                                if orb.created<world.tick() then
                                    local entry=touched[key]
                                    if not entry then
                                        entry={orb=orb,seats={}}
                                        touched[key]=entry
                                        ordered[#ordered+1]=entry
                                    end
                                    consider(entry,id,gx,gy)
                                end
                            end
                        end
                    end
                end
            end
        end
    end
    function api.step(defer_choices)
        if finished or api.paused() then return end
        for id=1,4 do
            if queues[id] and not online(id) then api.leave_seat(id) end
        end
        if not next(indexed) then return end
        local ordered={}
        for _,entry in pairs(flying) do ordered[#ordered+1]=entry end
        if world.tick()%D.scan_ticks==0 and next(buckets) then scan_ground(ordered) end
        table.sort(ordered,function(a,b) return a.orb.serial<b.orb.serial end)
        for _,entry in ipairs(ordered) do
            if entry.orb.flight then advance(entry)
            elseif entry.winner then attract(entry) end
        end
        if defer_choices then return #batches > 0 end
        activate()
    end
    function api.clear_drops(reason)
        local orbs=api.orbs()
        indexed,buckets,flying={},{},{}
        for _,orb in ipairs(orbs) do
            if world.on_orb_remove then world.on_orb_remove(orb,reason) end
        end
        return #orbs
    end
    function api.finish_round()
        if finished then return end
        finished=true
        api.clear_drops('round_ended')
        queues,batches,active,attune_pending={},{},nil,{}
        changed('round_ended')
    end
    function api.reset()
        if next(indexed) then api.clear_drops('reset') end
        finished=false
        pace_players=nil
        local previous=round
        round,level,xp,total,serial=world.round(),1,0,0,0
        indexed,buckets,flying,queues,sequences={},{},{},{},{}
        batches,receipts,active,clock,seal_reward={},{},nil,0,'unearned'
        attune_pending,attune_issued,attune_serial={},{},0
        world.record('XP_RESET',('previous=%d level=1 xp=0 threshold=%d pickup_radius=%d'):format(previous,threshold(1),D.pickup_radius))
        changed('reset')
    end
    return api
end

return Progression
