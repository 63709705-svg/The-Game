-- Snapshot audit for the current build. Repeat via run_lua54.py --external.
local room=assert(loadfile('playtest_assets/test_companion_armor_offline.lua'))('fixtures_only')
local f,combat,h,g,open,extra,pick=room(2,true)
for _,hero in ipairs(h) do
    hero.build.pin_allowance=1
    hero.build.reroll_allowance=1
end
local function options(s)
    local list={}
    for _,card in ipairs(s.choices) do list[#list+1]=card.id end
    return table.concat(list,',')
end
local function check_chest(source)
    local p,q=g.choice_state(1),g.choice_state(2)
    assert(p.kind=='relic' and p.chest_source==source and p.pins==nil and p.rerolls==nil)
    assert(q.kind=='relic' and q.pins==nil and #p.choices==3)
    for _,action in ipairs({'pin','reroll'}) do
        local ok,reason=g[action](1,p.round,p.batch_id,p.reward_id,p.revision,p.choices[2].id)
        assert(not ok and reason=='wrong_kind')
        assert(g.choice_state(1).revision==p.revision and options(p)==options(g.choice_state(1)))
        assert(q.revision==g.choice_state(2).revision and options(q)==options(g.choice_state(2)))
    end
    print(('PASS %s: P1 and P2 have a three-card relic hand, pin/reroll hidden; both submissions refused (wrong_kind). Same choices and revisions for both seats.'):format(source))
end
open('pin_parent',{'RL_016'})
check_chest('natural')
f:choose_bonus(1,'RL_014')
local parent=pick(1,'RL_016')
assert(g.has_relic(1,'RL_014') and not g.has_relic(2,'RL_014'))
local s=g.choice_state(1)
assert(s.reward_id==parent.reward_id and s.submitted and s.bonus_relic=='RL_014')
local bonus=f:records('RELIC_SCROLL_BONUS')
assert(#bonus==1 and bonus[1].option=='RL_014' and bonus[1].count=='1')
local ok,why=g.pin(1,s.round,s.batch_id,s.reward_id,s.revision,'RL_014')
assert(not ok and why=='not_waiting')
assert(g.submit(1,s.round,s.batch_id,s.reward_id,'RL_016','ui',s.revision))
assert(#f:records('RELIC_SCROLL_BONUS')==1 and #f:records('RELIC_SCROLL_CHEST')==1)
pick(2,nil,'RL_014')
assert(not g.paused())
print('PASS scroll_bonus: P1 received RL_014 inline with RL_016. No extra hand or pin target. Replaying the parent yielded one bonus and one extra-chest request in total.')
extra('pin_parent',1,'RL_004')
check_chest('extra')
pick(1,'RL_004')
pick(2,nil,'RL_004')
assert(not g.paused() and #f:records('CHOICE_PINNED')==0 and #f:records('CHOICE_REROLLED')==0)
local seq=0
while g.state().level<2 do
    seq=seq+1
    local orb=assert(g.on_enemy_death({id=7000+seq,round=f.r,kind='EN_005',team='enemy',life=1,death_recorded=true},0,0))
    f.t=f.t+1
    assert(g.try_pickup(orb.id,1))
    while #g.orbs()>0 do f.t=f.t+1;g.step(true) end
end
g.activate_pending()
s=g.choice_state(1)
assert(s.kind=='level' and s.pins==1 and s.rerolls==1)
assert(g.pin(1,s.round,s.batch_id,s.reward_id,s.revision,s.choices[1].id))
assert(g.choice_state(1).pins==0 and g.choice_state(2).pins==1)
print('PASS next level hand: both budgets still 1. A valid level pin spends exactly 1 for P1 and leaves P2 at 1.')

