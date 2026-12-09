-- Two real progression queues and the production round controller. Replace only
-- the field/scene presentation and the defeated signal at the boss boundary.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(false)
local w=f.world
local function noop() end
y3.sync={onSync=noop}
GameAPI={get_random_int=function(low) return low end}
for seat=1,2 do f:hero(seat) end
local growth=require('mifa_progression').new(w,f.c,{pace='tuned',card_roll=function(low) return low end})
local cleared,entered,locks=0,0,0
local dead=false
local ctl=require('mifa_training').new{run='handoff',round=w.round,tick=w.tick,record=w.record,
    expedition={limit=9600},online=function(s)return s==1 or s==2 end,
    prepare=noop,start=noop,clean=noop,paused=growth.paused,growth=growth.state,
    pending_rewards=growth.has_pending_rewards,end_field=function() cleared=cleared+1 end,
    enter_boss=function() entered=entered+1 end,boss_defeated=function() return dead end,
    lock_scene=function() locks=locks+1 end}
ctl.initialize()
assert(ctl.request(1,f.r,'start'))
f.t=9600
assert(growth.on_event_success{round=f.r,tick=f.t,event='EV_004'})
assert(not ctl.at_deadline())
growth.activate_pending()
local function claim(seat)
    local s=growth.choice_state(seat)
    assert(s.active)
    local function submit()
        return growth.submit(seat,f.r,s.batch_id,s.reward_id,s.choices[1].id,'ui',s.revision)
    end
    assert(submit())
    local ok,why=submit()
    assert(ok and why=='already_submitted')
end
claim(1)
for i=1,80 do assert(not ctl.at_deadline() and ctl.phase()=='battle') end
assert(cleared==1 and entered==0)
claim(2)
assert(not growth.has_pending_rewards() and ctl.at_deadline())
assert(not ctl.at_deadline() and cleared==1 and entered==1 and ctl.phase()=='boss')
assert(not ctl.finish('win'))
f.t=9800
dead=true
assert(ctl.finish('win','test.boss.death'))
assert(not ctl.finish('loss') and not ctl.finish('win') and locks==1)
local payload=f:records('TRAINING_PAYLOAD')
assert(#payload==2 and #f:records('TRAINING_LOCK')==1)
for i,row in ipairs(payload) do assert(row.player==tostring(i) and row.reason=='boss_defeated' and row.outcome=='win') end
print('PASS two-seat handoff: P1 submitted, P2 waited 80 boundary polls; field cleanup 1, boss entries 0 until P2, then 1. Both retries already_submitted.')
print('PASS terminal guard: early victory rejected; after boss-defeated signal 1 win lock and 2 seat payloads. Later loss and win both rejected.')
