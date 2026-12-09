local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Arena=require 'mifa_arena'
local f=fixture(true,6400)
local w,c=f.world,f.c
w.layout=require 'mifa_map_layout'
w.expedition=require('mifa_expedition').new(w,c)
local growth=require('mifa_progression').new(w,c,{pace='tuned',card_roll=function() return 0 end})
w.on_enemy_death=growth.on_enemy_death
w.on_nightspores_success=growth.on_event_success
w.choice_paused=growth.paused
local spores=require('mifa_nightspores').new(w,c)
local heroes={}
for seat=1,4 do
    heroes[seat]=f:hero(seat,seat*400,-600)
    assert(c.apply_upgrade(heroes[seat],'SP_008'))
end
c.set_autocast(false)
spores.start_round(w.expedition.population())
local frozen=false
local function freeze(on)
    frozen=on
    c.set_paused(on)
end
local function pulse()
    if Arena.update_choice_pause(growth,frozen,false,freeze,function() return false end) then return end
    f.t=f.t+1
    spores.before_combat()
    c.step()
    spores.after_combat()
    growth.step(true)
    growth.activate_pending()
    freeze(growth.paused())
end
local function move(seat,x,y)
    heroes[seat].unit.p=point(x,y)
end
local last_drop
w.on_orb_spawn=function(orb) last_drop=orb end
local function kill_crawler()
    -- Use a real orb cast, damage, death and drop. Keep the shooter outside pickup range after impact.
    last_drop=nil
    move(1,-300,0)
    local crawler=unit(0,0)
    function crawler:set_reward_exp(amount) assert(amount==0) end
    local enemy=c.register_enemy(crawler,'EN_001',1)
    assert(c.cast(heroes[1],enemy))
    for _=1,12 do
        pulse()
        if last_drop then break end
    end
    assert(last_drop and last_drop.source==enemy.id and last_drop.amount==4)
    move(1,-1200,0)
    return last_drop
end
assert(growth.state().threshold==22)
for _=1,5 do
    local orb=kill_crawler()
    move(2,orb.x,orb.y)
    pulse();pulse()
    assert(#growth.orbs()==0)
    move(2,1200,0)
end
assert(growth.state().total==20 and growth.state().level==1 and not growth.paused())
f.t=w.expedition.spores_start-1
pulse()
assert(spores.state().total==16)
for _,count in ipairs({4,4,4,3}) do
    local targets=spores.state().targets
    for seat=1,count do move(seat,targets[seat].x,targets[seat].y) end
    pulse()
end
assert(spores.state().collected==15 and not growth.paused())
local final=spores.state().targets[1]
local orb=kill_crawler()
move(2,orb.x+120,orb.y)
for _=1,2 do
    pulse()
    if growth.orbs()[1].collector then break end
end
assert(growth.orbs()[1].collector==2)
while growth.orbs()[1].flight_remaining>1 do pulse() end
assert(spores.state().remaining==1 and growth.state().xp==20)
move(1,final.x,final.y)
pulse()
local collision_tick=f.t
local pickup=f:records('XP_PICKUP')
local last_spore=f:records('SPORE_PICKUP')[16]
assert(last_spore.player=='1' and last_spore.tick==collision_tick)
assert(#pickup==6 and pickup[6].id==orb.id and pickup[6].player=='2' and pickup[6].tick==collision_tick)
assert(spores.state().phase=='success' and #f:records('SPORE_END')==1)
assert(growth.state().total==24 and growth.state().level==2 and growth.state().xp==2)
assert(#f:records('XP_LEVEL')==1 and f:records('XP_LEVEL')[1].tick==collision_tick)

local seen,receipts={},{}
for seat=1,4 do
    local q=growth.queue(seat)
    assert(#q==2 and q[1].kind=='level' and q[2].kind=='event')
    assert(q[1].batch_id=='r1.level2' and q[2].batch_id=='r1.EV_001')
    for _,entry in ipairs(q) do
        assert(entry.player_id==seat and not seen[entry.id])
        seen[entry.id]=true
    end
    local ok,why=growth.submit(seat,f.r,q[2].batch_id,q[2].id,'AU_021','ui')
    assert(not ok and why=='wrong_batch')
end
local function choose(seat,kind,card)
    local s=growth.choice_state(seat)
    assert(s.active and s.kind==kind)
    assert(growth.submit(seat,f.r,s.batch_id,s.reward_id,card,'ui'))
    receipts[#receipts+1]={seat=seat,batch=s.batch_id,reward=s.reward_id,card=card}
end
local function must_wait()
    for _=1,3 do pulse();assert(f.t==collision_tick and frozen) end
end
for seat=1,4 do
    must_wait()
    choose(seat,'level','UG_006')
end
assert(#f:records('CHOICE_CLOSE')==1 and #f:records('CHOICE_OPEN')==2)
for seat=4,1,-1 do
    must_wait()
    assert(growth.choice_state(seat).event=='EV_001' and #growth.queue(seat)==1)
    choose(seat,'event','AU_021')
end
local duplicate={round=f.r,event='EV_001',tick=collision_tick}
growth.on_event_success(duplicate)
growth.activate_pending()
for _,r in ipairs(receipts) do
    local ok,why=growth.submit(r.seat,f.r,r.batch,r.reward,r.card,'ui')
    assert(ok and why=='already_submitted')
end
for seat=1,4 do
    assert(heroes[seat].build.UG_006==1 and heroes[seat].build.AU_021==1 and #growth.queue(seat)==0)
end
assert(#f:records('XP_REWARD_QUEUED')==4 and #f:records('SPORE_REWARD_QUEUED')==4)
assert(#f:records('CHOICE_APPLIED')==8 and #f:records('CHOICE_CLOSE')==2 and not growth.paused())
pulse()
assert(f.t==collision_tick and not frozen)
pulse()
assert(f.t==collision_tick+1 and not frozen and #f:records('CHOICE_OPEN')==2)
print(('PASS four seats tick %d: P1 spore 16/16, P2 flying orb 4 XP (20 to 24, level 2 with 2 left); level then nightspores, 8 unique rewards and 8 builds applied, no intermediate battle tick; early/duplicate requests paid zero'):format(collision_tick))
