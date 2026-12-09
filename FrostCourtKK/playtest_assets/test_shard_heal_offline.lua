local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression=require 'mifa_progression'
local Relics=require 'mifa_relics'
local SHARD,SCROLL='RL_018','RL_016'
-- Replay the six-entry release's exact natural, scroll, and extra hands.
local reference={'RL_004','RL_005','RL_014','RL_016','RL_017',SHARD}

-- Replace only the engine's synchronized random source. Production checks the returned roll.
local seed,draws,seed_reads=0,0,0
y3.math={get_random_seed=function() seed_reads=seed_reads+1;return seed end}
GameAPI={get_random_int=function(low,high)
    assert(low==1 and high==100)
    seed=(1103515245*seed+12345)&0x7fffffff
    draws=draws+1
    return 1+seed%100
end}
local function room(count)
    local f=fixture(false)
    local heroes={}
    for i=1,count do heroes[i]=f:hero(i,1000,i*100) end
    local g=Progression.new(f.world,f.c,{relic_pool=reference,card_roll=function() return 0 end,
        relic_roll=function(low,high)return f.high and high or low end})
    f.world.request_extra_chest=function()return true,'reserved' end
    local function open(id,parent)
        assert(g.on_chest_open({round=f.r,tick=f.t,id=id,source=parent and 'extra' or 'natural',parent_id=parent}))
        g.activate_pending()
    end
    local function pick(seat,id)
        local s=g.choice_state(seat)
        assert(g.submit(seat,s.round,s.batch_id,s.reward_id,id,'ui',s.revision))
    end
    local function pool(id,seat)
        for _,row in ipairs(f:records('RELIC_POOL')) do
            if row.chest==id and row.player==tostring(seat) then return row.pool end
        end
        error('missing eligible pool')
    end
    return f,g,heroes,open,pick,pool
end

for _,id in ipairs(reference) do assert(Relics.cards[id]) end
local f,g,h,open,pick,pool=room(1)
open('solo')
assert(pool('solo',1)=='RL_004,RL_005,RL_014,RL_016,RL_018')
f.high=true;pick(1,SCROLL)
local bonus=f:records('RELIC_SCROLL_BONUS')[1]
assert(bonus.pool=='RL_004,RL_005,RL_014,RL_018' and bonus.option==SHARD and g.has_relic(1,SHARD))
open('solo_extra','solo')
assert(pool('solo_extra',1)=='RL_004,RL_005,RL_014')
print('PASS six-item solo reference: natural/scroll/extra pools include RL_018 when eligible; real scroll awards it once')

f,g,h,open,pick,pool=room(2)
open('duo')
assert(pool('duo',1)==table.concat(reference,',') and pool('duo',2)==pool('duo',1))
pick(1,SHARD);pick(2,SCROLL)
assert(g.has_relic(1,SHARD) and not g.has_relic(2,SHARD))
open('extra','duo')
assert(pool('extra',1)=='RL_004,RL_005,RL_014,RL_017' and pool('extra',2)=='RL_005,RL_014,RL_017,RL_018')
pick(1,'RL_005');pick(2,SHARD)
assert(g.has_relic(1,SHARD) and g.has_relic(2,SHARD))
print('PASS six-item dual-seat reference: P1 natural, P2 personal extra after own scroll; no duplicate or recursive scroll')

f,g,h,open,pick=room(2)
open('heal');pick(1,SHARD);pick(2,'RL_017')
h[1].unit:set_hp(40);h[2].unit:set_hp(60)
local dropped
f.world.on_enemy_death=function(enemy,x,y) dropped=assert(g.on_enemy_death(enemy,x,y)) end
local function death(kind,killer)
    local u=unit(0,0)
    local died
    -- Use Combat's actual native death listener and winner tracking.
    function u:event(kind,callback)
        if kind=='单位-死亡' then died=callback end
        return {remove=function()end}
    end
    local enemy=f.c.register_enemy(u,kind,10)
    u:set_hp(0);died(nil,{source_unit=h[killer].unit})
    assert(enemy.death_recorded and enemy.last_source==killer and dropped.source==enemy.id and dropped.id==enemy.xp_orb_id)
    local _,why=g.on_enemy_death(enemy,0,0)
    assert(why=='already_dropped')
    return dropped
end
local function tick(n)
    for _=1,n do f.t=f.t+1;g.step(true) end
