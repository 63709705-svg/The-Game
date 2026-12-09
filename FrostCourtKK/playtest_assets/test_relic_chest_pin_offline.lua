-- Physical relic offers use the same per-run allowance as ordinary level pins.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression=require 'mifa_progression'
local party='RL_017'
local scroll='RL_016'

local function room(count,pool)
    local f=fixture(false)
    local heroes={}
    for seat=1,count do
        local hero=f:hero(seat,150*seat,0)
        hero.build.pin_allowance=2
        hero.build.banish_allowance=2
        heroes[seat]=hero
    end
    local g=Progression.new(f.world,f.c,{relic_pool=pool,relic_roll=function(low)return low end})
    f.world.request_extra_chest=function()return true,'reserved' end
    local function open(id,parent)
        assert(g.on_chest_open{round=f.r,tick=f.t,id=id,source=parent and 'extra' or 'natural',parent_id=parent})
        g.activate_pending()
    end
    return g,open,heroes,f
end
local function edit(g,name,s,option)
    return g[name](s.seat,s.round,s.batch_id,s.reward_id,s.revision,option)
end
local function choose(g,s,id)
    return g.submit(s.seat,s.round,s.batch_id,s.reward_id,id,'ui',s.revision)
end
local function rejected(why,ok,reason)
    assert(ok==false and reason==why,('%s / %s'):format(why,tostring(reason)))
end
local function is_fixed(s,id,slot,columns)
    assert(s.pinned==id and s.pin_slot==slot and s.pin_columns==columns and s.choices[math.min(#s.choices,slot)].id==id)
    local seen={}
    for _,card in ipairs(s.choices) do
        assert(not seen[card.id] and (card.pinned==true)==(id==card.id))
        seen[card.id]=true
    end
end

-- Keep a third-slot relic selectable as the only remaining card. The bonus
-- goes straight into the inventory and does not inherit or debit the pin.
local g,open,heroes,f=room(1,{'RL_004','RL_005','RL_014','RL_018',scroll})
open('parent')
local s=g.choice_state(1)
local before=s
assert(s.choices[3].id==scroll and s.pins==2 and s.rerolls==nil)
assert(edit(g,'pin',s,scroll))
s=g.choice_state(1)
rejected('stale_offer',edit(g,'pin',before,scroll))
rejected('already_pinned',edit(g,'pin',s,scroll))
rejected('wrong_kind',edit(g,'reroll',s))
assert(s.pins==1 and #f:records('CHOICE_PINNED')==1)
for n=2,1,-1 do
    assert(edit(g,'banish',s,s.choices[1].id))
    s=g.choice_state(1)
    assert(#s.choices==n and s.pins==1)
    is_fixed(s,scroll,3,3)
end
assert(choose(g,s,scroll) and choose(g,s,scroll))
assert(#f:records('RELIC_SCROLL_BONUS')==1 and g.has_relic(1,'RL_004'))
open('child','parent')
s=g.choice_state(1)
assert(s.chest_source=='extra' and not s.pinned and s.pins==1 and s.rerolls==nil)
assert(not g.has_relic(1,s.choices[1].id) and edit(g,'pin',s,s.choices[1].id))
s=g.choice_state(1)
assert(s.pins==0 and #f:records('CHOICE_PINNED')==2)
assert(choose(g,s,s.choices[1].id))
print('PASS natural + extra: pin slot 3 remains at physical slot 3 with 2 then 1 card; duplicate and free reroll refused, one scroll bonus, independent child with exactly 1 pin left.')

-- A three-to-two departure leaves the multiplayer pin legal. A two-to-one
-- departure refreshes the same offer and releases the party-only card.
g,open,heroes,f=room(3,{'RL_005','RL_014','RL_004',party,'RL_018'})
open('team')
local a,b=g.choice_state(1),g.choice_state(2)
local deadline=a.remaining_ticks
assert(a.choices[2].id==party and b.choices[3].id=='RL_018')
assert(edit(g,'pin',a,party))
s=g.choice_state(2)
assert(not s.pinned and s.pins==2 and s.revision==b.revision)
assert(edit(g,'pin',b,'RL_018'))
g.leave_seat(3)
a,b=g.choice_state(1),g.choice_state(2)
is_fixed(a,party,2,3);is_fixed(b,'RL_018',3,3)
assert(a.remaining_ticks==deadline and b.remaining_ticks==deadline and a.pins==1 and b.pins==1)
g.leave_seat(2)
s=g.choice_state(1)
assert(s.reward_id==a.reward_id and s.revision>a.revision and not s.pinned and s.pins==1)
rejected('stale_offer',choose(g,a,party))
for _,card in ipairs(s.choices) do assert(card.id~=party) end
assert(choose(g,s,s.choices[1].id))
assert(#f:records('CHOICE_PIN_RELEASED')==1)
print('PASS three independent hands: both personal pins survive 3->2 refresh; 2->1 removes only the ineligible pin, leaves its spent balance, rejects old revision, and completes the batch.')

-- Ownership can change before the control tick. A second edit must not use
-- the now-illegal pin or charge either action while refreshing the hand.
g,open,heroes,f=room(1,{'RL_005','RL_014','RL_004'})
open('race')
s=g.choice_state(1)
assert(edit(g,'pin',s,'RL_014'));s=g.choice_state(1)
heroes[1].build.relics={RL_014=true}
rejected('offer_changed',edit(g,'banish',s,'RL_004'))
s=g.choice_state(1)
assert(not s.pinned and s.pins==1 and s.banishes==2 and #s.choices==2 and #f:records('CHOICE_PIN_RELEASED')==1)
assert(edit(g,'pin',s,'RL_004'));s=g.choice_state(1)
assert(edit(g,'banish',s,'RL_004'));s=g.choice_state(1)
assert(not s.pinned and #s.choices==1 and s.choices[1].id=='RL_005' and s.pins==0)
assert(choose(g,s,'RL_005'))
print('PASS same-frame ownership change and banish of pinned candidate: both release cleanly; no refunded pin, no duplicate charge, no stale grant.')
