local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Common=require 'mifa_common_upgrades'
local Relics=require 'mifa_relics'
local Progression=require 'mifa_progression'
local ITEM='RL_020'
-- Frozen hands for the nine-entry reference, including the exact scroll RNG indices.
local reference={'RL_004','RL_005','RL_014','RL_016','RL_017','RL_018','RL_019','RL_020','RL_021'}
local catalog=table.concat(reference,',')
for _,id in ipairs(reference) do assert(Relics.cards[id]) end

local function room(seats)
    local f=fixture(true)
    local heroes={}
    for seat=1,seats do
        local hero=f:hero(seat,seat==1 and -100 or 1300,0)
        f.c.select_role(seat,'CH_001')
        heroes[seat]=hero
    end
    -- A regular draw of 709 is first tier for zero luck, second at the role's +2.
    local g=Progression.new(f.world,f.c,{relic_pool=reference,card_roll=function(low,high)return high==999 and (f.card_face or 709) or 0 end,
        relic_roll=function(low,high)return f.relic_draw and f.relic_draw(low,high) or (f.last and high or low) end})
    f.world.request_extra_chest=function()return true,'reserved' end
    local serial=0
    local function gain(to)
        local start=g.state()
        local needed=-start.xp
        for lv=start.level,to-1 do needed=needed+10+(lv-1)*5 end
        local n=math.ceil(needed/6)
        assert(n>0 and not g.paused())
        -- EN_005 gives six XP. All these real orbs arrive together before any panel opens.
        for _=1,n do
            serial=serial+1
            assert(g.on_enemy_death({id=100+serial,team='enemy',kind='EN_005',life=1,round=f.r,death_recorded=true},0,0))
        end
        for _=1,9 do f.t=f.t+1;g.step(true) end
        assert(#g.orbs()==0 and g.state().level==to)
        g.activate_pending()
    end
    local function chest(id,parent)
        assert(g.on_chest_open{round=f.r,tick=f.t,id=id,source=parent and 'extra' or 'natural',parent_id=parent,opener=1})
        g.activate_pending()
    end
    return f,heroes,g,gain,chest
end
local function pick(g,seat,s,id)
    return g.submit(seat,s.round,s.batch_id,s.reward_id,id or s.choices[1].id,'ui',s.revision)
end
local function edit(g,op,s,id) return g[op](1,s.round,s.batch_id,s.reward_id,s.revision,id) end
local function denied(expected,ok,why) assert(not ok and why==expected,('expected %s got %s'):format(expected,tostring(why))) end
local function drain(g,seats,inspect)
    local passes=0
    while g.paused() do
        passes=passes+1;assert(passes<200)
        g.activate_pending()
        for seat=1,seats do
            local s=g.choice_state(seat)
            if s.reward_id and not s.submitted then
                local option=inspect and inspect(seat,s)
                if option~=false then assert(pick(g,seat,s,option)) end
            end
        end
    end
end
local function by_id(s,id) for slot,c in ipairs(s.choices) do if c.id==id then return c,slot end end end
local function signature(s)
    local out={}
    for i,c in ipairs(s.choices) do out[i]=c.id..'/'..(c.tier or 0) end
    return table.concat(out,',')
end
local function guarantee(g,hero,s)
    assert(s.omen_due and s.omen_count%5==0 and s.omen_option)
    local seen,found={}
    for _,c in ipairs(s.choices) do
        assert(not seen[c.id]);seen[c.id]=true
        if c.omen_guaranteed then
            assert(not found and c.id==s.omen_option and c.category=='generic' and c.tier==4 and c.id~='UG_005')
            assert(not g.is_banished(hero.id,'level',c.id) and c.delta==Common.cards[c.id].values[4])
            found=c
        end
    end
    return assert(found)
end

local f,h,g,gain,chest=room(2)
local owner,peer=h[1],h[2]
owner.build.pin_allowance,owner.build.reroll_allowance,owner.build.banish_allowance=2,3,3
assert(f.c.apply_upgrade(owner,'UG_013',1) and Build.raw_bonus(owner.build,'UG_013')==4)
gain(3);drain(g,2,function(_,s)
    if s.kind=='level' then
        for _,card in ipairs(s.choices) do if card.category~='new_spell' then return card.id end end
    end
end)
assert(#f:records('RELIC_OMEN_LEVEL')==0)
chest('natural')
assert(f:records('RELIC_POOL')[1].pool==catalog)
local paid=g.choice_state(1)
assert(pick(g,1,paid,ITEM) and pick(g,2,g.choice_state(2),'RL_019'))
local ok,why=pick(g,1,paid,ITEM);assert(ok and why=='already_submitted')
assert(Build.effective_bonus(owner.build,'UG_013')==0 and Build.raw_bonus(owner.build,'UG_013')==4)
assert(Build.effective_bonus(peer.build,'UG_013')==2 and not g.has_relic(2,ITEM))
for _=1,3 do assert(f.c.apply_upgrade(owner,'UG_013',4)) end
assert(Build.raw_bonus(owner.build,'UG_013')==28 and not f.c.preview_upgrade(owner,'UG_013',4))
assert(Build.effective_bonus(owner.build,'UG_013')==0)
local neg=Build.new()
neg.common_bonuses={UG_013=-7};neg.relics={[ITEM]=true}
assert(Build.effective_bonus(neg,'UG_013')==-7)
print('PASS live natural chest, no retroactive guarantee; personal luck with role/stack retains raw 4->28, effective 0, natural soft cap preserved, negative value remains negative, peer +2')

g.on_event_success{event='EV_002',round=f.r,tick=f.t};g.activate_pending();drain(g,2)
assert(#f:records('RELIC_OMEN_LEVEL')==0)
gain(8)
local earned=f:records('RELIC_OMEN_LEVEL')
assert(#earned==5)
for i,row in ipairs(earned) do
    assert(tonumber(row.count)==i and tonumber(row.level)==3+i and row.player=='1'
        and tonumber(row.raw_luck)==28 and tonumber(row.luck)==0 and tonumber(row.due)==(i==5 and 1 or 0))
end
local edited,child_count=false,0
drain(g,2,function(seat,s)
    if s.kind~='level' then
        child_count=child_count+1
        assert(not s.omen_due and not s.omen_option)
        return
    end
    if seat==2 then
        assert(not s.omen_due and not s.omen_option)
        return
    end
    assert(s.omen_count==s.level-3)
    if s.level<8 then
        assert(not s.omen_due and not s.omen_option)
        for _,card in ipairs(s.choices) do if card.category=='new_spell' then return card.id end end
        return
    end
    local due=guarantee(g,owner,s)
    local fixed,slot
    for i,c in ipairs(s.choices) do if c.id~=due.id then fixed,slot=c,i;break end end
    assert(fixed and edit(g,'pin',s,fixed.id))
    local pinned=g.choice_state(1)
    local ally_view=g.choice_state(2)
    assert(edit(g,'reroll',pinned))
    local rerolled=g.choice_state(1)
    local hold=rerolled.choices[slot]
    assert(hold.id==fixed.id and hold.tier==fixed.tier and hold.pinned and rerolled.rerolls==pinned.rerolls-1)
    due=guarantee(g,owner,rerolled)
    denied('stale_offer',pick(g,1,s,s.omen_option))
    assert(edit(g,'banish',rerolled,due.id))
    local changed=g.choice_state(1)
    local replacement=guarantee(g,owner,changed)
    assert(replacement.id~=due.id and not by_id(changed,due.id) and by_id(changed,fixed.id).pinned)
    assert(signature(ally_view)==signature(g.choice_state(2)) and g.choice_state(2).revision==ally_view.revision)
    local before=owner.build[replacement.id] or 0
    assert(pick(g,1,changed,replacement.id))
    ok,why=pick(g,1,changed,replacement.id);assert(ok and why=='already_submitted')
    assert(owner.build[replacement.id]==before+1 and #f:records('RELIC_OMEN_LEVEL')==5)
    edited=true
    return false
end)
assert(edited)
print('PASS five personal levels queued on one simulation tick after level 3; cadence frozen per reward. Event does not count. Pin protected, redraw still offers tier 4, banished guarantee replaced when legal, one award despite repeated receipt, peer hand unchanged')

gain(14)
local seen_due=0
drain(g,2,function(seat,s)
    if seat==1 and s.kind=='spell_upgrade' then
        child_count=child_count+1
        assert(not s.omen_count and not s.omen_due and not s.omen_option)
    end
    if seat==1 and s.kind=='level' then
        if s.level==13 then
            seen_due=seen_due+1
            local fixed=guarantee(g,owner,s)
            local new_spell=false
            for _,card in ipairs(s.choices) do if card.category=='new_spell' then new_spell=true end end
            assert(new_spell,'level thirteen should preserve its newly opened third slot')
            assert(edit(g,'pin',s,fixed.id))
            local p=g.choice_state(1)
            local rollover,reason=edit(g,'reroll',p)
            if not rollover then assert(reason=='no_alternative') end
            local latest=g.choice_state(1)
            assert(guarantee(g,owner,latest).id==fixed.id and by_id(latest,fixed.id).pinned)
            local optional
            for _,card in ipairs(latest.choices) do if card.category=='new_spell' then optional=card.id end end
            assert(optional and pick(g,1,latest,optional))
            return false
        end
        assert(not s.omen_due and not s.omen_option)
    end
end)
assert(seen_due==1 and child_count>0 and #f:records('RELIC_OMEN_LEVEL')==11)
g.finish_round();f.r=f.r+1;g.reset();f.c.clear('reset')
local fresh=f:hero(1,-100,0)
f.c.select_role(1,'CH_001')
assert(Build.effective_bonus(fresh.build,'UG_013')==2 and not g.has_relic(1,ITEM))
denied('wrong_round',pick(g,1,paid,ITEM))
print('PASS second guarantee at local count 10 survives pinning/redraw on a spell opportunity; count 11 ordinary; new round restores role luck, inventory and prior reward is stale')

f,h,g,gain,chest=room(1)
owner=h[1]
owner.build.banish_allowance,owner.build.reroll_allowance=20,100
f.card_face=975 -- Allows tiers on all 13 regular types, including UG_007.
chest('restrictions')
assert(pick(g,1,g.choice_state(1),ITEM))
local banned={}
local target_total=0
for _,id in ipairs(Common.rotation) do if Common.cards[id].values[4] then target_total=target_total+1 end end
local paid_bans,level=0,1
while paid_bans<target_total do
    level=level+1;assert(level<40)
    gain(level)
    local edits=0
    while g.paused() and edits<12 do
        edits=edits+1
        local s=g.choice_state(1)
        if s.kind~='level' then break end
        local option
        for _,c in ipairs(s.choices) do if c.tier and Common.cards[c.id].values[4] then option=c.id;break end end
        if option and #s.choices>1 then
            assert(not banned[option] and edit(g,'banish',s,option))
            banned[option]=true;paid_bans=paid_bans+1
        elseif not edit(g,'reroll',s) then break end
    end
    drain(g,1)
end
assert(paid_bans==12 and #f:records('CHOICE_BANISHED')==12 and not g.is_banished(1,'level','UG_005'))
local next_due=1+5*(1+math.floor((level-1)/5))
gain(next_due)
local skipped
drain(g,1,function(_,s)
    if s.kind=='level' and s.level==next_due then
        assert(s.omen_due and not s.omen_option and #s.choices>0)
        for _,c in ipairs(s.choices) do
            assert(not c.omen_guaranteed and not banned[c.id] and c.tier~=4)
        end
        skipped=true
    end
end)
assert(skipped)
gain(next_due+1)
assert(not g.choice_state(1).omen_due and not g.choice_state(1).omen_option)
drain(g,1)
print(('PASS all %d tier-4-capable common IDs banished using production actions; UG_005 supports no tier 4. Count %d returns only remaining eligible ordinary/spell picks, never an invented tier, next level gets no deferred payout'):format(paid_bans,next_due-1))

-- Fill the real four slots, leaving one improvable spell alongside the last ordinary card.
for _,id in ipairs({'SP_003','SP_007','SP_013','SP_006','SP_005','SP_008'}) do
    if #owner.build.slots<Build.slot_limit and Build.spell_level(owner.build,id)==0 then assert(f.c.apply_upgrade(owner,id)) end
end
assert(#owner.build.slots==Build.slot_limit)
for slot,id in ipairs(owner.build.slots) do
    if slot~=1 then
        while Build.spell_level(owner.build,id)<Build.max_spell_level do assert(f.c.apply_upgrade(owner,id)) end
    end
end
for _=1,12 do
    if g.is_banished(1,'level','UG_005') then break end
    gain(g.state().level+1)
    drain(g,1,function(_,s)
        if s.kind=='level' and #s.choices>1 and by_id(s,'UG_005') then
            assert(edit(g,'banish',s,'UG_005'))
            return false
        end
        if by_id(s,'UG_005') then return 'UG_005' end
    end)
end
assert(g.is_banished(1,'level','UG_005'))
for _,id in ipairs(owner.build.slots) do
    while Build.spell_level(owner.build,id)<Build.max_spell_level do assert(f.c.apply_upgrade(owner,id)) end
end
local empty_at=1+5*(1+math.floor((g.state().level-1)/5))
gain(empty_at)
drain(g,1)
assert(#g.queue(1)==0 and not g.paused())
local last=f:records('RELIC_OMEN_LEVEL')
assert(last[#last].level==tostring(empty_at) and last[#last].due=='1')
local rejected=false
for _,r in ipairs(f:records('CHOICE_UNAVAILABLE')) do if r.batch=='r1.level'..empty_at and r.player=='1' then rejected=true end end
assert(rejected)
print('PASS exhausted owner after 13 real bans and four max-level spells: due level consumes only its ordinal, no payout, no frozen queue')

for _,path in ipairs({'scroll_bonus','extra'}) do
    f,h,g,gain,chest=room(1)
    local starting_level=path=='scroll_bonus' and 2 or 4
    gain(starting_level);drain(g,1)
    assert(f.c.apply_upgrade(h[1],'UG_013',1))
    local build=h[1].build
    assert(Build.raw_bonus(build,'UG_013')==4 and Build.effective_bonus(build,'UG_013')==4
        and not g.has_relic(1,ITEM) and #f:records('RELIC_OMEN_LEVEL')==0)
    f.relic_draw=function(low,high)return high==4 and 2 or low end
    chest('parent')
    assert(f:records('RELIC_POOL')[1].pool=='RL_004,RL_005,RL_014,RL_016,RL_018,RL_019,RL_020')
    f.relic_draw=nil;f.last=path=='scroll_bonus'
    local receipt=g.choice_state(1)
    assert(pick(g,1,receipt,'RL_016'))
    local extra_receipt
    if path=='extra' then
        assert(not g.has_relic(1,ITEM) and Build.effective_bonus(build,'UG_013')==4 and not build.omen_count)
        chest('child','parent')
        extra_receipt=g.choice_state(1)
        assert(extra_receipt.chest_source=='extra' and extra_receipt.parent_id=='parent' and pick(g,1,extra_receipt,ITEM))
    end
    local awards={}
    for _,row in ipairs(f:records('RELIC_ACQUIRED')) do if row.option==ITEM then awards[#awards+1]=row end end
    local check_receipt=extra_receipt or receipt
    assert(#awards==1 and awards[1].origin==(extra_receipt and 'choice' or 'scroll_bonus')
        and awards[1].reward==check_receipt.reward_id and awards[1].chest==(extra_receipt and 'child' or 'parent'))
    assert(g.has_relic(1,ITEM) and build.omen_count==0 and Build.raw_bonus(build,'UG_013')==4 and Build.effective_bonus(build,'UG_013')==0)
    gain(starting_level+1)
    local next_offer=g.choice_state(1)
    assert(next_offer.omen_count==1 and not next_offer.omen_due and not next_offer.omen_option)
    drain(g,1)
    local accepted,reason=pick(g,1,receipt,'RL_016')
    assert(accepted and reason=='already_submitted')
    if extra_receipt then
        accepted,reason=pick(g,1,extra_receipt,ITEM);assert(accepted and reason=='already_submitted')
    end
    local levels=f:records('RELIC_OMEN_LEVEL')
    assert(build.omen_count==1 and #levels==1 and levels[1].count=='1' and levels[1].level==tostring(starting_level+1)
        and levels[1].raw_luck=='4' and levels[1].luck=='0' and levels[1].due=='0')
    g.leave_seat(1)
    assert(not build.omen_count)
    print(('PASS %s acquired at L%d from chest=%s receipt=%s origin=%s; luck raw/effective 4/4->4/0, count 0->1 at L%d, original receipts cannot reset it, leave cleared it')
        :format(path,starting_level,awards[1].chest,awards[1].reward,awards[1].origin,starting_level+1))
end
