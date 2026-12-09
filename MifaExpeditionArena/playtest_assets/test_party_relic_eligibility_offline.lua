local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression=require 'mifa_progression'
local Relics=require 'mifa_relics'
local duo='RL_017'
local four='RL_004,RL_005,RL_014,RL_016'
local five=four..','..duo
local function ids(state)
    local result={}
    for _,card in ipairs(state.choices) do result[#result+1]=card.id end
    return table.concat(result,',')
end
local function room(count)
    local f=fixture(false)
    local h={}
    for i=1,count do h[i]=f:hero(i,i*120,0) end
    f.rolls=0
    -- Replay the five-item RL_017 reference scenario, including its exact rolls.
    local g=Progression.new(f.world,f.c,{relic_pool={'RL_004','RL_005','RL_014','RL_016',duo},relic_roll=function(low,high)
        f.rolls=f.rolls+1
        return f.high and high or low
    end})
    f.world.request_extra_chest=function() return true,'reserved' end
    local function open(id,parent)
        assert(g.on_chest_open({round=f.r,tick=f.t,id=id,opener=1,source=parent and 'extra' or 'natural',parent_id=parent}))
        g.activate_pending()
    end
    return f,h,g,open
end
local function pick(g,seat,s,id) return g.submit(seat,s.round,s.batch_id,s.reward_id,id,'ui',s.revision) end
local function denied(why,ok,actual) assert(not ok and why==actual,('%s / %s'):format(why,tostring(actual))) end
local function pool(f,chest,seat)
    local latest
    for _,row in ipairs(f:records('RELIC_POOL')) do
        if row.chest==chest and row.player==tostring(seat) then latest=row end
    end
    return assert(latest)
end

local f,h,g,open=room(1)
assert(not Relics.preview(h[1].build,duo,1) and Relics.preview(h[1].build,duo,2))
open('solo')
local a=g.choice_state(1)
assert(pool(f,'solo',1).pool==four and pool(f,'solo',1).seats=='1' and ids(a)=='RL_005,RL_014,RL_016')
denied('invalid_option',pick(g,1,a,duo))
assert(pick(g,1,a,'RL_016'))
local bonus=f:records('RELIC_SCROLL_BONUS')[1]
assert(bonus.pool=='RL_004,RL_005,RL_014' and bonus.seats=='1' and bonus.option=='RL_004')
open('solo_extra','solo')
a=g.choice_state(1)
assert(pool(f,'solo_extra',1).pool=='RL_005,RL_014' and ids(a)==pool(f,'solo_extra',1).pool)
denied('invalid_option',pick(g,1,a,duo))
assert(pick(g,1,a,'RL_005') and not g.has_relic(1,duo) and not g.paused())
print('PASS solo: exact eligible pools natural=004/005/014/016, scroll=004/005/014, extra=005/014 after owning 004; no 017 award')

f,h,g,open=room(2)
h[2].ghost=true -- A connected teammate may still earn rewards during rescue.
open('duo')
a=g.choice_state(1)
local b=g.choice_state(2)
assert(pool(f,'duo',1).pool==five and pool(f,'duo',2).pool==five and pool(f,'duo',1).seats=='2')
assert(ids(a)=='RL_014,RL_016,RL_017' and ids(b)==ids(a))
f.high=true
assert(pick(g,1,a,'RL_016'))
bonus=f:records('RELIC_SCROLL_BONUS')[1]
assert(bonus.pool=='RL_004,RL_005,RL_014,RL_017' and bonus.seats=='2' and bonus.option==duo)
assert(g.has_relic(1,duo) and not g.has_relic(2,duo))
assert(pick(g,2,b,'RL_014'));open('duo_extra','duo')
a,b=g.choice_state(1),g.choice_state(2)
assert(pool(f,'duo_extra',1).pool=='RL_004,RL_005,RL_014' and pool(f,'duo_extra',2).pool=='RL_004,RL_005,RL_017')
assert(pick(g,2,b,duo) and pick(g,1,a,'RL_004') and g.has_relic(2,duo))
print('PASS duo: exact natural five, scroll four, extra four minus owned; 017 really awarded by scroll to P1 and by extra chest to P2; ghost retains party eligibility')

f,h,g,open=room(2)
open('direct')
assert(pick(g,1,g.choice_state(1),duo))
g.leave_seat(2)
assert(not g.paused() and g.has_relic(1,duo))
print('PASS 017 really awarded from the natural chest to its owner; leaving after receipt does not revoke ownership')

f,h,g,open=room(2)
open('edited')
a=g.choice_state(1)
g.leave_seat(2)
local revised=g.choice_state(1)
assert(revised.revision==a.revision+1 and a.reward_id==revised.reward_id and revised.remaining_ticks==a.remaining_ticks)
assert(ids(revised)=='RL_005,RL_014,RL_016' and pool(f,'edited',1).pool==four and pool(f,'edited',1).seats=='1')
denied('stale_offer',pick(g,1,a,duo))
denied('stale_offer',g.submit(1,a.round,a.batch_id,a.reward_id,'RL_016','ui'))
assert(pick(g,1,revised,'RL_016') and f:records('RELIC_SCROLL_BONUS')[1].seats=='1' and not g.has_relic(1,duo))
print('PASS native leave refreshes a visible 017 offer, keeps two eligible choices and the deadline, rejects old packets; scroll immediately uses the solo pool')

f,h,g,open=room(2)
open('race');a=g.choice_state(1)
h[2].player.is_alive=function() return false end
denied('offer_changed',pick(g,1,a,duo)) -- Submitted before the native leave or next control poll.
assert(not g.has_relic(1,duo) and pool(f,'race',1).pool==four and g.choice_state(1).revision==a.revision+1)
print('PASS submit racing the disconnect poll rechecks the actual roster and grants nothing')

f,h,g,open=room(2)
for _,hero in ipairs(h) do hero.build.relics={RL_004=true,RL_005=true,RL_014=true,RL_016=true} end
h[2].build.relics[duo]=true
open('empty')
assert(ids(g.choice_state(1))==duo and not g.choice_state(2).reward_id)
g.leave_seat(2);g.control_step()
assert(not g.paused() and not g.has_relic(1,duo) and #g.queue(1)==0 and pool(f,'empty',1).pool=='none')
print('PASS departure of an already-empty teammate releases the last 017-only claim with no relic and no stuck pause')

f,h,g,open=room(3)
open('three');a=g.choice_state(1)
local before=f.rolls
g.leave_seat(3)
assert(f.rolls==before and ids(g.choice_state(1))==ids(a) and g.choice_state(1).revision==a.revision)
assert(pick(g,1,a,duo))
f,h,g,open=room(2)
f.high=true;open('hidden');a=g.choice_state(1);before=f.rolls
assert(not ids(a):find(duo,1,true))
g.leave_seat(2)
assert(ids(g.choice_state(1))==ids(a) and g.choice_state(1).revision==a.revision and f.rolls==before)
print('PASS 3->2 leaves multiplayer eligibility intact; 2->1 does not disturb an already-legal visible hand')
