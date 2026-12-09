-- Shared run XP. All pickup decisions run on the synchronized simulation clock.
local Progression = {}
local event_receipts={EV_001='SPORE_REWARD_QUEUED',EV_002='SEAL_REWARD_QUEUED',EV_004='FIRE_RITE_REWARD_QUEUED'}
-- D prototype values. The source catalog confirms shared XP but leaves distances,
-- enemy payouts, the XP curve and player-count scaling unspecified.
local D = {
    drop_radius=96, pickup_radius=240, scan_ticks=2, flight_ticks=6, ground_clearance=12,
    enemy_xp={EN_001=4,EN_005=6,EN_012=6}, first_threshold=10, threshold_step=5,
}
local Build = require 'mifa_spell_build'
local Common = require 'mifa_common_upgrades'
local Pin = require 'mifa_choice_pin'
local Relics = require 'mifa_relics'
local Trace = require 'mifa_event_trace'
local DrawLog = require 'mifa_choice_draw_log'
local banish_pools={level=true,event=true,relic=true}
-- RS_014 is spent on ordinary team-level offers. Event imprints and their
-- fallback stay event rewards; both physical chests have their own relic pool.
-- Attunement, learned-spell follow-ups and automatic scroll grants use no redraw.
function Progression.allows_reroll(kind)
    return kind=='level'
end
local default_reward_order={'level','event','relic','attune'}
local window_input = arg and arg.lua_mifa_input_pair == 'yes'
local CHOICE_TICKS = (window_input and 240 or 20)*Build.hz
local ATTUNE_NODES={7,14}
local base_spells={'SP_007','SP_013','SP_003'}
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
local seal_imprints_by_spell={SP_002={'AU_005'},SP_005={'AU_072'},SP_006={'AU_014','AU_013'},SP_008={'AU_021','AU_020'},SP_009={'AU_077','AU_076'},
    SP_010={'AU_022'},SP_014={'AU_067'}}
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
        message_id=o.message_id,parent_message_id=o.parent_message_id,
        collector=o.flight and o.flight.winner,flight_remaining=o.flight and o.flight.remaining}
end

local function copy_reward(q)
    return {id=q.id,batch_id=q.batch_id,player_id=q.player_id,seq=q.seq,level=q.level,
        message_id=q.message_id,parent_message_id=q.parent_message_id,
        kind=q.kind,offer_kind=q.offer_kind,spell_id=q.spell_id,node=q.node,chest_id=q.chest_id,
        chest_source=q.chest_source,parent_id=q.parent_id,options={table.unpack(q.options)},
        omen_count=q.omen_count,omen_due=q.omen_due,omen_option=q.omen_option}
end

