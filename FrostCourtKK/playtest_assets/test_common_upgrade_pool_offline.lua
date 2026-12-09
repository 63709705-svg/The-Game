local Build=require 'mifa_spell_build'
local Common=require 'mifa_common_upgrades'
local fixtures=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local rows={{100,200,300,400},{1,2,3,4},{16,26,36,50},{4,6,9,12},{8,12,18},
    {5,10,15,20},{[2]=12,[3]=15,[4]=18},{6,9,12,18},{4,6,9,12},{10,20,35,50},{8,12,18,24},{7,12,17,21},{2,4,6,8}}
for number,values in ipairs(rows) do
    local id=('UG_%03d'):format(number)
    local state=Build.new()
    local sum,count=0,0
    for tier=1,4 do
        local before=Build.bonus(state,id)
        local ok,change=Build.apply(state,id,tier)
        assert(ok==(values[tier]~=nil))
        if ok then
            sum,count=sum+values[tier],count+1
            assert(change.delta==values[tier] and change.tier==tier and before+change.delta==sum)
            assert(Build.bonus(state,id)==sum and state[id]==count)
        end
    end
end
local old={UG_006=2,UG_007=3,UG_008=4}
assert(Build.bonus(old,'UG_006')==20 and Build.radius(old,'SP_003')==54.4 and Build.rate_units(old)==136)
local changed=Build.preview(old,'UG_006',1)
assert(changed.before==12 and changed.after==12.5 and old.common_bonuses==nil)
assert(Build.apply(old,'UG_006',1) and Build.bonus(old,'UG_006')==25 and old.UG_006==3)
for id,cap in pairs({UG_004=75,UG_009=80,UG_012=200,UG_013=25}) do
    local state=Build.new()
    while Build.bonus(state,id)<cap do assert(Build.apply(state,id,4)) end
    assert(not Build.preview(state,id,1) and not Build.apply(state,id,4))
end
for luck=0,32 do
    local hits={0,0,0,0}
    for roll=0,999 do local t=Common.tier(luck,roll);hits[t]=hits[t]+1 end
    assert(hits[1]==710-12*luck and hits[2]==250+5*luck and hits[3]==40+4*luck and hits[4]==3*luck)
end
print('PASS all 13 catalogue upgrade rows, 4 tiers, missing grades, stacked and legacy values, 4 offer caps, all 33 reachable luck distributions')

local f=fixtures(false)
local a,b=f:hero(1),f:hero(2,-1800,1700)
local serial,rolls,identities=0,0,0
local growth=require('mifa_progression').new(f.world,f.c,{pace='tuned',card_roll=function(low,high)
    if high==5 then identities=identities+1;return 0 end
    assert(low==0 and high==999)
    rolls=rolls+1
    return rolls%2==1 and 1 or 970
end})
local function fill()
    local level=growth.state().level
    while level==growth.state().level do
        serial=serial+1
        local orb=assert(growth.on_enemy_death({id=100+serial,team='enemy',kind='EN_005',round=1,life=1,death_recorded=true},0,0))
        f.t=f.t+1;assert(growth.try_pickup(orb.id,1))
        for _=1,8 do f.t=f.t+1;growth.step() end
    end
end
local submit_level=dofile('playtest_assets/submit_level_card.lua')
local function pick(seat,slot)
    local s=growth.choice_state(seat)
    return submit_level(growth,seat,s,s.choices[slot].id)
end
for level=2,3 do fill();assert(pick(1,1) and pick(2,1)) end
fill()
assert(rolls==6 and identities==6)
local saved=growth.choice_state(1)
saved.choices[1].tier=4
for _=1,10 do assert(growth.choice_state(1).choices[1].tier==1 and growth.choice_state(2).choices[1].tier==3) end
assert(rolls==6 and not growth.submit(1,1,saved.batch_id,saved.reward_id,'UG_013','ui'))
assert(pick(1,2) and Build.bonus(a.build,'UG_002')==3 and Build.bonus(b.build,'UG_002')==0)
assert(growth.submit(1,1,saved.batch_id,saved.reward_id,'UG_002','ui') and Build.bonus(a.build,'UG_002')==3)
assert(pick(2,2) and Build.bonus(b.build,'UG_002')==1 and rolls==6 and identities==6)
print('PASS opening and spell turns intact, 2 ordinary seats, one rarity and one independent identity roll per offered slot, local reads isolated, duplicate and unoffered submissions checked')
