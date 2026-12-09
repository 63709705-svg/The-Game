-- Exercise the same queue, card actions, control ticks and upgrade ledger as the map.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local f=fixture(false)
local heroes={f:hero(1),f:hero(2),f:hero(3)}
local locked={}
local notices={}
f.world.on_choice_unavailable=function(seat,reason,kind)
    notices[#notices+1]={seat=seat,reason=reason,kind=kind}
end
local g=require('mifa_progression').new(f.world,f.c,{
    general_options={'UG_004','UG_013'},
    unlocked_imprint=function(seat,id)return not (locked[seat] and locked[seat][id]) end,
})
for _,hero in ipairs(heroes) do hero.build.pin_allowance=2;hero.build.banish_allowance=1 end
local function event(id)
    g.on_event_success({event=id,round=f.r,tick=f.t})
    g.activate_pending()
end
local function act(action,seat,s,id)
    return g[action](seat,s.round,s.batch_id,s.reward_id,s.revision,id)
end
local function pick(seat,s,id)
    return g.submit(seat,s.round,s.batch_id,s.reward_id,id or s.choices[1].id,'ui',s.revision)
end
local function deny(reason,ok,status)assert(not ok and status==reason,tostring(status)..' expected '..reason) end
local function cap(hero,id)
    while Build.apply(hero.build,id) do end
end
local function checkhand(s,ids)
    assert(#s.choices==#ids)
    for i,id in ipairs(ids) do assert(s.choices[i].id==id,s.choices[i].id..' expected '..id) end
end
event('EV_001')
local a,b,c=g.choice_state(1),g.choice_state(2),g.choice_state(3)
checkhand(a,{'AU_007','AU_008','AU_009'})
local deadline=a.clock+a.remaining_ticks
assert(act('pin',1,a,'AU_009'))
deny('stale_offer',act('pin',1,a,'AU_009'))
local s=g.choice_state(1)
deny('already_pinned',act('pin',1,s,'AU_009'))
deny('wrong_kind',act('reroll',1,s))
assert(s.pins==1 and s.pinned=='AU_009' and s.pin_slot==3 and s.pin_columns==3)
assert(act('banish',1,s,'AU_007'))
s=g.choice_state(1);checkhand(s,{'AU_008','AU_009'})
assert(s.pins==1 and s.pin_slot==3 and s.pin_columns==3)
cap(heroes[1],'AU_008')
g.control_step()
s=g.choice_state(1);checkhand(s,{'AU_009'})
assert(s.pin_slot==3 and s.pin_columns==3 and s.clock+s.remaining_ticks==deadline)
assert(g.choice_state(2).revision==b.revision and g.choice_state(3).pins==c.pins)
print('PASS EV_001 P1 fixed slot 3 across 3->2->1, one spend, old click and latest replay rejected; P2/P3 revisions and balance unchanged.')

-- Revoke the final imprint between control ticks, then send the old choice while it is still visible.
locked[1]={AU_009=true}
deny('offer_changed',pick(1,s,'AU_009'))
assert((heroes[1].build.AU_009 or 0)==0)
local fallback=g.choice_state(1)
checkhand(fallback,{'UG_004','UG_013'})
assert(fallback.offer_kind=='generic' and not fallback.pinned and fallback.pins==1)
deny('stale_offer',pick(1,s,'AU_009'))
assert(act('pin',1,fallback,'UG_013'))
cap(heroes[1],'UG_013')
g.control_step()
s=g.choice_state(1);checkhand(s,{'UG_004'})
assert(not s.pinned and s.pins==0 and s.clock+s.remaining_ticks==deadline)
deny('last_option',act('pin',1,s,'UG_004'))
cap(heroes[1],'UG_004')
deny('no_options',pick(1,s,'UG_004'))
assert(g.choice_state(1).reward_id==nil and #g.queue(1)==0 and g.paused())
assert(#notices==1 and notices[1].seat==1 and notices[1].kind=='event')
assert(#f:records('CHOICE_APPLIED')==0 and #f:records('CHOICE_PIN_RELEASED')==2)
print('PASS same-tick locked imprint rejected; general fallback can be pinned, soft cap releases it, double-empty removes only P1 with one notice and zero grants.')

-- Losing one imprint keeps other imprints ahead of any possible common fallback.
assert(act('pin',2,b,'AU_008'))
s=g.choice_state(2)
cap(heroes[2],'AU_008')
deny('offer_changed',act('banish',2,s,'AU_007'))
s=g.choice_state(2);checkhand(s,{'AU_007','AU_009'})
assert(s.offer_kind=='imprint' and s.pins==1 and not s.pinned and s.banishes==1)
assert(act('banish',2,s,'AU_007'))
s=g.choice_state(2);checkhand(s,{'AU_009'})
deny('last_option',act('pin',2,s,'AU_009'))
assert(g.choice_state(2).pins==1)
assert(pick(2,s,'AU_009') and pick(3,c,'AU_007'))
assert(not g.paused())
print('PASS capped pin refreshed to other legal imprints before common fallback, singleton cannot spend a spare pin, teammates awarded once.')

event('EV_002')
assert(not g.choice_state(1).reward_id and g.choice_state(2).pins==1 and not g.choice_state(2).pinned)
assert(pick(2,g.choice_state(2)) and pick(3,g.choice_state(3)) and not g.paused())
for _,hero in ipairs(heroes) do
    for _,id in ipairs(Build.imprints) do cap(hero,id) end
    cap(hero,'UG_013');cap(hero,'UG_004')
end
event('EV_004')
assert(not g.paused() and #f:records('CHOICE_PINNED')==3 and #f:records('CHOICE_APPLIED')==4)
for i=1,3 do assert(#g.queue(i)==0) end
assert(#notices==5)
print('PASS EV_002 starts without a parent pin; EV_004 all seats empty, no award, no stuck pause or repeated empty notice.')

-- A pinned fallback keeps its printed tier through a refresh. If the priority
-- pool is restored before the next refresh, the same event offers imprints again.
local single=fixture(false)
local solo=single:hero(1)
solo.build.pin_allowance=2
local allow_imprints=false
local ledger=require('mifa_progression').new(single.world,single.c,{
    general_options={'UG_004','UG_013','UG_006'},
    unlocked_imprint=function()return allow_imprints end,
})
local function open(id)
    ledger.on_event_success({event=id,round=single.r,tick=single.t})
    ledger.activate_pending()
    return ledger.choice_state(1)
end
local function pin(s,option)
    return ledger.pin(1,s.round,s.batch_id,s.reward_id,s.revision,option)
end
local initial=open('EV_001')
local printed=initial.choices[3].tier
assert(pin(initial,'UG_006'))
cap(solo,'UG_004')
ledger.control_step()
s=ledger.choice_state(1)
checkhand(s,{'UG_013','UG_006'})
assert(s.offer_kind=='generic' and s.pin_slot==3 and s.pin_columns==3 and s.choices[2].tier==printed)
allow_imprints=true
cap(solo,'UG_013')
ledger.control_step()
s=ledger.choice_state(1)
assert(s.offer_kind=='imprint' and not s.pinned and s.pins==1)
assert(single:records('CHOICE_PIN_RELEASED')[1].reason=='pool_changed')
assert(pin(s,s.choices[2].id))
s=ledger.choice_state(1)
local option=s.pinned
local function submit()
    return ledger.submit(1,s.round,s.batch_id,s.reward_id,option,'ui',s.revision)
end
assert(submit())
local ok,status=submit()
assert(ok and status=='already_submitted' and solo.build[option]==1 and #single:records('CHOICE_APPLIED')==1)
print('PASS fallback maintained original third slot and tier through shrink; restored priority pool released the fallback, and the subsequently chosen pinned imprint was awarded exactly once.')
