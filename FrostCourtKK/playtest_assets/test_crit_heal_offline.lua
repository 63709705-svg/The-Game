-- Use the regular chest, hit-resolution and element systems with in-memory Y3 units.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local room=assert(loadfile('playtest_assets/test_companion_armor_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local ITEM,SCROLL='RL_024','RL_016'
local function near(actual,wanted,where)
    assert(math.abs(actual-wanted)<.000002,('%s: %.9f vs %.9f'):format(where,actual,wanted))
end

for _,size in ipairs({1,2}) do
    for _,path in ipairs({'natural','scroll_bonus','extra'}) do
        local f,c,heroes,g,natural,extra,pick=room(size)
        local owner=size
        local first=path=='natural' and ITEM or SCROLL
        local targets={[owner]=first}
        if size==2 then targets[1]='RL_014' end
        natural('parent',targets)
        if path=='scroll_bonus' then f:choose_bonus(owner,ITEM) else f.roll='low' end
        for seat=1,size do pick(seat,targets[seat]) end
        if path=='extra' then
            assert(not g.has_relic(owner,ITEM))
            extra('parent',owner,ITEM)
            for seat=1,size do
                if seat==owner then pick(seat,ITEM) else pick(seat,nil,ITEM) end
            end
        end
        local grants=0
        for _,row in ipairs(f:records('RELIC_ACQUIRED')) do
            if row.option==ITEM then
                grants=grants+1
                assert(row.player==tostring(owner) and row.origin==(path=='scroll_bonus' and path or 'choice'))
            end
        end
        assert(grants==1 and g.has_relic(owner,ITEM))
        if size==2 then assert(not g.has_relic(1,ITEM)) end
    end
end
print('PASS single/two seats: ordinary chest, renewal bonus and extra chest each grant a single owner')

local f,c,h,g,natural,extra,pick=room(2)
local owner,peer=h[1],h[2]
natural('vital',{ITEM,'RL_014'});pick(1,ITEM);pick(2,'RL_014')
natural('armor',{'RL_023','RL_018'});pick(1,'RL_023');pick(2,'RL_018')
local roll,draws=1,0
GameAPI.get_random_int=function(low,high)
    assert(low==1 and high==100)
    draws=draws+1
    return roll
end
assert(c.apply_upgrade(owner,'UG_009',1) and c.apply_upgrade(peer,'UG_009',1))
local function check_hit(seat,key,target,raw,loss,restored,expects_event)
    local hero=h[seat]
    local hp,enemy_hp=hero.unit:get_hp(),target.unit:get_hp()
    local n=#f:records('RELIC_CRIT_HEAL')
    assert(c.resolve(key,'spell',hero,target,raw))
    near(enemy_hp-target.unit:get_hp(),loss,key..' target HP')
    near(hero.unit:get_hp()-hp,restored,key..' recipient HP')
    local rows=f:records('RELIC_CRIT_HEAL')
    assert(#rows==n+(expects_event and 1 or 0),key..' event count')
    if expects_event then
        local z=rows[#rows]
        assert(z.player==tostring(seat) and z.target==tostring(target.id) and z.key==key)
        near(tonumber(z.loss),loss,key..' receipted target loss')
        near(tonumber(z.restored),restored,key..' receipted heal')
    end
    local old_draws=draws
    assert(not c.resolve(key,'spell',hero,target,raw))
    assert(#f:records('RELIC_CRIT_HEAL')==#rows and draws==old_draws)
    near(hero.unit:get_hp(),hp+restored,key..' replay')
    print(('MEASURE %s seat=%d target_loss=%.6f actual_heal=%.6f hp=%.6f'):format(key,seat,loss,restored,hero.unit:get_hp()))
end
local foe=f:enemy(50,0,1000)
owner.unit:set_hp(40);c.health_changed(owner)
peer.unit:set_hp(35)
roll=5;check_hit(1,'normal',foe,10,10,0,false)
roll=4;check_hit(1,'critical',foe,10,15,.045,true)
assert(owner.build.backwater_armor==30,'0.045 healing must immediately remove the 40% armor tier')
local hp0=owner.unit:get_hp()
assert(c.melee(foe,owner,1,100))
near(hp0-owner.unit:get_hp(),.99^30,'same-tick follow-up uses lower armor')
assert(owner.build.backwater_armor==60)
check_hit(2,'non_owner',foe,12,18,0,false)
local last=f:enemy(85,0,1.25)
check_hit(1,'overkill',last,80,1.25,.00375,true)
owner.unit:set_hp(99.99);c.health_changed(owner)
check_hit(1,'cap',foe,100,150,.01,true)
check_hit(1,'full',foe,10,15,0,true)
local rounding=f:enemy(95,0,300)
function rounding.unit:set_hp(_) end -- Simulate a native write rounding to the existing value.
check_hit(1,'no_hp_loss',rounding,5,0,0,false)
assert(peer.unit:get_hp()==35)

-- A single regular piercing flight has one receipt per real target, and its
-- friendly contact uses the same crit roll without returning health.
local field=fixture(true)
local cc=field.c
cc.set_autocast(false)
local shooter,ally=field:hero(1),field:hero(2,39,0)
shooter.build.relics={[ITEM]=true}
shooter.unit:set_hp(50)
assert(cc.apply_upgrade(shooter,'SP_011') and cc.apply_upgrade(shooter,'UG_009',1))
local first,second=field:enemy(45,0,300),field:enemy(70,0,4)
local shot=assert(cc.cast_spell(shooter,'SP_011',second))
field:step(3)
near(ally.unit:get_hp(),79,'friendly critical contact')
near(first.unit:get_hp(),90,'first piercing target')
near(second.unit:get_hp(),0,'lethal second target')
near(shooter.unit:get_hp(),50+(210+4)*.003,'multi-target sum')
local returns=field:records('RELIC_CRIT_HEAL')
assert(#returns==2 and returns[1].key==shot.key..'.t'..first.id and returns[2].key==shot.key..'.t'..second.id)
assert(not cc.resolve(returns[1].key,'spell',shooter,first,140))
assert(#field:records('RELIC_CRIT_HEAL')==2)
print('PASS one piercing flight: friendly critical costs 21 HP, two enemy losses 210 and 4 return 0.642 HP total; replay unchanged')

-- The fire pulses inherit critical damage, but only the original spell hit rolled a crit.
field=fixture(false);cc=field.c;cc.set_autocast(false)
shooter=field:hero(1);shooter.build.relics={[ITEM]=true};shooter.unit:set_hp(40)
assert(cc.apply_upgrade(shooter,'UG_009',1))
for _=2,7 do assert(cc.apply_upgrade(shooter,'SP_003')) end
assert(Build.attune(shooter.build,'SP_003',7,'EL_1'))
first=field:enemy(90,0,1000)
local draws_before=draws
local orb=assert(cc.cast_spell(shooter,'SP_003',first))
field:step(33)
near(first.unit:get_hp(),952,'one crit and three burn pulses')
near(shooter.unit:get_hp(),40.072,'only direct 24 HP loss converts')
assert(draws==draws_before+1 and #field:records('RELIC_CRIT_HEAL')==1)
assert(not cc.resolve(orb.key,'spell',shooter,first,24))
print('PASS three burn pulses inherited the original critical damage; no extra roll or healing on pulses')

local target=field:enemy(500,0,1000)
assert(cc.cast_spell(shooter,'SP_003',target))
assert(cc.resolve('fixture_owner_death','melee',first,shooter,1000,150))
field:step(20)
near(shooter.unit:get_hp(),0,'dead owner')
assert(#field:records('RELIC_CRIT_HEAL')==1)
cc.finish_round();cc.clear('reset');field.r=2
local fresh=field:hero(1);fresh.unit:set_hp(40)
assert(cc.apply_upgrade(fresh,'UG_009',1))
target=field:enemy(20,0,1000)
assert(cc.resolve('new_run','spell',fresh,target,10))
near(target.unit:get_hp(),985,'new run critical')
near(fresh.unit:get_hp(),40,'no old ownership')
print('PASS no healing after owner death and no carried-over healing in a fresh round')

local second_owner=field:hero(2)
for _,hero in ipairs({fresh,second_owner}) do
    hero.build.relics={[ITEM]=true}
    hero.unit:set_hp(50)
end
assert(cc.apply_upgrade(second_owner,'UG_009',1))
local shared=field:enemy(50,0,20)
local n=#field:records('RELIC_CRIT_HEAL')
assert(cc.resolve('same_tick_p1','spell',fresh,shared,10))
assert(cc.resolve('same_tick_p2','spell',second_owner,shared,10))
assert(not cc.resolve('same_tick_p1','spell',fresh,shared,10))
assert(not cc.resolve('same_tick_p2','spell',second_owner,shared,10))
near(fresh.unit:get_hp(),50.045,'first holder heals from 15 actual damage')
near(second_owner.unit:get_hp(),50.015,'second holder heals from remaining 5')
local simultaneous=field:records('RELIC_CRIT_HEAL')
assert(#simultaneous==n+2 and simultaneous[n+1].tick==simultaneous[n+2].tick)
print('PASS two holders crit the same 20-HP target on one tick: 15+5 actual damage, personal heals 0.045+0.015; duplicate submissions give no more healing')
