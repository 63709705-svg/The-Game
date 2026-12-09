local room=assert(loadfile('playtest_assets/test_companion_armor_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Relics=require 'mifa_relics'
local ITEM,OMEN,SCROLL='RL_006','RL_020','RL_016'

-- Exercise the ordinary release catalog, all three acquisition paths and receipt replay.
for _,seats in ipairs({1,2}) do
    for _,source in ipairs({'natural','scroll_bonus','extra'}) do
        local f,c,h,g,natural,extra,pick=room(seats,true)
        local wishes={[seats]=source=='natural' and ITEM or SCROLL}
        if seats==2 then wishes[1]='RL_014' end
        natural('parent',wishes)
        f.roll='low'
        if source=='scroll_bonus' then f:choose_bonus(seats,ITEM) end
        for seat=1,seats do pick(seat,wishes[seat]) end
        if source=='extra' then
            assert(not g.has_relic(seats,ITEM))
            extra('parent',seats,ITEM)
            for seat=1,seats do if seat==seats then pick(seat,ITEM) else pick(seat,nil,ITEM) end end
        end
        assert(g.has_relic(seats,ITEM) and c.spell_stats(h[seats]).saved_luck==0)
        local count=0
        for _,event in ipairs(f:records('RELIC_ACQUIRED')) do
            if event.option==ITEM then
                count=count+1
                assert(event.player==tostring(seats) and event.origin==(source=='scroll_bonus' and source or 'choice'))
            end
        end
        assert(count==1 and #f:records('RELIC_SAVED_LUCK')==0)
        if seats==2 then assert(not g.has_relic(1,ITEM)) end
    end
end
print('PASS full release catalog: solo and pair owners receive RL_006 exactly once by natural box, renewal bonus or extra box; acquisition starts at zero')

local f,c,h,g,natural,_,pick=room(2,true)
for _,hero in ipairs(h) do c.select_role(hero.id,'CH_001');hero.build.reroll_allowance=2 end
local owner,peer=h[1].build,h[2].build
local serial=0
local function advance()
    assert(not g.paused())
    local old=g.state()
    local n=math.ceil((old.threshold-old.xp)/6)
    for _=1,n do
        serial=serial+1
        assert(g.on_enemy_death({id=100+serial,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},0,0))
    end
    for _=1,9 do f.t=f.t+1;g.step(true) end
    g.activate_pending()
    assert(g.state().level==old.level+1)
    assert(g.choice_state(1).kind=='level')
    return g.choice_state(1)
end
local function choose(seat,s,id)
    if not id then
        for _,card in ipairs(s.choices) do
            if card.category~='new_spell' and card.id~='UG_013' and card.id~='UG_012' then id=card.id;break end
        end
    end
    id=id or s.choices[1].id
    assert(g.submit(seat,s.round,s.batch_id,s.reward_id,id,'ui',s.revision))
    return id
end
local function finish()
    local guard=0
    while g.paused() do
        guard=guard+1;assert(guard<=8)
        g.activate_pending()
        for seat=1,2 do
            local s=g.choice_state(seat)
            if s.reward_id and not s.submitted then choose(seat,s) end
        end
    end
end
local function stats(stacks,raw,effective)
    assert((owner.saved_luck or 0)==stacks and c.spell_stats(h[1]).saved_luck==stacks)
    assert(Build.raw_bonus(owner,'UG_013')==raw and Build.effective_bonus(owner,'UG_013')==effective)
    assert(not peer.saved_luck and Build.effective_bonus(peer,'UG_013')==2)
end
local function reroll(s)
    return g.reroll(1,s.round,s.batch_id,s.reward_id,s.revision)
end
local function repeated(seat,s,id)
    local ok,why=g.submit(seat,s.round,s.batch_id,s.reward_id,id,'ui',s.revision)
    assert(ok and why=='already_submitted')
end
advance();finish();stats(0,2,2)
natural('ordinary',{ITEM,'RL_014'})
local chest=pick(1,ITEM);pick(2,'RL_014');repeated(1,chest,ITEM)
g.on_event_success{event='EV_002',round=f.r,tick=f.t};g.activate_pending();finish()
assert(#f:records('RELIC_SAVED_LUCK')==0)
local level3=advance()
local new
for _,card in ipairs(level3.choices) do if card.category=='new_spell' then new=card.id;break end end
assert(new)
choose(1,level3,new);repeated(1,level3,new)
assert(g.choice_state(1).kind=='spell_upgrade')
finish();stats(1,3,3)
assert(#f:records('RELIC_SAVED_LUCK')==1)
local s=advance()
local first=s.choices[1]
assert(first.luck==3 and g.choice_state(2).choices[1].luck==2)
local original=choose(1,s)
repeated(1,s,original);choose(2,g.choice_state(2));finish();stats(2,4,4)
assert(#f:records('RELIC_SAVED_LUCK')==2)
print('PASS pre-acquisition level, chest, event and spell follow-up grant zero; ordinary new-spell parent grants once; new live offer carries owner luck 3 and peer luck 2; replay while waiting and after close does not grant')

-- The first debit leaves one charge. A repeated successful request cannot add luck;
-- a later reward with one charge can, even after pinning that very reward.
s=advance()
assert(reroll(s))
local redrawn=g.choice_state(1)
assert(redrawn.rerolls==1 and redrawn.reward_id==s.reward_id)
local ok,why=reroll(s)
assert(not ok and why=='stale_offer')
ok,why=g.submit(1,s.round,s.batch_id,s.reward_id,s.choices[1].id,'ui',s.revision)
assert(not ok and why=='stale_offer')
choose(1,redrawn);finish();stats(2,4,4)
local receipt=f:records('RELIC_SAVED_LUCK')[3]
assert(receipt.redraw=='1' and receipt.rerolls=='1' and receipt.before=='2' and receipt.after=='2')
owner.pin_allowance=1
s=advance()
assert(g.pin(1,s.round,s.batch_id,s.reward_id,s.revision,s.choices[1].id))
choose(1,g.choice_state(1));finish();stats(3,5,5)

-- Timeouts auto-select while preserving a charge; only an explicit accepted choice earns luck.
s=advance()
choose(2,g.choice_state(2))
for _=1,s.remaining_ticks do g.control_step() end
finish();stats(3,5,5)
local rec=f:records('RELIC_SAVED_LUCK');assert(rec[#rec].origin=='timeout' and rec[#rec].after=='3')
natural('omen',{OMEN,'RL_004'})
pick(1,OMEN);pick(2,'RL_004')
stats(3,5,0)
for expected=4,11 do
    s=advance()
    for _,card in ipairs(s.choices) do if card.luck then assert(card.luck==0) end end
    choose(1,s);finish()
    local actual=math.min(expected,Relics.cards.RL_006.max_luck)
    stats(actual,2+actual,0)
end
local all=f:records('RELIC_SAVED_LUCK')
assert(all[#all].before=='10' and all[#all].after=='10' and all[#all].raw_luck=='12' and all[#all].luck=='0')
print('PASS debit with 1 charge left, stale/repeated requests, next unrerolled pinned reward, automatic timeout and cap; under RL_020 stored 3->10, raw 5->12, effective 0 on live card rolls; peer unaffected')

-- Spend the final charge on the next even (generic) draw, then explicitly pick
-- on a fresh zero-charge normal reward and check its own ledger reason.
s=advance()
if s.level%2~=0 then choose(1,s);finish();s=advance() end
assert(reroll(s));finish()
s=advance();assert(s.rerolls==0)
ok,why=reroll(s);assert(not ok and why=='insufficient')
choose(1,s);finish()
local records=f:records('RELIC_SAVED_LUCK');local last=records[#records]
assert(last.redraw=='0' and last.rerolls=='0' and last.before=='10' and last.after=='10')
stats(10,12,0)
g.finish_round();assert(not owner.saved_luck);f.r=f.r+1;g.reset()
assert(not owner.saved_luck and not owner.relics and not g.has_relic(1,ITEM))
ok,why=g.submit(1,s.round,s.batch_id,s.reward_id,s.choices[1].id,'ui',s.revision);assert(not ok and why=='wrong_round')
print('PASS final reroll, zero-charge fresh level, failed action, old-round receipt rejection, and round cleanup')

-- Standalone zero-balance owner starts below the cap; a failed redraw cannot
-- earn an increment, and cannot be mistaken for debit of an available charge.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local single=fixture(true)
local zero=single:hero(1,0,0);single.c.select_role(1,'CH_001')
local one=require('mifa_progression').new(single.world,single.c,{general_options={'UG_006'}})
zero.build.relics={[ITEM]=true}
for lv=2,4 do
    zero.build.reroll_allowance=lv==2 and 0 or 1
    local st=one.state()
    for i=1,math.ceil((st.threshold-st.xp)/6) do
        assert(one.on_enemy_death({id=lv*100+i,kind='EN_005',team='enemy',round=single.r,life=1,death_recorded=true},0,0))
    end
    for _=1,9 do single.t=single.t+1;one.step(true) end
    one.activate_pending()
    local offer=one.choice_state(1)
    if lv~=3 then
        local success,result=one.reroll(1,offer.round,offer.batch_id,offer.reward_id,offer.revision)
        assert(not success and result==(lv==2 and 'insufficient' or 'no_alternative'))
    end
    while one.paused() do
        offer=one.choice_state(1)
        local choice=offer.choices[1].id
        assert(one.submit(1,offer.round,offer.batch_id,offer.reward_id,choice,'ui',offer.revision))
    end
    assert((zero.build.saved_luck or 0)==lv-2)
end
one.leave_seat(1);assert(not zero.build.saved_luck)
print('PASS fresh zero-charge level earns 0; unchanged single-candidate redraw consumes nothing and its following direct pick earns 1; departing seat loses saved luck')
