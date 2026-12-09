local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Account=require 'mifa_account'
local Session=require 'mifa_account_session'
local Build=require 'mifa_spell_build'
local Pin=require 'mifa_choice_pin'
local f=fixture(false)
local heroes={f:hero(1),f:hero(2,-1500,0)}
for seat,h in ipairs(heroes) do h.player.get_id=function() return seat end end
local backend=require('mifa_natural_party_check').room_accounts()
local profile='T'..('a'):rep(32)..'PIN'
assert(Account.seed_legacy(heroes[1].player,profile,{balance=600,rank=1,hunt_unlocked=true,paid={}},backend))
local phase='prepare'
local session=Session.new{profile_key=profile,backend=backend,roster=function() return {1,2} end,
    online=function() return true end,player=function(id) return heroes[id].player end,
    hero=f.c.hero,stats=f.c.spell_stats,round=f.world.round,phase=function() return phase end,record=f.world.record}
local function ready()
    session.prepare();session.step();session.step();assert(session.ready())
end
local function complete()
    for _=1,7 do session.step() end
end
local function request(seat,action,token)
    return session.request(seat,f.r,action,token,session.snapshot(seat).profile.revision)
end
ready()
local p=session.snapshot(1).profile
assert(p.pins==0 and p.banishes==0 and p.balance==600 and p.hunt_unlocked and p.rank==1)
for _,study in ipairs({'RS_018','RS_019'}) do
    local definition=Account.studies[study]
    local ok,why=request(2,definition.action,'poor'..study)
    assert(not ok and why=='insufficient' and session.snapshot(2).profile.balance==0)
    local uploaded=backend.upload
    local fail=true
    backend.upload=function(...)
        if fail then fail=false;error('lost_upload') end
        return uploaded(...)
    end
    assert(request(1,definition.action,study))
    complete()
    assert(session.snapshot(1).status=='purchase_failed')
    assert(request(1,'retry_profile','retry'..study))
    complete()
    backend.upload=uploaded
    p=session.snapshot(1).profile
    assert(session.ready() and p[definition.field]==1 and p.balance==(study=='RS_018' and 300 or 0))
    local store=Account.open(heroes[1].player,backend,profile)
    ok,why=store.buy(study,0,'prepare',study);assert(ok and why=='already_present')
    ok,why=request(1,definition.action,'higher'..study);assert(not ok and why=='max_rank')
end
phase='battle';session.depart()
assert(heroes[1].build.pin_allowance==1 and heroes[1].build.banish_allowance==1)
assert(heroes[2].build.pin_allowance==0 and heroes[2].build.banish_allowance==0)
assert(not request(1,'buy_pin','battle'))
phase='prepare';f.r=f.r+1;ready()
assert(session.snapshot(1).profile.pins==1 and session.snapshot(1).profile.banishes==1 and session.snapshot(1).profile.balance==0)
print('PASS migrated and blank profiles; each research costs 300 once, upload fault and retry, stale duplicate, rank cap, battle guard, personal departure 1/0, reload')

local build=Build.new(0,false)
local function preview(id,tier)return Build.preview(build,id,tier,8) end
local d,r,s=assert(preview('UG_006',2)),assert(preview('SP_003')),assert(preview('UG_008',1))
local reward,all={}, {r,d,s}
local ok,why=Pin.apply(reward,all,d.id,0);assert(not ok and why=='insufficient' and not reward.pinned)
ok,why=Pin.apply(reward,all,'UG_000',1);assert(not ok and why=='not_offered' and not reward.pinned)
assert(Pin.apply(reward,all,d.id,1))
ok,why=Pin.apply(reward,all,d.id,1);assert(not ok and why=='already_pinned')
for n=1,2 do
    local entry,card=Pin.valid(reward,preview,{})
    assert(entry.slot==2 and entry.id==d.id and card.tier==2)
    local ids,cards=Pin.merge(entry,card,n==1 and {d,r,r,s} or {s,d,s,r})
    assert(#cards==3 and ids[2]==d.id and cards[2].tier==2 and ids[1]~=ids[3])
end
assert(not Pin.valid(reward,preview,{[d.id]=true}))
Pin.clear(reward)
assert(Pin.apply(reward,all,r.id,1))
build.SP_003=Build.max_spell_level
assert(not Pin.valid(reward,preview,{}))
Pin.clear(reward)
local ids=Pin.merge(nil,nil,{d,d,s})
assert(#ids==2 and ids[1]==d.id and ids[2]==s.id)
local fresh=assert(preview('SP_007'))
assert(Pin.apply(reward,{fresh},fresh.id,1))
assert(Build.apply(build,fresh.id,nil,8))
assert(not Pin.valid(reward,preview,{}),'new spell changed into owned spell')
print('PASS 2 redraws: pinned slot 2 and tier 2, deduped peers; zero balance, non-member, repeated pin, exclusion, max rank, new-spell reclassification')
