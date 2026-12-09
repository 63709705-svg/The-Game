local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Progression=require 'mifa_progression'

local function room(config,quota,expanded)
    local f=fixture(expanded)
    local h={f:hero(1),f:hero(2,-1600,0)}
    h[1].build.banish_allowance=quota or 1
    local settings=config or {}
    settings.card_roll=function() return 0 end
    local g=Progression.new(f.world,f.c,settings)
    local serial=0
    local function level(to)
        while g.state().level<to do
            serial=serial+1
            local drop=assert(g.on_enemy_death({id=100+serial,team='enemy',round=f.r,kind='EN_005',life=1,death_recorded=true},0,0))
            f.t=f.t+1;assert(g.try_pickup(drop.id,1))
            while #g.orbs()>0 do f.t=f.t+1;g.step(true) end
        end
        g.activate_pending()
    end
    local function event(id)
        g.on_event_success({event=id,round=f.r,tick=f.t})
        g.activate_pending()
    end
    return f,h,g,level,event
end
local function has(s,id)
    for _,card in ipairs(s.choices) do if card.id==id then return card end end
end
local function signature(s)
    local values={}
    for _,c in ipairs(s.choices) do values[#values+1]=c.id..':'..(c.tier or 0)..':'..c.before..':'..c.after end
    return table.concat(values,',')
end
local function act(g,action,seat,s,option)
    return g[action](seat,s.round,s.batch_id,s.reward_id,s.revision,option)
end
local function pick(g,seat,s,id)
    return g.submit(seat,s.round,s.batch_id,s.reward_id,id or s.choices[1].id,'ui',s.revision)
end
local function denied(expected,ok,reason)
    assert(not ok and expected==reason,('expected %s, got %s'):format(expected,tostring(reason)))
end
local function cap_imprints(build)
    for _,id in ipairs(Build.imprints) do while Build.apply(build,id) do end end
end

-- The real level path plus an event fallback using the same three general IDs.
local f,h,g,level,event=room({general_options=Build.order},2)
h[1].build.pin_allowance=1
level(2)
local a,b=g.choice_state(1),g.choice_state(2)
assert(a.banishes==2 and b.banishes==0)
denied('wrong_reward',act(g,'banish',2,a,'UG_006'))
denied('insufficient',act(g,'banish',2,b,'UG_006'))
denied('not_offered',act(g,'banish',1,a,'AU_007'))
assert(act(g,'pin',1,a,'UG_007'))
a=g.choice_state(1)
assert(a.pinned=='UG_007' and act(g,'banish',1,a,'UG_007'))
local s=g.choice_state(1)
assert(not s.pinned and s.pins==0 and s.banishes==1 and #s.choices==2 and not has(s,'UG_007'))
assert(s.revision==a.revision+1 and s.remaining_ticks==a.remaining_ticks and s.choices[1].id==a.choices[1].id)
assert(s.choices[1].tier==a.choices[1].tier and s.choices[1].after==a.choices[1].after)
denied('stale_offer',act(g,'banish',1,a,'UG_007'))
denied('stale_offer',pick(g,1,a,'UG_008'))
denied('stale_offer',g.submit(1,s.round,s.batch_id,s.reward_id,'UG_008','ui'))
denied('invalid_option',pick(g,1,s,'UG_007'))
assert(signature(g.choice_state(2))==signature(b) and g.choice_state(2).revision==b.revision)
assert(g.is_banished(1,'level','UG_007') and g.is_banished(1,'event','UG_007') and g.is_banished(1,'relic','UG_007'))
assert(not g.is_banished(2,'level','UG_007') and not g.is_banished(1,'attune','UG_007') and not g.is_banished(1,'spell_upgrade','UG_007'))
assert(pick(g,1,s,'UG_006') and pick(g,2,b,'UG_008'))
for _,hero in ipairs(h) do cap_imprints(hero.build) end
event('EV_001')
a,b=g.choice_state(1),g.choice_state(2)
assert(a.kind=='event' and a.offer_kind=='generic' and not has(a,'UG_007') and has(b,'UG_007'))
assert(act(g,'banish',1,a,'UG_006'))
s=g.choice_state(1);assert(#s.choices==1 and s.choices[1].id=='UG_008' and s.banishes==0)
assert(pick(g,1,s) and pick(g,2,b))
print('PASS personal ID list, foreign/empty/stale requests, basic banishment 3->2 without refill, clears pin, event general fallback, relic query contract only')

-- Event imprints are filtered again on opening every queued event.
local ef,eh,eg,el,ev=room({},2)
ev('EV_001');ev('EV_002')
a,b=eg.choice_state(1),eg.choice_state(2)
assert(a.offer_kind=='imprint' and has(a,'AU_007') and #a.choices>=2)
assert(act(eg,'banish',1,a,'AU_007'))
s=eg.choice_state(1);assert(s.banishes==1 and not has(s,'AU_007'))
if #s.choices==1 then denied('last_option',act(eg,'banish',1,s,s.choices[1].id)) end
assert(eg.choice_state(1).banishes==1 and pick(eg,1,s) and pick(eg,2,b,'AU_008'))
a,b=eg.choice_state(1),eg.choice_state(2)
assert(a.event=='EV_002' and not has(a,'AU_007') and has(b,'AU_007'))
assert(pick(eg,1,a) and pick(eg,2,b))
ef.r=ef.r+1;for _,hero in ipairs(eh) do hero.round=ef.r end
eg.reset();ev('EV_002')
a=eg.choice_state(1)
assert(a.banishes==2 and has(a,'AU_007') and not eg.is_banished(1,'event','AU_007'))
print('PASS imprint ban across successive events, last-card refusal keeps remaining use, same event after new round offers ID again')

-- When a later queued upgrade loses its last legal option to the soft cap,
-- the banned survivor must not return. The peer and the next batch still run.
local z,heroes,zg,zlevel,zevent=room({general_options={'UG_006','UG_013'},legacy_choices=true},2)
local empty={}
z.world.on_choice_unavailable=function(seat,reason) empty[#empty+1]={seat,reason} end
zlevel(2)
a,b=zg.choice_state(1),zg.choice_state(2)
assert(act(zg,'banish',1,a,'UG_006'))
s=zg.choice_state(1)
denied('last_option',act(zg,'banish',1,s,'UG_013'))
assert(s.banishes==1 and pick(zg,1,s,'UG_013') and pick(zg,2,b,'UG_006'))
while Build.apply(heroes[1].build,'UG_013') do end
zlevel(3)
assert(zg.choice_state(1).active and not zg.choice_state(1).reward_id and #zg.queue(1)==0 and #zg.queue(2)==1)
assert(#empty==1 and empty[1][1]==1 and empty[1][2]=='filtered_empty')
zevent('EV_002')
assert(pick(zg,2,zg.choice_state(2)))
assert(zg.choice_state(1).event=='EV_002' and pick(zg,1,zg.choice_state(1)) and pick(zg,2,zg.choice_state(2)))
assert(not zg.paused() and #z:records('CHOICE_UNAVAILABLE')==1 and #z:records('CHOICE_BANISHED')==1)
print('PASS filtered-empty plus soft cap: only the affected seat advances, empty notice once, no compensation minted, queued event and team simulation resume')

-- Check the expanded roster, including milestone reservation and late rotations.
local ff,hh,fg,fl=room({pace='tuned'},1,true)
local watched='SP_006'
local saw_peer=false
for n=2,25 do
    fl(n)
    a,b=fg.choice_state(1),fg.choice_state(2)
    if n==3 then
        assert(has(a,watched) and act(fg,'banish',1,a,watched))
        a=fg.choice_state(1)
    end
    if n>=3 then assert(not has(a,watched));saw_peer=saw_peer or has(b,watched)~=nil end
    for seat=1,2 do
        local current=fg.choice_state(seat)
        while current.reward_id and not current.submitted and current.batch_id==a.batch_id do
            local selection=current.choices[1]
            for _,card in ipairs(current.choices) do
                if card.category=='new_spell' then selection=card;break end
            end
            assert(pick(fg,seat,current,selection.id))
            current=fg.choice_state(seat)
        end
    end
    while fg.paused() do
        local batch=fg.choice_state(1).batch_id
        for seat=1,2 do
            local current=fg.choice_state(seat)
            if current.batch_id==batch and current.reward_id and not current.submitted then assert(pick(fg,seat,current)) end
        end
    end
end
assert(saw_peer and Build.spell_level(hh[1].build,watched)==0)
print('PASS expanded levels 3-25 including slot milestones, late spell pools and personal ownership')

-- The removed card is first in the redraw pool unless the owner's ban list is applied again.
do
    local _,players,ledger,earn=room({general_options={'UG_006','UG_007','UG_008','UG_005'}})
    players[1].build.reroll_allowance=1
    earn(2)
    local initial=ledger.choice_state(1)
    local peer=signature(ledger.choice_state(2))
    assert(has(initial,'UG_006') and not has(initial,'UG_005'))
    assert(act(ledger,'banish',1,initial,'UG_006'))
    local remaining=ledger.choice_state(1)
    assert(#remaining.choices==2 and remaining.rerolls==1)
    assert(act(ledger,'reroll',1,remaining))
    local refreshed=ledger.choice_state(1)
    assert(#refreshed.choices==3 and has(refreshed,'UG_005') and not has(refreshed,'UG_006'))
    assert(refreshed.banishes==0 and refreshed.rerolls==0 and signature(ledger.choice_state(2))==peer)
    assert(pick(ledger,1,refreshed,'UG_005') and pick(ledger,2,ledger.choice_state(2),'UG_006'))
    assert(not ledger.paused())
    print('PASS same-batch paid reroll excludes the banished ID; peer can still choose it')
end
