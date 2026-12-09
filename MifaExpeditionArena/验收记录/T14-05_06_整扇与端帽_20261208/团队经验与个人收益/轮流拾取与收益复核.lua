-- The project fixture substitutes the SDK units and storage backend. Game reward logic is loaded unchanged.
local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build,Account,Arena=require 'mifa_spell_build',require 'mifa_account',require 'mifa_arena'
local f=fixture(false)
local w,c=f.world,f.c
w.run='rewardaudit'
local backend=require('mifa_natural_party_check').room_accounts()
local profile='T'..('e'):rep(32)..'W14'
local heroes={}
local phase='prepare'
local opening={50,220}
local function roster() return {1,2} end
local session=require('mifa_account_session').new{backend=backend,profile_key=profile,roster=roster,
    online=function(s) return heroes[s]~=nil end,round=w.round,player=function(id) return heroes[id].player end,
    hero=c.hero,stats=c.spell_stats,phase=function() return phase end,record=w.record}
for round=1,2 do
    f.r,f.t=round,0
    heroes={f:hero(1),f:hero(2)}
    for seat,h in ipairs(heroes) do
        h.player.get_id=function() return seat end
        if round==1 then
            assert(Account.seed_legacy(h.player,profile,{balance=opening[seat],rank=0,hunt_unlocked=false,paid={}},backend))
        end
    end
    phase='prepare'
    session.prepare();session.step();session.step();assert(session.ready())
    phase='battle';session.depart()
    local gainseat=round
    local growth=require('mifa_progression').new(w,c,{choices=false,card_roll=function(lo) return lo end})
    local holder=heroes[gainseat]
    holder.build.relics={RL_013=true}
    assert(Build.apply(holder.build,'UG_012',1))
    holder.unit:set_hp(40)
    assert(Build.bonus(holder.build,'UG_012')==7)
    local numerator=0
    for i=1,50 do
        local seat=(i-1)%2+1
        local rival=3-seat
        for s,h in ipairs(heroes) do h.unit.p=point(1500,200*s) end
        local orb=assert(growth.on_enemy_death({id=1000+i,kind='EN_001',round=round,life=1,team='enemy',death_recorded=true},0,0))
        for _=1,2 do f.t=f.t+1;growth.step(true) end
        heroes[seat].unit.p=point(orb.x+65,orb.y)
        heroes[rival].unit.p=point(orb.x+130,orb.y)
        local ok,why=growth.try_pickup(orb.id,rival)
        assert(not ok and why=='another_collector')
        assert(growth.try_pickup(orb.id,seat))
        for _=1,8 do f.t=f.t+1;growth.step(true) end
        assert(not growth.try_pickup(orb.id,rival))
        local receipts=f:records('XP_TEAM')
        local xp=receipts[#receipts]
        numerator=numerator+4*(seat==gainseat and 12700 or 10000)
        local expected=numerator//10000
        assert(tonumber(xp.player)==seat and xp.id==orb.id and tonumber(xp.base)==4)
        assert(tonumber(xp.card_percent)==(seat==gainseat and 7 or 0) and tonumber(xp.peril_bp)==(seat==gainseat and 2000 or 0))
        assert(tonumber(xp.total)==expected and tonumber(xp.remainder_bp)==numerator%10000)
        assert(growth.state().total==expected and growth.state().xp_remainder_bp==numerator%10000)
        print(('PICK round=%d shard=%s seat=%d card=%s peril_bp=%s credit=%s total=%d remainder_bp=%d')
            :format(round,orb.id,seat,xp.card_percent,xp.peril_bp,xp.gained,expected,numerator%10000))
    end
    local state=growth.state()
    assert(state.total==227 and state.xp_remainder_bp==0)
    local seal=round==1
    if seal then
        local fact={event='EV_002',round=round,tick=f.t}
        assert(Arena.seal_completed(growth,session,fact))
        assert(not Arena.seal_completed(growth,session,fact))
    end
    for seat=1,2 do
        local result={match_id=w.run..'.r'..round,player_id=seat,outcome=seal and 'win' or 'loss',
            reason=seal and 'boss_defeated' or 'all_down',ticks=f.t,kills=50,personal_kills=seat==1 and 50 or 0,
            level=state.level,xp=state.xp,total_xp=state.total}
        session.attach(result)
        assert(result.account_base==(seal and 100 or 40) and result.account_bonus==(seal and 60 or 0))
        local ok,first=session.settle(seat,result)
        local repeatok,again=session.settle(seat,result)
        assert(ok and first=='submitted' and repeatok and again=='already_present')
        local loaded,_,cold=Account.open(heroes[seat].player,backend,profile).load()
        assert(loaded and cold.balance==opening[seat]+(seal and 160 or 200))
        print(('ACCOUNT round=%d seat=%d holder=%s team_xp=%d level=%d personal_kills=%d seal=%s base=%d bonus=%d payment=%d balance=%d replay=%s')
            :format(round,seat,tostring(seat==gainseat),state.total,state.level,result.personal_kills,tostring(seal),
                result.account_base,result.account_bonus,result.reward,cold.balance,again))
    end
    growth.finish_round();c.clear('reset')
end
print('PASS two swapped-owner rounds, 100 alternated pickups and four cold account reads after duplicate submissions.')

