-- A replayed seal completion must not mark another round's settlement as bonus-eligible.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Arena=require 'mifa_arena'
local Account=require 'mifa_account'
local f=fixture(false)
local w,c=f.world,f.c
w.run='sync07seal'
local hero=f:hero(1)
hero.player.get_id=function() return 1 end
local profile='T'..('d'):rep(32)..'S07'
local backend=require('mifa_natural_party_check').room_accounts()
local session=require('mifa_account_session').new{backend=backend,profile_key=profile,roster=function() return {1} end,
    online=function(seat) return seat==1 end,round=w.round,player=function() return hero.player end,record=w.record}
local growth=require('mifa_progression').new(w,c,{pace='tuned',card_roll=function(low) return low end})
local old
for round=1,2 do
    f.r,f.t=round,9600
    growth.reset()
    session.prepare()
    session.step();session.step()
    assert(session.ready())
    if round==1 then
        old={event='EV_002',round=round,tick=f.t}
        assert(Arena.seal_completed(growth,session,old))
        assert(not Arena.seal_completed(growth,session,old))
        growth.activate_pending()
        local choice=growth.choice_state(1)
        assert(choice.active and growth.submit(1,round,choice.batch_id,choice.reward_id,choice.choices[1].id,'ui',choice.revision))
    else
        assert(not Arena.seal_completed(growth,session,old))
        assert(not Arena.seal_completed(growth,session,{event='EV_002',round=round,tick=f.t-1}))
        assert(not growth.has_pending_rewards())
    end
    local p={match_id=w.run..'.r'..round,player_id=1,outcome='win',reason='boss_defeated',
        ticks=f.t,kills=1,personal_kills=1,level=1,xp=0,total_xp=0}
    session.attach(p)
    assert(p.account_base==100 and p.account_bonus==(round==1 and 60 or 0))
    local granted,first=session.settle(1,p)
    local repeated,again=session.settle(1,p)
    assert(granted and first=='submitted' and repeated and again=='already_present')
    local ok,_,cold=Account.open(hero.player,backend,profile).load()
    assert(ok and cold.balance==(round==1 and 160 or 260) and #f:records('SEAL_REWARD_QUEUED')==1)
    print(('SYNC07_SEAL round=%d bonus=%d payment=%d cold_balance=%d first=%s resend=%s event_awards_total=%d'):format(
        round,p.account_bonus,p.reward,cold.balance,first,again,#f:records('SEAL_REWARD_QUEUED')))
    growth.finish_round()
end
print('SYNC07_SEAL PASS')
