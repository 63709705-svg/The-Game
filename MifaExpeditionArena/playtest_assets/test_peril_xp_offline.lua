local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Relics=require 'mifa_relics'
local f=fixture(false)
local h={f:hero(1),f:hero(2),f:hero(3)}
local g=require('mifa_progression').new(f.world,f.c,{choices=false})
local face,serial=15,20
y3.math={get_random_seed=function()return 81 end}
GameAPI={get_random_int=function(lo,hi)assert(lo==1 and hi==100);return face end}
local function advance(n)
    for _=1,n do f.t=f.t+1;g.step(true) end
end
local function place(seat,x,y) (h[seat].ghost_unit or h[seat].unit).p=point(x,y) end
local function drop()
    for seat=1,3 do place(seat,1000,seat*200) end
    serial=serial+1
    local orb=assert(g.on_enemy_death({id=serial,round=f.r,team='enemy',kind='EN_001',life=1,death_recorded=true},0,0))
    advance(2)
    return orb
end
local function balance()
    local s=g.state()
    assert(s.xp_remainder==s.xp_remainder_bp//100)
    return s.total*10000+s.xp_remainder_bp
end
local function pos(orb,seat,dx)
    place(seat,orb.x+dx,orb.y)
end
local function check_visit(winner,pct,expected,face_value,flight_pct)
    local before=balance()
    local orb=drop()
    local holder=winner==1
    local owner=h[winner]
    owner.unit:set_hp(flight_pct or pct)
    for seat=1,3 do pos(orb,seat,winner==2 and (seat==2 and 40 or 90) or 75) end
    local ok,why=g.try_pickup(orb.id,3-winner)
    assert(not ok and why=='another_collector')
    ok,why=g.try_pickup(orb.id,winner)
    assert(ok and why=='attracting')
    ok,why=g.try_pickup(orb.id,winner);assert(not ok and why=='in_flight')
    owner.unit:set_hp(pct)
    face=face_value
    advance(7)
    local hp=owner.unit:get_hp()
    local expect_hp=holder and face_value<=15 and math.min(100,pct+1) or pct
    assert(math.abs(hp-expect_hp)<.0001)
    local card=Build.bonus(owner.build,'UG_012')
    assert(balance()-before==orb.amount*(10000+card*100+expected))
    local credited=balance()
    for seat=1,3 do
        ok,why=g.try_pickup(orb.id,seat)
        assert(not ok and why=='gone' and balance()==credited)
    end
    local team=f:records('XP_TEAM')
    local t=team[#team]
    assert(t.id==orb.id and tonumber(t.peril_bp)==expected and tonumber(t.card_percent)==card)
end
for _,v in ipairs({{120,200,0},{119.98,200,1},{80,200,2000},{40,200,4000},{1,200,4000},
                    {150,150,0},{59.73,100,27},{0,100,0},{1,0,0}}) do
    assert(Relics.peril_xp_basis_points(v[1],v[2])==v[3])
end
h[1].build.relics={RL_013=true,RL_018=true}
assert(Build.apply(h[1].build,'UG_012',1))
check_visit(1,60,0,15)
check_visit(1,40,2000,16,100)
check_visit(1,20,4000,15)
check_visit(2,1,0,16)
local prior=balance()
for _=1,25 do check_visit(1,59.73,27,15) end
assert(balance()-prior==25*4*(10000+700+27))
print('PASS living holder: 60/40/20 percent HP -> 0/20/40 percent XP at settlement. Three-way tie has one winner; at 20 HP the same shard heals to 21 but still earns +40%. Fractional +0.27% and UG_012 +7% retain every 0.0001 XP across 25 shards.')

local orb=drop()
pos(orb,1,45);pos(orb,2,200)
assert(g.try_pickup(orb.id,1))
g.leave_seat(1)
advance(12)
assert(not g.orbs()[1])
local team=f:records('XP_TEAM')
assert(team[#team].player=='2' and team[#team].id==orb.id and team[#team].peril_bp=='0')
print('PASS departed collector relinquishes an in-flight shard; remaining non-holder collects once without the original owner\'s bonus.')

h[2].build.relics={RL_013=true}
h[2].unit:set_hp(0);h[2].ghost=true;h[2].locked=true;h[2].ghost_unit=unit(0,0)
orb=drop()
pos(orb,2,0)
assert(g.try_pickup(orb.id,2))
team=f:records('XP_TEAM')
assert(team[#team].player=='2' and team[#team].peril_bp=='0')
local facts=f:records('RELIC_PERIL_XP')
assert(facts[#facts].living=='0')
g.finish_round();f.r=2;g.reset()
assert(balance()==0 and not g.has_relic(2,'RL_013') and not g.try_pickup(orb.id,2))
print('PASS a ghost keeps team base XP; new round clears both the relic and the entire fractional XP carry.')