end
local function place(seat,x,y) (h[seat].ghost_unit or h[seat].unit).p=point(x,y) end
local function visit(kind,killer,collector,rng,expected,health_after,tie)
    seed=rng
    local start,reads=draws,seed_reads
    local hp_before=h[collector].unit:get_hp()
    local teammate=3-collector
    local teammate_hp=h[teammate].unit:get_hp()
    local previous=g.state().total
    local orb=death(kind,killer)
    place(collector,orb.x+40,orb.y)
    place(teammate,tie and orb.x-40 or orb.x+240,orb.y)
    local ok,why=g.try_pickup(orb.id,collector);assert(not ok and why=='newborn')
    tick(f.t%2==0 and 2 or 1)
    assert(g.orbs()[1].collector==collector and draws==start)
    ok,why=g.try_pickup(orb.id,teammate);assert(not ok and why=='in_flight')
    tick(6)
    local receipt=f:records('XP_PICKUP')
    local row=receipt[#receipt]
    assert(not g.orbs()[1] and row.id==orb.id and row.player==tostring(collector) and row.count=='2')
    assert(g.state().total-previous==orb.amount and h[collector].unit:get_hp()==health_after and h[teammate].unit:get_hp()==teammate_hp)
    while g.paused() do
        g.activate_pending()
        for seat=1,2 do
            local state=g.choice_state(seat)
            if state.reward_id and not state.submitted then pick(seat,state.choices[1].id) end
        end
    end
    ok,why=g.try_pickup(orb.id,collector);assert(not ok and why=='gone')
    local rolls=f:records('RELIC_SHARD_HEAL')
    if expected then
        row=rolls[#rolls]
        assert(draws==start+1 and seed_reads==reads+1 and row.shard==orb.id and tonumber(row.seed)==rng
            and row.player==tostring(collector) and tonumber(row.roll)==expected and tonumber(row.chance)==15
            and tonumber(row.hit)==(expected<=15 and 1 or 0) and tonumber(row.before)==hp_before
            and tonumber(row.after)==health_after and tonumber(row.restored)==health_after-hp_before
            and tonumber(row.max)==h[collector].unit:get_attr('最大生命'))
    else
        assert(draws==start and seed_reads==reads and (not rolls[#rolls] or rolls[#rolls].shard~=orb.id))
    end
    return orb
end
local replays=0
local notices={}
f.world.on_shard_heal=function(seat,amount,id)
    assert(amount>0 and not notices[id])
    notices[id]={seat=seat,amount=amount}
end
f.world.on_orb_remove=function(orb,reason,seat)
    if reason=='pickup' then
        local ok,why=g.try_pickup(orb.id,seat)
        assert(not ok and (why=='gone' or why=='paused'))
        replays=replays+1
    end
end
local hit=visit('EN_001',2,1,121,15,41,true)
local miss=visit('EN_005',2,1,70,16,41)
local no_owner=visit('EN_012',1,2,121,nil,60)
assert(g.state().total==16 and replays==3 and #f:records('RELIC_SHARD_HEAL')==2)
assert(notices[hit.id].seat==1 and notices[hit.id].amount==1 and not notices[miss.id] and not notices[no_owner.id])
print('PASS actual enemy death->XP shard->automatic attraction->arrival; 4/6/6 shared XP once, 2 contenders, killer/collector split, roll 15 heals 1, roll 16 misses; reentrant/repeated pickup rejected')

h[1].unit:set_hp(99.75)
local near=visit('EN_001',2,1,11,1,100)
local full=visit('EN_001',2,1,121,15,100)
assert(notices[near.id].amount==.25 and not notices[full.id])
visit('EN_001',2,1,150,100,100)
h[1].unit:set_hp(0);h[1].ghost=true;h[1].locked=true;h[1].ghost_unit=unit(1000,1000)
visit('EN_001',2,1,121,nil,0)
local old=death('EN_001',2)
local count=draws
g.finish_round();f.r=2;g.reset()
assert(not g.has_relic(1,SHARD) and not g.has_relic(2,'RL_017') and #g.orbs()==0 and g.state().total==0)
local ok,why=g.try_pickup(old.id,1);assert(not ok and why=='gone')
f.c.clear('reset')
h[1],h[2]=f:hero(1),f:hero(2,500,0)
h[1].unit:set_hp(45)
visit('EN_005',2,1,121,nil,45)
assert(draws==count and seed_reads==draws)
print('PASS roll 1 and native cap 99.75->100; full hits/misses restore 0; dead ghost keeps XP but no roll; old shard cleared, relic cleared, fresh pickup cannot heal')

open('reacquire');pick(1,SHARD);pick(2,SHARD)
local a=death('EN_005',1)
local b=death('EN_012',2)
-- Either player's kill can generate an orb on this side; both owners now have the relic.
place(1,a.x,a.y);place(2,b.x,b.y)
seed=121
local before=g.state().total
tick(f.t%2==0 and 2 or 1)
local rows=f:records('RELIC_SHARD_HEAL')
local one,two=rows[#rows-1],rows[#rows]
assert(one.shard==a.id and one.player=='1' and tonumber(one.roll)==15 and tonumber(one.seed)==121
    and two.shard==b.id and two.player=='2' and tonumber(two.seed)==381370814 and one.tick==two.tick)
assert(#g.orbs()==0 and g.state().total==before+12 and draws==count+2 and seed_reads==draws)
print('PASS simultaneous two-holder pickups resolve by shard creation order, one draw per orb and two team credits; feedback only for actual health restored')