function Progression.new(world,combat,options)
    local api={}
    options=options or {}
    local is_slot_unlock_level=combat.is_slot_unlock_level or Build.is_slot_unlock_level
    local choices_enabled=options.choices~=false
    local card_roll=options.card_roll or function(low,high) return GameAPI.get_random_int(low,high) end
    local relic_pool=options.relic_pool or Relics.order
    local relic_roll=options.relic_roll or function(low,high) return GameAPI.get_random_int(low,high) end
    local draw_log=DrawLog.new(world,options,Build,Common,Relics)
    local round=world.round()
    local level,xp,total,serial=1,0,0,0
    local xp_remainder_bp=0 -- Ten-thousandths of one shared XP point.
    local indexed,buckets,queues,sequences={},{},{},{}
    local dropped_lives,last_choices={},{}
    local last_xp_message
    local left_seats={}
    local rerolls_spent={}
    local banished,banishes_spent,pins_spent={},{},{}
    local resume_after_leave=false
    local flying={}
    local batches,receipts,active,clock={},{},nil,0
    local earned_events,opened_chests={},{}
    local pending_groups,group_serial={},0
    local priorities={}
    for rank,kind in ipairs(options.reward_order or default_reward_order) do
        assert(rank<=#default_reward_order and not priorities[kind],'duplicate or extra reward priority')
        priorities[kind]=rank
    end
    for _,kind in ipairs(default_reward_order) do assert(priorities[kind],'missing reward priority: '..kind) end
    local finished=false
    local pace_first=options.pace and assert(PACE_FIRST[options.pace],'unknown growth pace')
    local pace_cap=pace_first and pace_first+PACE_RAMP_LEVELS*PACE_STEP
    local pace_players
    local attune_pending,attune_issued,attune_serial={},{},0
    local queue_batch

    local function online(id)
        if left_seats[id] then return end
        local h=combat.hero(id)
        if h and h.round==round and not h.departed and h.player and h.player:is_alive() then return h end
    end
    local potions=options.potions and require('mifa_potions').new(world,combat,online)
    function api.potions()
        return potions and potions.list() or {}
    end
    function api.try_pickup_potion(id,seat)
        if finished or api.paused() then return false,'unavailable' end
        if not potions or not online(seat) then return false,'ineligible' end
        return potions.try_pickup(id,seat)
    end
    local function player_count()
        local n=0
        for id=1,4 do if online(id) then n=n+1 end end
        return math.max(1,n)
    end
    function api.has_relic(seat,id)
        local hero=combat.hero(seat)
        return hero~=nil and hero.round==round and hero.build~=nil and hero.build.relics~=nil and hero.build.relics[id]==true
    end
    local function threshold(at_level)
        if not pace_first then return D.first_threshold+(at_level-1)*D.threshold_step end
        if at_level==1 then return pace_first end
        local base=math.min(pace_cap,pace_first+(at_level-1)*PACE_STEP)
        if options.pace=='tuned' then base=base+math.max(0,at_level-LATE_LEVEL)*LATE_STEP end
        local seats=pace_players or player_count()
        return math.floor((base*(100+20*(seats-1))+50)/100)
    end
    function api.state(seat)
        local state={round=round,level=level,xp=xp,threshold=threshold(level),required=threshold(level),total=total,
            xp_remainder=xp_remainder_bp//100,xp_remainder_bp=xp_remainder_bp}
        if seat then
            local hero=combat.hero(seat)
            local build=hero and hero.round==round and hero.build or {}
            local inventory={}
            for _,id in ipairs(Relics.order) do
                if build.relics and build.relics[id] then inventory[#inventory+1]=id end
            end
            state.result_relics={ids=inventory,saved_luck=build.saved_luck or 0,
                common_refine_stacks=build.common_refine_stacks or 0,still_stride_stacks=build.still_stride_stacks or 0,
                objectives=build.relic_objectives or 0,level=build.relic_level or 1}
        end
        return state
    end
    function api.last_choice_message(seat)
        return last_choices[seat]
    end
    local function changed(event)
        if world.on_progression_change then world.on_progression_change(event,api.state()) end
    end
    function api.paused()
        return active~=nil or #batches>0
    end
    function api.has_pending_rewards()
        if api.paused() or #pending_groups>0 or next(attune_pending) then return true end
        for seat=1,4 do
            if queues[seat] and #queues[seat]>0 and online(seat) then return true end
        end
        return false
    end
    local function remaining_rerolls(seat,hero)
        return math.max(0,(hero.build.reroll_allowance or 0)-(rerolls_spent[seat] or 0))
    end
    function api.is_banished(seat,pool,option)
        return banish_pools[pool]==true and banished[seat]~=nil and banished[seat][option]==true
    end
    local function favor_new(list,previous)
        if not previous then return list end
        local ordered={}
        for _,id in ipairs(list) do if not previous[id] then ordered[#ordered+1]=id end end
        for _,id in ipairs(list) do if previous[id] then ordered[#ordered+1]=id end end
        return ordered
    end
    local function legal_relics(hero,allow_scroll,count)
        count=count or player_count()
        local ids,cards,filtered={},{},false
        for _,id in ipairs(relic_pool) do
            if (id~='RL_016' or allow_scroll) and not api.has_relic(hero.id,id) then
                local card=Relics.preview(hero.build,id,count)
                if card then
                    if api.is_banished(hero.id,'relic',id) then filtered=true
                    else ids[#ids+1],cards[#cards+1]=id,card end
                end
            end
        end
        return ids,cards,filtered,count
    end
    local function release_pin(hero,reward,why)
        world.record('CHOICE_PIN_RELEASED',('batch=%s reward=%s player=%d option=%s slot=%d reason=%s')
            :format(reward.batch_id,reward.id,hero.id,reward.pinned.id,reward.pinned.slot,why))
        Pin.clear(reward)
    end
    local function imprint_unlocked(seat,id)
        if options.unlocked_imprint then return options.unlocked_imprint(seat,id) end
        return id~='AU_009' or options.debug_imprints==true
    end
    local function preview_choice(hero,reward,id,tier)
        if api.is_banished(hero.id,reward.kind,id) then return nil end
        if reward.kind=='relic' then return Relics.preview(hero.build,id,player_count()) end
        local card=combat.preview_upgrade(hero,id,tier,reward.level)
        if card and card.category=='imprint' and reward.kind=='event' and not imprint_unlocked(hero.id,id) then return nil end
        return card
    end
    local function relic_offer(hero,reward,draw,opening,previous)
        local ids,cards,filtered,seats=legal_relics(hero,reward.chest_source~='extra')
        for _,id in ipairs(ids) do draw:consider(id) end
        local key=table.concat(ids,',')
        if #ids>3 then
            if reward.relic_draw_key~=key then
                -- Keep the still-eligible cards from an open panel when party
                -- membership changes. Draw only the replacement slots.
                local protected={}
                for _,card in ipairs(previous or {}) do protected[card.id]=true end
                local sample={}
                for _,id in ipairs(ids) do if not protected[id] then sample[#sample+1]=id end end
                local slots=3-(#ids-#sample)
                reward.relic_keep=protected
                if slots>0 then
                    local removal=0
                    while #sample>slots do
                        removal=removal+1
                        table.remove(sample,draw:roll(relic_roll,'relic_remove',removal,1,#sample,sample))
                    end
                    for _,id in ipairs(sample) do reward.relic_keep[id]=true end
                end
            end
            for i=#ids,1,-1 do
                if not reward.relic_keep[ids[i]] then table.remove(ids,i);table.remove(cards,i) end
            end
        end
        reward.relic_draw_key=key
        if reward.pinned then
            local pinned
            for _,card in ipairs(cards) do
                if card.id==reward.pinned.id then pinned=card;break end
            end
            if pinned then ids,cards=Pin.merge(reward.pinned,pinned,cards)
            else release_pin(hero,reward,'ineligible') end
        end
        if opening then
            world.record('RELIC_POOL',('player=%d batch=%s reward=%s chest=%s source=%s seats=%d pool=%s options=%s')
                :format(hero.id,reward.batch_id,reward.id,reward.chest_id,reward.chest_source,seats,
                    key~='' and key or 'none',#ids>0 and table.concat(ids,',') or 'none'))
        end
        return ids,cards,'relic',filtered
    end
    local function ensure_omen(hero,reward,ids,cards)
        if not reward.omen_due then return end
        reward.omen_option=nil
        local pinned=reward.pinned and reward.pinned.id
        local present,first_new={},nil
        for slot,card in ipairs(cards) do
            present[card.id]=true
            card.omen_guaranteed=nil
            if card.category=='new_spell' and not first_new then first_new=slot end
        end
        local function mark(slot,card)
            ids[slot],cards[slot],reward.omen_option=card.id,card,card.id
            card.omen_guaranteed=true
        end
        local function legendary(id)
            if not Common.cards[id] or api.is_banished(hero.id,'level',id) then return nil end
            local card=combat.preview_upgrade(hero,id,4,reward.level)
            if card and card.category=='generic' and card.tier==4 then return card end
        end
        for slot,card in ipairs(cards) do
            if card.tier==4 and legendary(card.id) then mark(slot,card);return end
        end
        -- Prefer an identity already drawn for this player. A lower-tier pin keeps its rarity.
        for slot=#cards,1,-1 do
            local current=cards[slot]
            local card=current.id~=pinned and legendary(current.id)
            if card then
                card.roll,card.luck,card.identity_roll=current.roll,current.luck,current.identity_roll
                mark(slot,card)
                return
            end
        end
        local pool=options.general_options or (options.legacy_choices and Build.order) or Common.rotation
        local available={}
        for _,id in ipairs(pool) do
            if not present[id] and legendary(id) then available[#available+1]=id end
        end
        if #available==0 then return end
        local ordinal=reward.omen_count//Relics.cards.RL_020.guaranteed_legendary_every_levels
        local start=(ordinal+hero.id-2+(reward.redraw or 0))%#available
        local next_ids={}
        for offset=0,#available-1 do next_ids[#next_ids+1]=available[(start+offset)%#available+1] end
        -- The fallback uses the owner's cycle and redraw; it never advances the shared RNG.
        local id=favor_new(next_ids,reward.previous_options)[1]
        local slot=#cards+1
        if slot>3 then
            for i=#cards,1,-1 do
                if ids[i]~=pinned and i~=first_new then slot=i;break end
            end
        end
        mark(slot,legendary(id))
    end
    local function record_omen_offer(reward,cards,revision)
        if not reward.omen_due then return end
        local slot=0
        for i,card in ipairs(cards) do if card.omen_guaranteed then slot=i;break end end
        world.record('RELIC_OMEN_OFFER',('player=%d level=%d count=%d batch=%s reward=%s option=%s slot=%d tier=%d revision=%d')
            :format(reward.player_id,reward.level,reward.omen_count,reward.batch_id,reward.id,
                reward.omen_option or 'none',slot,slot>0 and 4 or 0,revision))
    end
    local function candidates(hero,kind,at_level,reward,draw,opening,previous)
        local choices,ids,seen={},{},{}
        if kind=='relic' then
            return relic_offer(hero,reward,draw,opening,previous)
        elseif kind=='spell_upgrade' then
            for _,card in ipairs(Build.spell_upgrade_options(hero.build,reward.spell_id)) do
                if #ids==3 then break end
                ids[#ids+1],choices[#choices+1]=card.id,card
            end
            return ids,choices,kind
        elseif kind=='attune' then
            for _,element in ipairs(Build.elements) do
                local card=Build.preview_attune(hero.build,reward.spell_id,reward.node,element)
                if card then ids[#ids+1],choices[#choices+1]=element,card end
            end
            return ids,choices,'attune'
        end
        local pinslot,pincard
        if reward.pinned then
            pinslot,pincard=Pin.valid(reward,function(id,tier) return preview_choice(hero,reward,id,tier) end)
            if not pincard then
                if kind=='event' then release_pin(hero,reward,'ineligible') else Pin.clear(reward) end
            end
        end
        local limit=pincard and 2 or 3
        local filtered=false
        local function allowed(id,tier)
            if pincard and pincard.id==id then return false end
            if api.is_banished(hero.id,kind,id) then
                if not filtered and combat.preview_upgrade(hero,id,tier,at_level) then filtered=true end
                return false
            end
            return true
        end
        local function collect(list,is_imprint)
            for _,id in ipairs(list) do
                if #ids==limit then break end
                local unlocked=not is_imprint or imprint_unlocked(hero.id,id)
                if not seen[id] and unlocked and allowed(id) then
                    local card=combat.preview_upgrade(hero,id,nil,at_level)
                    if card then
                        ids[#ids+1],choices[#choices+1],seen[id]=id,card,true
                        draw:consider(id)
                    end
                end
            end
        end
        local function collect_common()
            if #ids>=limit then return end
            if not choices_enabled or options.general_options or options.legacy_choices or (kind=='level' and at_level==2 and not reward.redraw) then
                collect(favor_new(options.general_options or Build.order,reward.previous_options),false)
                return
            end
            -- Keep spell opportunities on their existing levels. Each dedicated general
            -- level advances the three-card window through every common upgrade.
            local period=pace_first and 4 or 2
            local wave=math.max(0,(at_level-4)//period)
            local first=(wave+(reward.redraw or 0))*3
            local pool=Common.rotation
            local luck=Build.effective_bonus(hero.build,'UG_013')
            reward.rarity_rolls=reward.rarity_rolls or {}
            reward.identity_rolls=reward.identity_rolls or {}
            local function eligible_at(tier)
                local eligible={}
                -- Draw within this wave. Only when its cards are exhausted or
                -- unavailable at this rarity do later entries fill the empty slot.
                for offset=0,#pool-1 do
                    if offset==3 and #eligible>0 then break end
                    local id=pool[(first+offset)%#pool+1]
                    if not seen[id] and allowed(id,tier) then
                        local card=combat.preview_upgrade(hero,id,tier,at_level)
                        if card then
                            eligible[#eligible+1]=card
                            if #eligible==3 then break end
                        end
                    end
                end
                return eligible
            end
            if draw.phase=='reroll' then
                -- An exhausted rotation stays empty for every roll. Once an actual
                -- redraw starts, preserve its original number and order of samples.
                local possible=false
                for tier=Common.tier(luck,0),Common.tier(luck,999) do
                    if #eligible_at(tier)>0 then possible=true;break end
                end
                if not possible then return end
            end
            for slot=#ids+1,limit do
                local roll=reward.rarity_rolls[slot]
                if roll==nil then
                    roll=draw:roll(card_roll,'rarity',slot,0,999)
                    reward.rarity_rolls[slot]=roll
                    -- Six equally likely values divide evenly into 1, 2, or 3 eligible cards.
                    reward.identity_rolls[slot]=draw:roll(card_roll,'identity',slot,0,5)
                end
                local tier=Common.tier(luck,roll)
                local eligible=eligible_at(tier)
                draw:window(slot,eligible)
                if #eligible>0 then
                    local identity=reward.identity_rolls[slot]
                    local card=eligible[1+identity%#eligible]
                    card.roll,card.luck,card.identity_roll=roll,luck,identity
                    ids[#ids+1],choices[#choices+1],seen[card.id]=card.id,card,true
                    if opening then
                        world.record('COMMON_CARD_OFFER',('player=%d level=%d slot=%d option=%s roll=%d luck=%d tier=%d base_tier=%d delta=%d identity_roll=%d eligible=%d')
                            :format(hero.id,at_level,slot,card.id,roll,luck,tier,Common.tier(0,roll),card.delta,identity,#eligible))
                    end
                end
            end
        end
        -- A genuine expanded reward must let the player keep a free slot. Preserve
        -- the rotation's candidates whenever they already include such an option.
        local function keep_slot_optional(ordered)
            if not choices[1] or choices[1].reward_level~=at_level or choices[1].slot<3 then return end
            if pincard and pincard.category~='new_spell' then return end
            for _,card in ipairs(choices) do
                if card.category~='new_spell' then return end
            end
            local function first_owned(pool)
                for _,id in ipairs(pool) do
                    if Build.spell_level(hero.build,id)>0 and allowed(id) then
                        local card=combat.preview_upgrade(hero,id,nil,at_level)
                        if card then return card end
                    end
                end
            end
            local keep=first_owned(ordered) or first_owned(hero.build.slots)
            -- The same late trio leads both levels 22 and 23. Show its third
            -- spell on the second opportunity if all three are still unlearned.
            local index=(#choices==limit and at_level==23) and 2 or math.min(#choices+1,limit)
            local displaced=choices[index]
            if keep then
                if displaced then seen[displaced.id]=nil end
                choices[index],ids[index],seen[keep.id]=keep,keep.id,true
            elseif displaced then
                table.remove(choices,index)
                table.remove(ids,index)
                seen[displaced.id]=nil
                collect_common()
                -- If the owner's common pool is also exhausted, retain the third spell.
                if #choices<limit then
                    table.insert(choices,index,displaced)
                    table.insert(ids,index,displaced.id)
                    seen[displaced.id]=true
                end
            end
        end
        if kind=='event' then
            -- A common card can only be pinned in the fallback pool. First check
            -- whether this refresh has restored the higher-priority imprint offer.
            if pincard then limit=pincard.category=='imprint' and pinslot.columns-1 or 3 end
            if hero.build.expanded_spells and not options.legacy_choices then
                if Build.spell_level(hero.build,'SP_001')>0 or Build.spell_level(hero.build,'SP_002')>0 or Build.spell_level(hero.build,'SP_008')>0 or Build.spell_level(hero.build,'SP_009')>0
                    or Build.spell_level(hero.build,'SP_010')>0 or Build.spell_level(hero.build,'SP_014')>0 then
                    -- Keep the latest eligible branch (up to two cards) before the wing and starter options.
                    local slots=hero.build.slots
                    for i=#slots,1,-1 do
                        local imprints=slots[i]=='SP_001' and beam_seal_pairs[(at_level-14)%3+1] or seal_imprints_by_spell[slots[i]]
                        if imprints then collect(imprints,true) end
                        if #ids>0 then
                            -- Both star imprints can fill two slots. Offer the starting spell's
                            -- imprint before a learned spell takes the remaining slot.
                            if slots[i]=='SP_008' and #ids==2 then
                                collect({slots[1]=='SP_018' and 'AU_044' or 'AU_007'},true)
                            end
                            break
                        end
                    end
                    collect({'AU_011','AU_044','AU_007'},true)
                    collect({'AU_021','AU_020','AU_022','AU_013','AU_005','AU_003','AU_002','AU_062','AU_014','AU_072','AU_077','AU_076','AU_067'},true)
                else
                    collect({'AU_014','AU_013','AU_072','AU_011'},true)
                    -- If Cardinal leaves a slot open, keep an imprint for the hero's starting spell.
                    if Build.spell_level(hero.build,'SP_006')>0 then
                        collect({hero.build.starter_spell=='SP_018' and 'AU_044' or 'AU_007'},true)
                    end
                end
            end
            collect(options.legacy_choices and {'AU_007'} or Build.imprints,true)
            if pincard and pincard.category=='imprint' then
                ids,choices=Pin.merge(pinslot,pincard,choices)
                return ids,choices,'imprint',filtered
            end
            if #ids>0 or options.legacy_choices then
                if pincard then release_pin(hero,reward,'pool_changed') end
                return ids,choices,'imprint',filtered
            end
            if pincard then limit=pinslot.columns-1 end
            collect_common()
            if pincard then ids,choices=Pin.merge(pinslot,pincard,choices) end
            return ids,choices,'generic',filtered
        end
        local spell_offer=pace_first and at_level%4~=0 or not pace_first and at_level%2==1
        local milestone=is_slot_unlock_level(at_level)
        if not options.legacy_choices and at_level>=3 and (spell_offer or milestone) then
            local ordered={}
            if at_level==3 and hero.build.starter_spell then ordered[1]=hero.build.starter_spell end
            if hero.build.expanded_spells then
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
                    ordered[#ordered+1]=pool[(start+i-1)%count+1]
                end
            elseif hero.build.starter_spell and hero.build.starter_spell~='SP_003' then
                ordered[#ordered+1]=hero.build.starter_spell
                local offset=at_level%#base_spells
                for i=1,#base_spells do
                    ordered[#ordered+1]=base_spells[(offset+i-1)%#base_spells+1]
                end
            else
                for _,id in ipairs(base_spells) do ordered[#ordered+1]=id end
            end
            -- Reserve an eligible new spell before the three-card cap can hide it
            -- behind owned spells. An owner with no eligible spell keeps their normal reward.
            ordered=favor_new(ordered,reward.previous_options)
            if milestone and not (pincard and pincard.category=='new_spell') then
                for _,id in ipairs(ordered) do
                    if Build.spell_level(hero.build,id)==0 then
                        collect({id},false)
                        if #ids>0 then break end
                    end
                end
            end
            if spell_offer or #ids>0 or (milestone and pincard and pincard.category=='new_spell') then collect(ordered,false) end
            if hero.build.expanded_spells then keep_slot_optional(ordered) end
        end
        collect_common()
        if pincard then ids,choices=Pin.merge(pinslot,pincard,choices) end
        ensure_omen(hero,reward,ids,choices)
        return ids,choices,'level',filtered
    end
    local function refresh_member(b,seat,reward,hero)
        local previous=b.members[seat]
        local same_relic=previous and previous.reward==reward and reward.kind=='relic'
        local revision=previous and previous.revision+1 or 1
        local phase=previous and previous.reward==reward and 'refresh' or 'open'
        local draw=draw_log.begin(hero,reward,phase,revision,banished[seat])
        local ids,previews,offer_kind,filtered=candidates(hero,reward.kind,reward.level,reward,draw,true,same_relic and previous.choices)
        reward.options,reward.offer_kind=ids,offer_kind
        draw:finish(previews,offer_kind,#ids>0 and 'ready' or 'empty')
        record_omen_offer(reward,previews,revision)
        if #ids>0 then
            if same_relic then reward.edited=true end
            b.members[seat]={reward=reward,choices=previews,revision=revision,
                deadline=previous and previous.deadline}
            world.record('CHOICE_OFFER',('batch=%s player=%d reward=%s kind=%s options=%s'):format(b.id,seat,reward.id,offer_kind,table.concat(ids,',')))
            return true
        end
        table.remove(queues[seat],1)
        b.members[seat]=nil
        local reason=filtered and 'filtered_empty' or reward.kind=='relic' and 'relic_empty' or 'no_options'
        world.record('CHOICE_UNAVAILABLE',('batch=%s player=%d reward=%s reason=%s kind=%s spell=%s')
            :format(b.id,seat,reward.id,reason,reward.kind,reward.spell_id or 'none'))
        if (filtered or reward.kind=='relic' or reward.kind=='event') and world.on_choice_unavailable then world.on_choice_unavailable(seat,reason,reward.kind) end
        return false
    end
    local function refresh_changed_event(seat,m,hero)
        if m.reward.kind~='event' then return end
        for _,card in ipairs(m.choices) do
            local current=preview_choice(hero,m.reward,card.id,card.tier)
            if not current or current.category~=card.category or current.tier~=card.tier then
                m.reward.edited=true
                return refresh_member(active,seat,m.reward,hero) and 'offer_changed' or 'no_options'
            end
        end
    end

    -- A learned spell and its first upgrade form one seat's two decisions in the
    -- same pause. Other seats keep their own offer, deadline and later rewards.
    local function offer_spell_upgrade(seat,parent,spell,hero)
        local reward={id=parent.id..'.special',batch_id=parent.batch_id,player_id=seat,seq=parent.seq,
            level=parent.level,kind='spell_upgrade',spell_id=spell,message_id=parent.message_id..'.special',
            choice_message_id=parent.choice_message_id..'.special',parent_message_id=parent.choice_message_id}
        table.insert(queues[seat],1,reward)
        world.record('SPELL_UPGRADE_QUEUED',('batch=%s player=%d parent=%s reward=%s spell=%s')
            :format(active.id,seat,parent.id,reward.id,spell)..Trace.fields(world,reward.message_id,reward.parent_message_id))
        local previous=active.members[seat]
        if refresh_member(active,seat,reward,hero) then
            active.members[seat].deadline=clock+CHOICE_TICKS
        else
            -- The acquisition stays confirmed even if a future spell has no eligible upgrade.
            active.members[seat]=previous
        end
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
                    table.insert(attune_pending[seat],{spell_id=spell,node=node,tick=world.tick()})
                    world.record('ATTUNE_THRESHOLD',('player=%d spell=%s node=%d before=%d after=%d')
                        :format(seat,spell,node,before,after))
                    eligible=true
                end
            end
        end
        return eligible
    end
    local function stage_group(id,kind,members,source,tick,reward_level,parent_message_id)
        group_serial=group_serial+1
        local plan={id=id,kind=kind,members=members,source=source,tick=tick,
            priority=priorities[kind],serial=group_serial,level=reward_level,parent_message_id=parent_message_id}
        pending_groups[#pending_groups+1]=plan
        return plan
    end
    local function earlier_group(a,b)
        if a.tick~=b.tick then return a.tick<b.tick end
        if a.priority~=b.priority then return a.priority<b.priority end
        if a.kind=='event' or a.kind=='relic' then return a.id<b.id end
        return a.serial<b.serial
    end
    local function stage_attunements()
        -- Pack the same node across seats. A seat with multiple eligible spells gets
        -- a separate reward for each, even when they hit the threshold on one tick.
        for _,node in ipairs(ATTUNE_NODES) do
            while true do
                local tick
                for seat=1,4 do
                    for _,entry in ipairs(attune_pending[seat] or {}) do
                        if entry.node==node and (not tick or entry.tick<tick) then tick=entry.tick end
                    end
                end
                if not tick then break end
                local members={}
                for seat=1,4 do
                    for i,entry in ipairs(attune_pending[seat] or {}) do
                        if entry.node==node and entry.tick==tick then members[seat]=table.remove(attune_pending[seat],i);break end
                    end
                end
                attune_serial=attune_serial+1
                stage_group(('r%d.attune%d.%d'):format(round,attune_serial,node),'attune',members,nil,tick)
            end
        end
        attune_pending={}
    end
    local function flush_rewards(through)
        if next(attune_pending) then stage_attunements() end
        table.sort(pending_groups,earlier_group)
        local groups=pending_groups
        pending_groups={}
        for _,group in ipairs(groups) do
            if through and earlier_group(through,group) then
                pending_groups[#pending_groups+1]=group
            else
                queue_batch(group)
            end
        end
        -- A previously open personal upgrade can earn a new attunement on this
        -- same frozen tick. A custom priority may place it before a waiting chest.
        for i=2,#batches do
            if earlier_group(batches[i],batches[i-1]) then
                table.sort(batches,earlier_group)
                queues={}
                for _,batch in ipairs(batches) do
                    for seat,reward in pairs(batch.rewards) do
                        if online(seat) then
                            queues[seat]=queues[seat] or {}
                            queues[seat][#queues[seat]+1]=reward
                        end
                    end
                end
                break
            end
        end
    end
    local activating=false
    local function activate()
        if activating or finished or (world.all_heroes_down and world.all_heroes_down()) then return end
        activating=true
        while not active and not finished do
            if pending_groups[1] or next(attune_pending) then flush_rewards() end
            if #batches==0 then break end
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
        activating=false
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
        if resume_after_leave and not api.paused() then
            resume_after_leave=false
            if world.on_choices_resumed then world.on_choices_resumed() end
        end
    end
    function api.choice_state(seat)
        local s={active=active~=nil,round=round,seat=seat,clock=clock,submitted=false,
            remaining_ticks=0,seconds=0,choices={},members={},waiting={}}
        if not active then return s end
        s.batch_id,s.level,s.kind,s.event,s.chest_id=active.id,active.level,active.kind,active.event,active.chest_id
        s.chest_source,s.parent_id=active.chest_source,active.parent_id
        local latest_deadline,personal_deadline=active.deadline,nil
        for id=1,4 do
            local m=active.members[id]
            if m then
                s.members[#s.members+1]={seat=id,submitted=m.selected~=nil,selected=id==seat and m.selected or nil,left=m.left==true}
                if not m.selected and not m.left then
                    s.waiting[#s.waiting+1]=id
                    latest_deadline=math.max(latest_deadline,m.deadline or active.deadline)
                end
                if id==seat and not m.left then
                    s.seq,s.reward_id,s.submitted,s.selected=m.reward.seq,m.reward.id,m.selected~=nil,m.selected
                    s.kind,s.offer_kind,s.revision=m.reward.kind,m.reward.offer_kind,m.revision
                    s.bonus_relic=m.bonus_relic
                    s.omen_count,s.omen_due,s.omen_option=m.reward.omen_count,m.reward.omen_due,m.reward.omen_option
                    if not m.selected and banish_pools[m.reward.kind] then
                        local hero=combat.hero(seat)
                        s.banishes=math.max(0,(hero.build.banish_allowance or 0)-(banishes_spent[seat] or 0))
                        if Progression.allows_reroll(m.reward.kind) then
                            s.rerolls=remaining_rerolls(seat,hero)
                        end
                        s.pins=math.max(0,(hero.build.pin_allowance or 0)-(pins_spent[seat] or 0))
                        s.pinned=m.reward.pinned and m.reward.pinned.id
                        if s.pinned and m.reward.pinned.columns then
                            s.pin_slot=m.reward.pinned.slot
                            s.pin_columns=math.max(m.reward.pinned.columns,#m.choices)
                        end
                    end
                    if not m.selected then personal_deadline=m.deadline or active.deadline end
                    s.spell_id,s.node=m.reward.spell_id,m.reward.node
                    for i,card in ipairs(m.choices) do
                        local copy={}
                        for k,v in pairs(card) do copy[k]=v end
                        if card.id==s.pinned then copy.pinned=true end
                        s.choices[i]=copy
                    end
                end
            end
        end
        s.remaining_ticks=math.max(0,(personal_deadline or latest_deadline)-clock)
        s.seconds=math.ceil(s.remaining_ticks/Build.hz)
        return s
    end
    local function request_scroll_chest(seat,reward)
        local parent=opened_chests[reward.chest_id]
        if finished or not parent then return false,'round_ended' end
        if parent.source~='natural' then return false,'extra_source' end
        if parent.extra_requested then return false,'duplicate_source' end
        if not world.request_extra_chest then return false,'unavailable' end
        parent.extra_requested=true
        local ok,reason=world.request_extra_chest({round=round,chest_id=reward.chest_id,seat=seat})
        if not ok and reason~='duplicate_source' and not parent.extra_id then parent.extra_requested=nil end
        return ok,reason
    end
    local function apply_choice(seat,kind,origin)
        local m=active.members[seat]
        if not m or m.left or m.selected or not online(seat) then return false,'not_waiting' end
        if m.applying then return false,'submitting' end
        local reward=m.reward
        if not queues[seat] or queues[seat][1]~=reward then return false,'wrong_reward' end
        local offered
        for _,card in ipairs(m.choices) do if card.id==kind then offered=card;break end end
        if not offered then return false,'invalid_option' end
        local hero=combat.hero(seat)
        local event_change=refresh_changed_event(seat,m,hero)
        if event_change then return false,event_change end
        if offered.category=='new_spell' or offered.category=='spell_level' then
            local current=combat.preview_upgrade(hero,kind,offered.tier,reward.level)
            if not current or current.category~=offered.category or current.slot~=offered.slot
                or current.before~=offered.before or current.after~=offered.after then
                if refresh_member(active,seat,reward,hero) then return false,'offer_changed' end
                return false,'no_options'
            end
        end
        local ok,change,bonus_pool,bonus_seats
        m.applying=true
        if reward.kind=='relic' then
            if not (kind=='RL_016' and reward.chest_source=='extra') and not api.is_banished(seat,'relic',kind) and not api.has_relic(seat,kind) then
                change=Relics.preview(hero.build,kind,player_count())
            end
            if change then
                hero.build.relics=hero.build.relics or {}
                hero.build.relics[kind]=true
                if kind=='RL_016' then
                    bonus_seats=player_count()
                    bonus_pool=legal_relics(hero,false,bonus_seats)
                    local draw=draw_log.begin(hero,reward,'scroll',m.revision,banished[seat])
                    for _,id in ipairs(bonus_pool) do draw:consider(id) end
                    if #bonus_pool>0 then
                        local bonus=bonus_pool[#bonus_pool==1 and 1 or draw:roll(relic_roll,'scroll_bonus',1,1,#bonus_pool,bonus_pool)]
                        hero.build.relics[bonus]=true
                        change.bonus_relic,m.bonus_relic=bonus,bonus
                    end
                    draw:finish(change.bonus_relic and {{id=change.bonus_relic}} or {},'scroll_bonus',change.bonus_relic and 'ready' or 'empty')
                end
                if kind=='RL_020' or change.bonus_relic=='RL_020' then hero.build.omen_count=0 end
                ok=true
            end
        elseif reward.kind=='attune' then ok,change=Build.attune(hero.build,reward.spell_id,reward.node,kind)
        else ok,change=combat.apply_upgrade(hero,kind,offered.tier,reward.level) end
        m.applying=nil
        if not ok then
            if reward.kind=='relic' or reward.kind=='attune' or not combat.preview_upgrade(hero,kind,offered.tier,reward.level) then
                if refresh_member(active,seat,reward,combat.hero(seat)) then return false,'offer_changed' end
                return false,'no_options'
            end
            return false,'unavailable'
        end
        m.selected=kind
        table.remove(queues[seat],1)
        receipts[seat]=receipts[seat] or {}
        receipts[seat][reward.id]={batch=active.id,option=kind}
        local previous_choice=last_choices[seat]
        last_choices[seat]=reward.choice_message_id
        world.record('CHOICE_APPLIED',('batch=%s reward=%s seq=%d player=%d option=%s origin=%s clock=%d before=%.4f after=%.4f rank=%d tier=%d delta=%g')
            :format(active.id,reward.id,reward.seq,seat,kind,origin,clock,change.before,change.after,change.after_rank,change.tier or 0,change.delta or 0)
            ..Trace.fields(world,reward.choice_message_id,reward.message_id)
            ..(previous_choice and ' previous_choice_message_id='..previous_choice or ''))
        if reward.kind=='level' and offered.category=='generic' and offered.tier==1
            and origin~='timeout' and api.has_relic(seat,'RL_015') then
            local before=hero.build.common_refine_stacks or 0
            local after=before+1
            hero.build.common_refine_stacks=after
            world.record('RELIC_COMMON_REFINE',('player=%d batch=%s reward=%s option=%s tier=%d origin=%s before=%d after=%d crit_bonus=%d')
                :format(seat,active.id,reward.id,kind,offered.tier,origin,before,after,after*Relics.cards.RL_015.crit_damage_per_common_pct))
        end
        if reward.kind=='level' and api.has_relic(seat,'RL_006') then
            local before=hero.build.saved_luck or 0
            local balance=remaining_rerolls(seat,hero)
            local redraw=reward.redraw or 0
            if origin~='timeout' and balance>0 and redraw==0 then
                local rule=Relics.cards.RL_006
                hero.build.saved_luck=math.min(rule.max_luck,before+rule.luck_per_skip)
            end
            world.record('RELIC_SAVED_LUCK',('player=%d level=%d batch=%s reward=%s origin=%s rerolls=%d redraw=%d before=%d after=%d raw_luck=%g luck=%g')
                :format(seat,reward.level,active.id,reward.id,origin,balance,redraw,before,hero.build.saved_luck or 0,
                    Build.raw_bonus(hero.build,'UG_013'),Build.effective_bonus(hero.build,'UG_013')))
        end
        if reward.kind=='relic' then
            world.record('RELIC_ACQUIRED',('player=%d batch=%s reward=%s chest=%s option=%s origin=choice')
                :format(seat,reward.batch_id,reward.id,reward.chest_id,kind))
            if bonus_pool then
                local bonus=change.bonus_relic
                world.record('RELIC_SCROLL_BONUS',('player=%d batch=%s reward=%s chest=%s option=%s eligible=%d count=%d pool=%s seats=%d')
                    :format(seat,reward.batch_id,reward.id,reward.chest_id,bonus or 'none',#bonus_pool,bonus and 1 or 0,
                        #bonus_pool>0 and table.concat(bonus_pool,',') or 'none',bonus_seats))
                if bonus then
                    world.record('RELIC_ACQUIRED',('player=%d batch=%s reward=%s chest=%s option=%s origin=scroll_bonus')
                        :format(seat,reward.batch_id,reward.id,reward.chest_id,bonus))
                end
                local reserved,reason=request_scroll_chest(seat,reward)
                world.record('RELIC_SCROLL_CHEST',('player=%d batch=%s reward=%s chest=%s accepted=%d reason=%s')
                    :format(seat,reward.batch_id,reward.id,reward.chest_id,reserved and 1 or 0,tostring(reason)))
            end
            if combat.refresh_armor_edge then combat.refresh_armor_edge(hero) end
        elseif change.category=='spell_level' then
            api.on_spell_level(seat,kind,change.before,change.after)
        elseif change.category=='new_spell' then
            offer_spell_upgrade(seat,reward,kind,hero)
        elseif reward.kind=='attune' then
            world.record('ATTUNE_APPLIED',('batch=%s reward=%s player=%d spell=%s node=%d element=%s reaction=%s')
                :format(active.id,reward.id,seat,reward.spell_id,reward.node,kind,change.reaction or 'none'))
        end
        if world.on_choice_award then world.on_choice_award(seat,kind,change) end
        changed('choice_selected')
        return true,'applied',kind
    end
    local function editable_offer(seat,request_round,batch,id,revision,action)
        if finished or (world.all_heroes_down and world.all_heroes_down()) then return nil,'round_ended' end
        if request_round~=round then return nil,'wrong_round' end
        if math.type(seat)~='integer' or seat<1 or seat>4 or not online(seat) then return nil,'offline' end
        if not active or active.id~=batch then return nil,'wrong_batch' end
        local m=active.members[seat]
        if not m or m.left or m.selected then return nil,'not_waiting' end
        if m.reward.id~=id or queues[seat][1]~=m.reward then return nil,'wrong_reward' end
        if revision~=m.revision then return nil,'stale_offer' end
        -- An unavailable redraw is read-only, even if the event's eligibility
        -- changed since the last control tick. Its normal refresh still follows.
        if action=='reroll' and not Progression.allows_reroll(m.reward.kind) then return nil,'wrong_kind' end
        local event_change=refresh_changed_event(seat,m,combat.hero(seat))
        if event_change then
            if event_change=='no_options' then close_if_ready() end
            return nil,event_change
        end
        return m
    end
    local function live_card(hero,reward,card)
        local current=preview_choice(hero,reward,card.id,card.tier)
        return current and current.category==card.category and current.tier==card.tier
    end
    function api.pin(seat,request_round,batch,id,revision,option)
        local m,reason=editable_offer(seat,request_round,batch,id,revision)
        if not m then return false,reason end
        if not banish_pools[m.reward.kind] then return false,'wrong_kind' end
        if m.reward.kind=='event' and #m.choices==1 and not m.reward.pinned then return false,'last_option' end
        local hero=combat.hero(seat)
        local balance=(hero.build.pin_allowance or 0)-(pins_spent[seat] or 0)
        for _,card in ipairs(m.choices) do
            if card.id==option and not live_card(hero,m.reward,card) then return false,'not_offered' end
        end
        local ok,why=Pin.apply(m.reward,m.choices,option,balance)
        if not ok then return false,why end
        m.revision=m.revision+1
        m.reward.edited=true
        draw_log.begin(hero,m.reward,'pin',m.revision,banished[seat]):finish(m.choices,m.reward.offer_kind)
        record_omen_offer(m.reward,m.choices,m.revision)
        pins_spent[seat]=(pins_spent[seat] or 0)+1
        world.record('CHOICE_PINNED',('batch=%s reward=%s player=%d option=%s revision=%d before=%d after=%d pool=%s slot=%d')
            :format(batch,id,seat,option,m.revision,balance,balance-1,m.reward.kind,m.reward.pinned.slot))
        return true,'pinned'
    end
    function api.banish(seat,request_round,batch,id,revision,option)
        local m,reason=editable_offer(seat,request_round,batch,id,revision)
        if not m then return false,reason end
        local reward=m.reward
        if not banish_pools[reward.kind] then return false,'wrong_kind' end
        local hero=combat.hero(seat)
        local balance=(hero.build.banish_allowance or 0)-(banishes_spent[seat] or 0)
        if balance<1 then return false,'insufficient' end
        local kept_pin
        if reward.pinned then
            local _,card=Pin.valid(reward,function(id,tier) return preview_choice(hero,reward,id,tier) end)
            kept_pin=card
            if not kept_pin then
                if refresh_member(active,seat,reward,hero) then return false,'offer_changed' end
                close_if_ready()
                return false,'no_options'
            end
        end
        local slot,other
        for i,card in ipairs(m.choices) do
            if live_card(hero,reward,card) then
                if card.id==option then slot=i else other=true end
            end
        end
        if not slot then return false,'not_offered' end
        if not other then return false,'last_option' end
        banished[seat]=banished[seat] or {}
        banished[seat][option]=true
        banishes_spent[seat]=(banishes_spent[seat] or 0)+1
        table.remove(m.choices,slot)
        table.remove(reward.options,slot)
        if reward.pinned then
            if reward.pinned.id==option then release_pin(hero,reward,'banished')
            else reward.options,m.choices=Pin.merge(reward.pinned,kept_pin,m.choices) end
        end
        ensure_omen(hero,reward,reward.options,m.choices)
        m.revision=m.revision+1
        draw_log.begin(hero,reward,'banish',m.revision,banished[seat]):finish(m.choices,reward.offer_kind)
        record_omen_offer(reward,m.choices,m.revision)
        reward.edited=true
        world.record('CHOICE_BANISHED',('batch=%s reward=%s player=%d option=%s pool=%s revision=%d before=%d after=%d options=%s')
            :format(batch,id,seat,option,reward.kind,m.revision,balance,balance-1,table.concat(reward.options,',')))
        return true,'banished'
    end
    function api.reroll(seat,request_round,batch,id,revision)
        local m,reason=editable_offer(seat,request_round,batch,id,revision,'reroll')
        if not m then return false,reason end
        local original=m.reward
        local hero=combat.hero(seat)
        local balance=remaining_rerolls(seat,hero)
        if balance<1 then return false,'insufficient' end
        local draft={kind=original.kind,id=original.id,batch_id=original.batch_id,redraw=(original.redraw or 0)+1,previous_options={},pinned=original.pinned,
            level=original.level,omen_count=original.omen_count,omen_due=original.omen_due}
        local previous={}
        for _,c in ipairs(m.choices) do
            draft.previous_options[c.id]=true
            previous[c.id]=c.tier or 0
        end
        local draw=draw_log.begin(hero,draft,'reroll',m.revision+1,banished[seat])
        local ids,cards,offer=candidates(hero,original.kind,original.level,draft,draw)
        local changed_offer=#cards>0 and #cards~=#m.choices
        for _,c in ipairs(cards) do
            if previous[c.id]~=(c.tier or 0) then changed_offer=true end
        end
        draw:finish(cards,offer,changed_offer and 'ready' or 'no_alternative')
        if not changed_offer then return false,'no_alternative' end
        original.redraw,original.previous_options=draft.redraw,draft.previous_options
        original.pinned=draft.pinned
        original.omen_option=draft.omen_option
        original.draw_eligible=draft.draw_eligible
        original.rarity_rolls,original.identity_rolls=draft.rarity_rolls,draft.identity_rolls
        original.options,original.offer_kind=ids,offer
        m.choices,m.revision=cards,m.revision+1
        record_omen_offer(original,cards,m.revision)
        rerolls_spent[seat]=(rerolls_spent[seat] or 0)+1
        world.record('CHOICE_REROLLED',('batch=%s reward=%s player=%d revision=%d before=%d after=%d options=%s')
            :format(batch,id,seat,m.revision,balance,balance-1,table.concat(ids,',')))
        return true,'rerolled'
    end
    function api.submit(seat,request_round,batch,reward,option,origin,revision)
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
        if (revision~=nil or m.reward.redraw or m.reward.edited) and revision~=m.revision then return false,'stale_offer' end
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
        if left_seats[id] then return end
        left_seats[id]=true
        local hero=combat.hero(id)
        if hero and hero.build then hero.build.omen_count,hero.build.saved_luck=nil,nil end
        attune_pending[id]=nil
        local q=queues[id]
        local m=active and active.members[id]
        queues[id]=nil
        if m and not m.left then
            resume_after_leave=true
            m.left=true
            world.record('CHOICE_LEFT',('batch=%s player=%d clock=%d'):format(active.id,id,clock))
        end
        if active and active.kind=='relic' then
            local batch,count=active,player_count()
            for seat=1,4 do
                local waiting=batch.members[seat]
                local hero=online(seat)
                if active==batch and hero and waiting and not waiting.selected and not waiting.left then
                    for _,card in ipairs(waiting.choices) do
                        if waiting.reward.pinned or not Relics.party_eligible(card.id,count) then
                            resume_after_leave=true
                            refresh_member(batch,seat,waiting.reward,hero)
                            break
                        end
                    end
                end
            end
        end
        if q or m then
            world.record('XP_REWARD_LEFT',('player=%d count=%d'):format(id,q and #q or 0))
            changed('leave')
        end
        close_if_ready()
    end
    local function poll_departures()
        for id=1,4 do
            if queues[id] and not online(id) then
                local hero=combat.hero(id)
                if hero and hero.round==round and not hero.departed and hero.player then
                    -- Retire the combatant for this round, even if the native leave event arrives later.
                    combat.leave_seat(id,'offline_status')
                end
                api.leave_seat(id)
            end
        end
    end
    function api.control_step()
        if finished then return end
        clock=clock+1
        local poll_started_with_batch=active~=nil
        poll_departures()
        local released_by_leave=poll_started_with_batch and not api.paused()
        if active then
            for seat=1,4 do
                local m=active.members[seat]
                if m and m.reward.kind=='event' and not m.left and not m.selected then
                    refresh_changed_event(seat,m,combat.hero(seat))
                    m=active.members[seat]
                end
                if m and m.reward.kind~='event' and not m.left and not m.selected and (m.reward.pinned or m.reward.omen_option) then
                    local hero=online(seat)
                    if hero then
                        local reward=m.reward
                        local expired_pin=reward.pinned and not Pin.valid(reward,function(id,tier)
                            return preview_choice(hero,reward,id,tier)
                        end)
                        local expired_omen=reward.omen_option and not combat.preview_upgrade(hero,reward.omen_option,4,reward.level)
                        if expired_pin or expired_omen then
                            if expired_pin then
                                if reward.kind=='relic' then release_pin(hero,reward,'ineligible')
                                else Pin.clear(reward) end
                            end
                            reward.edited=true
                            refresh_member(active,seat,reward,hero)
                            m=active.members[seat]
                        end
                    end
                end
                if m and not m.left and not m.selected and clock>=(m.deadline or active.deadline) then
                    local _,reason=apply_choice(seat,m.choices[1].id,'timeout')
                    if reason=='offer_changed' then apply_choice(seat,active.members[seat].choices[1].id,'timeout') end
                end
            end
            close_if_ready()
        end
        return released_by_leave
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
    function api.on_enemy_death(actor,x,y,death_message_id)
        if finished then return nil,'round_ended' end
        if type(actor)~='table' or actor.team~='enemy' or actor.round~=round or not actor.death_recorded
            or not math.tointeger(actor.id) or not math.tointeger(actor.life) then return nil,'not_current_death' end
        local life_key=('e%d.l%d'):format(actor.id,actor.life)
        local id=('r%d.'):format(round)..life_key
        if dropped_lives[life_key] or actor.xp_orb_id==id then return nil,'already_dropped' end
        local amount=D.enemy_xp[actor.kind]
        if not amount then return nil,'unknown_enemy' end
        local ox,oy=drop_position(actor,x,y)
        if not ox then
            world.record('XP_ORB_INVALID',('source=%d kind=%s death_x=%.2f death_y=%.2f reason=no_legal_point')
                :format(actor.id,actor.kind,x,y))
            return nil,'no_legal_point'
        end
        serial=serial+1
        local orb={id=id,round=round,serial=serial,source=actor.id,kind=actor.kind,x=ox,y=oy,
            amount=amount,created=world.tick(),life_key=life_key,message_id='drop.'..life_key,
            parent_message_id=death_message_id or actor.death_message_id}
        dropped_lives[life_key]=true
        actor.xp_orb_id=id
        indexed[id]=orb
        ground(orb)
        world.record('XP_ORB_DROP',('id=%s source=%d kind=%s x=%.2f y=%.2f death_x=%.2f death_y=%.2f amount=%d offset=%.2f')
            :format(id,actor.id,actor.kind,ox,oy,x,y,amount,math.sqrt((ox-x)^2+(oy-y)^2))
            ..Trace.fields(world,orb.message_id,orb.parent_message_id))
        if world.on_orb_spawn then world.on_orb_spawn(copy_orb(orb)) end
        if potions then potions.drop(actor,orb) end
        return copy_orb(orb)
    end
    queue_batch=function(plan)
        local batch,kind,members=plan.id,plan.kind,plan.members
        local group={id=batch,kind=kind,level=plan.level or level,rewards={},members={},
            tick=plan.tick,priority=plan.priority,serial=plan.serial}
        if kind=='event' then group.event=plan.source
        elseif kind=='relic' then
            local chest=opened_chests[plan.source]
            group.chest_id,group.chest_source,group.parent_id=plan.source,chest.source,chest.parent_id
        end
        for seat=1,4 do
            local hero=online(seat)
            local entry=members and members[seat]
            if hero and (not members or entry) then
                local seq=(sequences[seat] or 0)+1
                local spell,node=entry and entry.spell_id,entry and entry.node
                local key=('p%d.q%d'):format(seat,seq)
                local reward={id=('r%d.p%d.q%d'):format(round,seat,seq),player_id=seat,seq=seq,level=group.level,
                    batch_id=batch,kind=kind,spell_id=spell,node=node,chest_id=group.chest_id,
                    chest_source=group.chest_source,parent_id=group.parent_id,
                    message_id='reward.'..key,choice_message_id='choice.'..key,parent_message_id=plan.parent_message_id}
                if kind=='level' and api.has_relic(seat,'RL_020') then
                    local count=(hero.build.omen_count or 0)+1
                    hero.build.omen_count=count
                    reward.omen_count=count
                    reward.omen_due=count%Relics.cards.RL_020.guaranteed_legendary_every_levels==0
                    world.record('RELIC_OMEN_LEVEL',('player=%d level=%d count=%d due=%d raw_luck=%g luck=%g batch=%s reward=%s')
                        :format(seat,group.level,count,reward.omen_due and 1 or 0,Build.raw_bonus(hero.build,'UG_013'),
                            Build.effective_bonus(hero.build,'UG_013'),batch,reward.id))
                end
                local draw=draw_log.begin(hero,reward,'queue',0,banished[seat])
                local ids,cards,offer_kind=candidates(hero,kind,group.level,reward,draw)
                reward.options,reward.offer_kind=ids,offer_kind
                draw:finish(cards,offer_kind,#ids>0 and 'ready' or 'empty')
                queues[seat]=queues[seat] or {}
                queues[seat][#queues[seat]+1]=reward
                sequences[seat]=seq
                group.rewards[seat]=reward
                local receipt=('player=%d seq=%d batch=%s level=%d reward=%s'):format(seat,seq,batch,group.level,reward.id)
                    ..Trace.fields(world,reward.message_id,reward.parent_message_id)
                if kind=='attune' then world.record('ATTUNE_QUEUED',receipt..(' spell=%s node=%d'):format(spell,node))
                elseif kind=='level' then world.record('XP_REWARD_QUEUED',receipt)
                elseif kind=='relic' then world.record('RELIC_REWARD_QUEUED',receipt..' chest='..group.chest_id)
                else world.record(event_receipts[group.event],receipt) end
            end
        end
        if choices_enabled and next(group.rewards) then batches[#batches+1]=group end
    end
    local function grant_level(xp_message_id)
        level=level+1
        local batch=('r%d.level%d'):format(round,level)
        local message_id='level.'..level
        world.record('XP_LEVEL',('batch=%s level=%d xp=%d threshold=%d'):format(batch,level,xp,threshold(level))
            ..Trace.fields(world,message_id,xp_message_id))
        -- Publish earned XP rewards before a same-tick terminal outcome, as
        -- required by settlement receipts. Opening still waits for arbitration.
        local plan=stage_group(batch,'level',nil,nil,world.tick(),level,message_id)
        flush_rewards(plan)
        for seat=1,4 do
            local hero=online(seat)
            if hero and hero.build then
                Relics.on_level(hero,level,world.record)
                if combat.refresh_armor_edge then combat.refresh_armor_edge(hero) end
            end
        end
    end
    function api.on_event_success(fact)
        local event=type(fact)=='table' and fact.event
        if finished or not event_receipts[event] or earned_events[event]
            or fact.round~=round or fact.tick~=world.tick() then return false end
        earned_events[event]=true
        stage_group(('r%d.%s'):format(round,event),'event',nil,event,fact.tick,nil,fact.message_id)
        for seat=1,4 do
            local hero=online(seat)
            if hero and hero.build then
                Relics.on_objective(hero)
                if world.on_quest_event then
                    local receipt=('%s.r%d.%s'):format(world.run,round,event)
                    world.on_quest_event(seat,receipt,{'objective_completed',event})
                end
                if hero.build.relics and hero.build.relics.RL_012 and world.on_echo_healing_change then
                    world.on_echo_healing_change(seat)
                end
                if combat.refresh_armor_edge then combat.refresh_armor_edge(hero) end
            end
        end
        return true
    end
    function api.on_chest_open(fact)
        if finished or (world.all_heroes_down and world.all_heroes_down()) then return false,'round_ended' end
        if type(fact)~='table' or type(fact.id)~='string' or #fact.id>80 or not fact.id:match('^[%w_.%-]+$') then return false,'invalid_chest' end
        if fact.round~=round then return false,'wrong_round' end
        if opened_chests[fact.id] then return false,'duplicate_chest' end
        if fact.tick~=world.tick() then return false,'stale_chest' end
        if not choices_enabled or (world.round_ended and world.round_ended()) then return false,'unavailable' end
        local source=fact.source or 'natural'
        if source~='natural' and source~='extra' then return false,'invalid_source' end
        if source=='extra' then
            local parent=opened_chests[fact.parent_id]
            if not parent or parent.source~='natural' or not parent.extra_requested then return false,'invalid_parent' end
            if parent.extra_id then return false,'duplicate_source' end
            parent.extra_id=fact.id
        elseif fact.parent_id~=nil then return false,'invalid_parent' end
        opened_chests[fact.id]={source=source,parent_id=fact.parent_id}
        local batch=('r%d.chest.%s'):format(round,fact.id)
        stage_group(batch,'relic',nil,fact.id,fact.tick,nil,fact.message_id)
        world.record('RELIC_CHEST_QUEUED',('batch=%s chest=%s opener=%s source=%s parent=%s')
            :format(batch,fact.id,tostring(fact.opener or '-'),source,fact.parent_id or 'none'))
        return true,'queued'
    end
    function api.on_seal_success(fact)
        return type(fact)=='table' and fact.event=='EV_002' and api.on_event_success(fact)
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
        local pickup_message_id='pickup.'..orb.life_key
        world.record('XP_PICKUP',('id=%s player=%d contenders=%s count=%d amount=%d x=%.3f y=%.3f'):format(
            orb.id,entry.winner,table.concat(entry.seats,','),#entry.seats,orb.amount,orb.x,orb.y)
            ..Trace.fields(world,pickup_message_id,orb.message_id))
        local owner=combat.hero(entry.winner)
        local peril_bp=0
        if not left_seats[entry.winner] then
            if owner.build.relics and owner.build.relics.RL_013 then
                local living=combat.alive(owner)
                local hp=living and owner.unit:get_hp() or 0
                local maximum=living and owner.unit:get_attr('最大生命') or 0
                peril_bp=Relics.peril_xp_basis_points(hp,maximum)
                world.record('RELIC_PERIL_XP',('shard=%s player=%d living=%d before=%.6f max=%.6f bonus_bp=%d')
                    :format(orb.id,entry.winner,living and 1 or 0,hp,maximum,peril_bp))
            end
            local healed=Relics.on_shard_pickup(owner,orb.id,world.record)
            if healed>0 and combat.health_changed then combat.health_changed(owner) end
            if healed>0 and world.on_shard_heal then world.on_shard_heal(entry.winner,healed,orb.id) end
        end
        local bonus=Build.bonus(owner.build,'UG_012')
        local credit=xp_remainder_bp+orb.amount*(10000+bonus*100+peril_bp)
        local gained=credit//10000
        xp_remainder_bp=credit%10000
        xp,total=xp+gained,total+gained
        -- Keep the credit receipt ahead of its rewards. Its public level/xp retain
        -- their post-credit meaning, including a pickup that crosses several levels.
        local final_level,remainder=level,xp
        local due
        local cost=threshold(final_level)
        while remainder>=cost do
            remainder=remainder-cost
            final_level=final_level+1
            due=due or {}
            due[#due+1]=remainder
            cost=threshold(final_level)
        end
        local xp_message_id='xp.'..orb.life_key
        local previous_xp=last_xp_message
        last_xp_message=xp_message_id
        world.record('XP_TEAM',('id=%s player=%d gained=%d level=%d xp=%d threshold=%d total=%d base=%d bonus_percent=%g remainder=%d card_percent=%g peril_bp=%d remainder_bp=%d')
            :format(orb.id,entry.winner,gained,final_level,remainder,cost,total,orb.amount,bonus+peril_bp/100,
                xp_remainder_bp//100,bonus,peril_bp,xp_remainder_bp)..Trace.fields(world,xp_message_id,pickup_message_id)
            ..(previous_xp and ' previous_xp_message_id='..previous_xp or ''))
        if due then
            for _,remaining in ipairs(due) do
                xp=remaining
                grant_level(xp_message_id)
            end
        end
        if world.on_orb_remove then
            local receipt=copy_orb(orb)
            receipt.base_amount,receipt.amount,receipt.value=orb.amount,gained,gained
            receipt.pickup_message_id,receipt.xp_message_id=pickup_message_id,xp_message_id
            world.on_orb_remove(receipt,'pickup',entry.winner,api.state())
        end
        changed('pickup')
        return true,'picked'
    end
    local function pickup_units(hero)
        return PICKUP_UNITS*(100+Build.effective_bonus(hero.build,'UG_011'))//100
    end
    local function consider(entry,id,gx,gy,radius)
        local dx,dy=entry.orb.gx-gx,entry.orb.gy-gy
        local d=dx*dx+dy*dy
        if d>radius*radius then return end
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
        entry.start_x,entry.start_y=orb.x,orb.y
        -- Bend to alternate sides of the initial approach, keeping the arc small for nearby drops.
        local side=orb.serial%2==0 and 1 or -1
        entry.normal_x,entry.normal_y=-(y-orb.y)*side,(x-orb.x)*side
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
        entry.remaining=entry.remaining-1
        local t=1-entry.remaining/D.flight_ticks
        local travel=t*t*(3-2*t)
        -- The bow peaks early and its tangent straightens on approach to the live collector.
        local bend=1.2*travel*(1-travel)^2
        orb.x=entry.start_x+(x-entry.start_x)*travel+entry.normal_x*bend
        orb.y=entry.start_y+(y-entry.start_y)*travel+entry.normal_y*bend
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
            local hero=online(id)
            local unit=pick_unit(hero)
            if unit then
                local p=unit:get_point()
                consider(entry,id,grid_units(p:get_x()),grid_units(p:get_y()),pickup_units(hero))
            end
        end
        if not entry.winner then return false,'out_of_range' end
        if entry.winner~=seat then return false,'another_collector' end
        local ok,why=attract(entry)
        activate()
        return ok,why
    end
    function api.activate_pending()
        -- The battle loop calls this after XP, objectives, chest contacts and terminal outcomes.
        activate()
    end
    local function scan_ground(ordered)
        local touched={}
        for id=1,4 do
            local hero=online(id)
            local unit=pick_unit(hero)
            if unit then
                local pos=unit:get_point()
                local gx,gy=grid_units(pos:get_x()),grid_units(pos:get_y())
                local radius=pickup_units(hero)
                for cx=(gx-radius)//PICKUP_UNITS,(gx+radius)//PICKUP_UNITS do
                    for cy=(gy-radius)//PICKUP_UNITS,(gy+radius)//PICKUP_UNITS do
                        local bucket=buckets[cell_key(cx,cy)]
                        if bucket then
                            for key,orb in pairs(bucket) do
                                if orb.created<world.tick() then
                                    local entry=touched[key]
                                    if not entry then
                                        entry={orb=orb,seats={}}
                                        touched[key]=entry
                                        ordered[#ordered+1]=entry
                                    end
                                    consider(entry,id,gx,gy,radius)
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
        poll_departures()
        if potions then potions.step() end
        if not next(indexed) then return end
        local ordered={}
        for _,entry in pairs(flying) do ordered[#ordered+1]=entry end
        if world.tick()%D.scan_ticks==0 and next(buckets) then scan_ground(ordered) end
        table.sort(ordered,function(a,b) return a.orb.serial<b.orb.serial end)
        for _,entry in ipairs(ordered) do
            if entry.orb.flight then advance(entry)
            elseif entry.winner then attract(entry) end
        end
        if defer_choices then return api.paused() end
        activate()
    end
    function api.clear_drops(reason)
        if potions then potions.clear(reason) end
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
        for seat=1,4 do
            local hero=combat.hero(seat)
            if hero and hero.build then hero.build.omen_count,hero.build.saved_luck=nil,nil end
        end
        queues,batches,active,attune_pending={},{},nil,{}
        pending_groups={}
        changed('round_ended')
    end
    function api.reset()
        if potions then potions.clear('reset') end
        if next(indexed) then api.clear_drops('reset') end
        for seat=1,4 do
            local hero=combat.hero(seat)
            if hero and hero.build then
                if hero.build.potion_max_bonus then require('mifa_potions').clear_bonus(hero) end
                Relics.reset(hero.build)
                if combat.refresh_armor_edge then combat.refresh_armor_edge(hero) end
            end
        end
        finished=false
        pace_players=nil
        local previous=round
        round,level,xp,total,serial=world.round(),1,0,0,0
        draw_log.seq=0
        xp_remainder_bp=0
        indexed,buckets,flying,queues,sequences={},{},{},{},{}
        dropped_lives,last_choices={},{}
        last_xp_message=nil
        left_seats,resume_after_leave={},false
        rerolls_spent={}
        banished,banishes_spent,pins_spent={},{},{}
        batches,receipts,active,clock={},{},nil,0
        earned_events,opened_chests={},{}
        pending_groups,group_serial={},0
        attune_pending,attune_issued,attune_serial={},{},0
        world.record('XP_RESET',('previous=%d level=1 xp=0 threshold=%d pickup_radius=%d'):format(previous,threshold(1),D.pickup_radius))
        changed('reset')
    end
    return api
end

return Progression
