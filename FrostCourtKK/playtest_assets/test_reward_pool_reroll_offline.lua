-- Exercise requested redraws through the map's personal reward queue.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression=require 'mifa_progression'
local Build=require 'mifa_spell_build'
local f=fixture(false)
local owner,peer=f:hero(1),f:hero(2,-1400,0)
for _,h in ipairs({owner,peer}) do
    h.build.reroll_allowance=1
    h.build.banish_allowance=1
    h.build.pin_allowance=2
end
local allow_imprints=true
local g=Progression.new(f.world,f.c,{
    general_options={'UG_006','UG_007','UG_008','UG_004','UG_013'},
    unlocked_imprint=function(seat)return seat~=1 or allow_imprints end,
    relic_pool={'RL_004','RL_005','RL_014','RL_016','RL_018'},
    relic_roll=function(low)return low end,
})
f.world.request_extra_chest=function()return true,'reserved' end
local function snapshot(s)
    local parts={s.reward_id or '-',s.revision or 0,s.remaining_ticks,s.pinned or '-',
        s.pin_slot or 0,s.pin_columns or 0,s.banishes or '-',s.pins or '-',s.rerolls or '-'}
    for _,c in ipairs(s.choices) do
        parts[#parts+1]=table.concat({c.id,c.tier or '-',c.before or '-',c.after or '-'},':')
    end
    return table.concat(parts,'/')
end
local function edit(action,s,option)
    return g[action](s.seat,s.round,s.batch_id,s.reward_id,s.revision,option)
end
local function choose(s,option)
    return g.submit(s.seat,s.round,s.batch_id,s.reward_id,option or s.choices[1].id,'ui',s.revision)
end
local function deny(reason,ok,actual)
    assert(not ok and actual==reason,('expected %s, received %s'):format(reason,tostring(actual)))
end
local function disabled(s,kind)
    assert(s.kind==kind and s.rerolls==nil)
    local before=snapshot(s)
    for _=1,2 do deny('wrong_kind',edit('reroll',s)) end
    assert(snapshot(g.choice_state(s.seat))==before)
end
local serial=0
local function earn(level)
    while g.state().level<level do
        serial=serial+1
        local orb=assert(g.on_enemy_death({id=serial,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},0,0))
        f.t=f.t+1;assert(g.try_pickup(orb.id,1))
        while #g.orbs()>0 do f.t=f.t+1;g.step(true) end
    end
    g.activate_pending()
end

g.on_event_success{event='EV_002',round=f.r,tick=f.t}
g.activate_pending()
local event=g.choice_state(1)
local other=g.choice_state(2)
assert(event.offer_kind=='imprint' and edit('pin',event,event.choices[2].id))
deny('stale_offer',edit('reroll',event))
event=g.choice_state(1)
allow_imprints=false
disabled(event,'event')
assert(g.choice_state(1).pinned and snapshot(g.choice_state(2))==snapshot(other))
g.control_step()
local fallback=g.choice_state(1)
assert(not fallback.pinned and fallback.offer_kind=='generic' and fallback.revision==event.revision+1)
disabled(fallback,'event')
deny('stale_offer',choose(event))
assert(choose(fallback) and choose(g.choice_state(2)))
print('PASS task imprints and common fallback: duplicate redraw requests preserved the original hand even after same-tick loss of eligibility; the control tick released the pin and refreshed only its owner.')

assert(g.on_chest_open{round=f.r,tick=f.t,id='parent'})
g.activate_pending()
local chest=g.choice_state(1)
disabled(chest,'relic')
assert(choose(chest,'RL_016'))
deny('not_waiting',edit('reroll',chest))
assert(choose(chest,'RL_016') and #f:records('RELIC_SCROLL_BONUS')==1)
assert(choose(g.choice_state(2)))
assert(g.on_chest_open{round=f.r,tick=f.t,id='child',source='extra',parent_id='parent'})
g.activate_pending()
local child=g.choice_state(1)
assert(child.chest_source=='extra')
disabled(child,'relic')
assert(choose(child) and choose(g.choice_state(2)))
print('PASS natural chest, automatic scroll grant and extra chest: no redraw, one bonus, independent child reward and both copies of the request rejected.')

earn(2)
local a,b=g.choice_state(1),g.choice_state(2)
assert(a.rerolls==1 and b.rerolls==1)
local blocked,fixed=a.choices[1].id,a.choices[3]
assert(edit('pin',a,fixed.id))
assert(edit('banish',g.choice_state(1),blocked))
local two=g.choice_state(1)
assert(#two.choices==2 and two.choices[2].pinned and two.pin_slot==3 and two.pin_columns==3)
assert(edit('reroll',two))
local drawn=g.choice_state(1)
assert(drawn.rerolls==0 and drawn.revision==two.revision+1 and drawn.remaining_ticks==a.remaining_ticks)
assert(#drawn.choices==3 and drawn.choices[3].pinned and drawn.choices[3].id==fixed.id and drawn.choices[3].tier==fixed.tier)
local seen={}
for _,card in ipairs(drawn.choices) do
    assert(card.id~=blocked and not seen[card.id])
    seen[card.id]=true
end
deny('stale_offer',edit('reroll',two))
deny('insufficient',edit('reroll',drawn))
assert(snapshot(g.choice_state(1))==snapshot(drawn) and snapshot(g.choice_state(2))==snapshot(b))
assert(choose(drawn,fixed.id) and choose(b))
print(('PASS ordinary level: slot 3 %s (tier %d) survived shrink and redraw; %s filtered, personal count 1->0 exactly once, old and unfunded requests kept both hands.'):format(fixed.id,fixed.tier,blocked))

while Build.spell_level(peer.build,'SP_003')<6 do assert(Build.apply(peer.build,'SP_003')) end
earn(3)
a,b=g.choice_state(1),g.choice_state(2)
assert(edit('pin',b,'SP_007'))
b=g.choice_state(2)
assert(Build.apply(peer.build,'SP_007',nil,3))
deny('offer_changed',edit('banish',b,'SP_003'))
local refreshed=g.choice_state(2)
assert(not refreshed.pinned and refreshed.pins==b.pins and refreshed.banishes==b.banishes and refreshed.rerolls==b.rerolls)
deny('stale_offer',edit('banish',b,'SP_003'))
b=refreshed
print('PASS pre-tick new-spell acquisition invalidated the old fixed category; the pending banish only refreshed the hand and spent no allowance.')
assert(choose(a,'SP_007'))
local follow=g.choice_state(1)
disabled(follow,'spell_upgrade')
assert(choose(follow) and choose(b,'SP_003'))
local attune=g.choice_state(2)
disabled(attune,'attune')
assert(choose(attune) and not g.paused())
assert(#f:records('CHOICE_REROLLED')==1 and #f:records('ATTUNE_APPLIED')==1)
print('PASS learned-spell follow-up and attunement: fixed sets remained selectable after repeated redraw attempts, and only the ordinary level logged a paid redraw.')
