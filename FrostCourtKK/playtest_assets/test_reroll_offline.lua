local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Account=require 'mifa_account'
local Session=require 'mifa_account_session'
local Progression=require 'mifa_progression'
local f=fixture(false)
local heroes={f:hero(1),f:hero(2,-1600,0)}
for i,h in ipairs(heroes) do h.player.get_id=function() return i end end
local backend=require('mifa_natural_party_check').room_accounts()
local profile='T'..('d'):rep(32)..'RR'
assert(Account.seed_legacy(heroes[1].player,profile,{balance=250,rank=1,hunt_unlocked=true,paid={}},backend))
local phase='prepare'
local session=Session.new{profile_key=profile,backend=backend,roster=function() return {1,2} end,
    online=function() return true end,player=function(id) return heroes[id].player end,
    hero=f.c.hero,stats=f.c.spell_stats,round=f.world.round,phase=function() return phase end,record=f.world.record}
local function load_profiles() session.prepare();session.step();session.step();assert(session.ready()) end
load_profiles()
assert(session.snapshot(1).profile.reroll_rank==0 and session.snapshot(2).profile.rerolls==0)
local ok,why=session.request(2,f.r,'buy_reroll','too_poor',0)
assert(not ok and why=='insufficient')
local revision=session.snapshot(1).profile.revision
assert(session.request(1,f.r,'buy_reroll','purchase',revision))
for _=1,7 do session.step() end
local store=Account.open(heroes[1].player,backend,profile)
ok,why=store.buy('purchase',0,'prepare','RS_014');assert(ok and why=='already_present')
local p=session.snapshot(1).profile
assert(p.rerolls==1 and p.balance==0 and p.rank==1 and p.hunt_unlocked and session.snapshot(2).profile.rerolls==0)
ok,why=store.buy('rank2',1,'prepare','RS_014');assert(not ok and why=='max_rank')
phase='battle';session.depart()
print('PASS historical account plus blank account, rank one costs 250, duplicate purchase, higher price closed, per-seat departure 1/0')

local serial=0
local function earn(g,level)
    while g.state().level<(level or 2) do
        serial=serial+1
        local drop=assert(g.on_enemy_death({id=100+serial,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},0,0))
        f.t=f.t+1;assert(g.try_pickup(drop.id,1))
        while #g.orbs()>0 do f.t=f.t+1;g.step(true) end
    end
    g.activate_pending()
end
local function signature(s)
    local line={}
    for _,c in ipairs(s.choices) do line[#line+1]=c.id..':'..(c.tier or 0)..':'..c.after end
    return table.concat(line,',')
end
local function reroll(g,seat,s)
    return g.reroll(seat,s.round,s.batch_id,s.reward_id,s.revision)
end
local function choose(g,seat,s)
    return g.submit(seat,s.round,s.batch_id,s.reward_id,s.choices[1].id,'ui',s.revision)
end
local g=Progression.new(f.world,f.c,{pace='tuned',card_roll=function() return 0 end})
earn(g)
local a,b=g.choice_state(1),g.choice_state(2)
assert(a.rerolls==1 and b.rerolls==0 and #a.choices==3 and #b.choices==3)
ok,why=reroll(g,2,a);assert(not ok and why=='wrong_reward')
ok,why=reroll(g,2,b);assert(not ok and why=='insufficient' and signature(g.choice_state(2))==signature(b))
assert(reroll(g,1,a))
local changed=g.choice_state(1)
ok,why=reroll(g,1,a);assert(not ok and why=='stale_offer')
ok,why=choose(g,1,a);assert(not ok and why=='stale_offer')
ok,why=g.submit(1,a.round,a.batch_id,a.reward_id,changed.choices[1].id,'ui');assert(not ok and why=='stale_offer')
ok,why=reroll(g,1,changed);assert(not ok and why=='insufficient')
assert(changed.rerolls==0 and signature(changed)~=signature(a) and signature(g.choice_state(1))==signature(changed))
assert(changed.reward_id==a.reward_id and changed.revision==a.revision+1 and changed.remaining_ticks==a.remaining_ticks)
assert(signature(g.choice_state(2))==signature(b) and g.choice_state(2).revision==b.revision)
assert(choose(g,1,changed) and choose(g,2,b) and not g.paused() and #f:records('CHOICE_REROLLED')==1)
print('PASS one debit and revision, duplicate redraw, stale and unversioned selection, foreign reward, zero-balance cards and tiers, deadline, normal commit')
phase='prepare';f.r=f.r+1;g.reset()
for _,h in ipairs(heroes) do h.round=f.r end
load_profiles();phase='battle';session.depart()
earn(g)
assert(g.choice_state(1).rerolls==1 and g.choice_state(2).rerolls==0 and session.snapshot(1).profile.balance==0)
ok,why=reroll(g,1,a);assert(not ok and why=='wrong_round')
print('PASS new expedition reads saved study, old expedition rejected, fresh per-run counts 1/0')
assert(choose(g,1,g.choice_state(1)) and choose(g,2,g.choice_state(2)))
g.on_event_success({event='EV_002',round=f.r,tick=f.t})
g.activate_pending()
local event=g.choice_state(1)
assert(event.kind=='event' and event.rerolls==nil)
ok,why=reroll(g,1,event);assert(not ok and why=='wrong_kind')
assert(choose(g,1,event) and choose(g,2,g.choice_state(2)))
earn(g,3)
local learn=g.choice_state(1)
local new_spell
for _,card in ipairs(learn.choices) do if card.category=='new_spell' then new_spell=card.id;break end end
assert(g.submit(1,learn.round,learn.batch_id,learn.reward_id,assert(new_spell),'ui',learn.revision))
local child=g.choice_state(1)
assert(child.kind=='spell_upgrade' and child.rerolls==nil)
ok,why=reroll(g,1,child);assert(not ok and why=='wrong_kind')
assert(choose(g,1,child))
print('PASS event and new-spell follow-up keep their reward types, normal choice and per-run allowance')
local restricted=Progression.new(f.world,f.c,{general_options={'UG_006'},card_roll=function() return 0 end})
earn(restricted)
local sole=restricted.choice_state(1)
ok,why=reroll(restricted,1,sole);assert(not ok and why=='no_alternative')
assert(restricted.choice_state(1).rerolls==1 and signature(restricted.choice_state(1))==signature(sole))
assert(choose(restricted,1,sole))
print('PASS single legal candidate remains selectable with identical preview and no debit')
