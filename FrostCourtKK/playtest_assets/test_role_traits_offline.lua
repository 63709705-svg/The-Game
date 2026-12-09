-- Four seats use the same rarity rolls and the same attack rolls in the production resolvers.
local fixture,unit=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Common=require 'mifa_common_upgrades'
local Progression=require 'mifa_progression'
local Roles=require 'mifa_roles'
local f=fixture(false)
local c=f.c
local orb,sun='CH_001','CH_002'
local heroes={}
local function select_seats(roles)
    for seat,role in ipairs(roles) do
        local hero=f:hero(seat)
        c.select_role(seat,role)
        assert(hero.build.role_id==role)
        heroes[seat]=hero
    end
end
select_seats({orb,sun,orb,sun})
assert(Roles.catalog[orb].trait.label:format(Roles.catalog[orb].trait.value)=='幸运 +2')
assert(Roles.catalog[sun].trait.label:format(Roles.catalog[sun].trait.value)=='闪避 +7%')
local function check_card(seat,id,before,after)
    local offer=assert(c.preview_upgrade(heroes[seat],id,1))
    assert(offer.before==before and offer.after==after)
end
check_card(1,'UG_013',2,4)
check_card(2,'UG_013',0,2)
check_card(3,'UG_004',0,4)
check_card(4,'UG_004',7,11)
assert(c.apply_upgrade(heroes[3],'UG_013',1) and c.apply_upgrade(heroes[4],'UG_004',1))
c.select_role(3,orb)
check_card(3,'UG_013',4,6)
check_card(4,'UG_004',11,15)
assert(Common.bonus(heroes[3].build,'UG_013')==2 and Common.bonus(heroes[4].build,'UG_004')==4)

local seq,drops=0,0
local rolls={700,674,999}
local growth=Progression.new(f.world,c,{pace='tuned',card_roll=function(lo,hi)
    assert(lo==0)
    if hi==5 then return 0 end
    assert(hi==999)
    seq=seq+1
    return rolls[(seq-1)%#rolls+1]
end})
local luck={2,0,4,0}
local tiers={{2,1,4},{1,1,3},{2,2,4},{1,1,3}}
local submit_level=dofile('playtest_assets/submit_level_card.lua')
for level=2,4 do
    while growth.state().level<level do
        drops=drops+1
        local drop=assert(growth.on_enemy_death({id=100+drops,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},0,0))
        f.t=f.t+1
        assert(growth.try_pickup(drop.id,1))
        for _=1,8 do f.t=f.t+1;growth.step() end
    end
    for seat=1,4 do
        local s=growth.choice_state(seat)
        if level==4 then
            assert(#s.choices==3)
            for i,card in ipairs(s.choices) do
                assert(card.luck==luck[seat] and card.roll==rolls[i] and card.tier==tiers[seat][i])
            end
            print(('DRAW P%d luck=%d rolls=700/674/999 tiers=%d/%d/%d'):format(seat,luck[seat],table.unpack(tiers[seat])))
        end
        assert(submit_level(growth,seat,s,s.choices[1].id))
    end
end
assert(seq==12)

local enemy=f:enemy(30,0)
local roll,draws=100,0
GameAPI={get_random_int=function(lo,hi)
    assert(lo==1 and hi==100)
    draws=draws+1
    return roll
end}
local function hit(seat,value,dodge,has_dodge)
    local h=heroes[seat]
    h.unit:set_hp(100)
    roll=value
    local before=draws
    local ok,why,key=c.melee(enemy,h,20,110)
    assert(ok and (why=='dodged')==dodge and h.unit:get_hp()==(dodge and 100 or 80))
    assert(draws-before==(has_dodge and 1 or 0))
    assert(not c.resolve(key,'melee',enemy,h,20,110))
    assert(draws-before==(has_dodge and 1 or 0))
    print(('HIT P%d roll=%d lost=%d'):format(seat,value,100-h.unit:get_hp()))
end
hit(1,7,false,false)
hit(2,7,true,true)
hit(2,8,false,true)
hit(3,7,false,false)
hit(4,11,true,true)
hit(4,12,false,true)
roll=100
local h=heroes[4]
assert(c.melee(enemy,h,1000,110) and h.death_recorded)
function h.unit:reborn(p) self.p,self.hp=p,50 end
assert(c.revive(h,h.unit:get_point()))
hit(4,11,true,true)
c.clear('reset')
f.r=f.r+1
f.t=0
select_seats({sun,orb,sun,orb})
enemy=f:enemy(30,0)
hit(3,7,true,true)
hit(4,7,false,false)
check_card(3,'UG_013',0,2)
check_card(4,'UG_013',2,4)
check_card(3,'UG_004',7,11)

local cap=Build.new(0,false,orb)
for _=1,3 do assert(Build.apply(cap,'UG_013',4)) end
assert(Common.bonus(cap,'UG_013')==24 and Build.effective_bonus(cap,'UG_013')==26 and not Build.preview(cap,'UG_013',1))
cap=Build.new(0,false,sun)
for _=1,6 do assert(Build.apply(cap,'UG_004',4)) end
assert(Common.bonus(cap,'UG_004')==72 and Build.effective_bonus(cap,'UG_004')==79 and not Build.preview(cap,'UG_004',1))
local legacy={UG_013=2,UG_004=1}
assert(Build.effective_bonus(legacy,'UG_013')==4 and Build.effective_bonus(legacy,'UG_004')==4)
-- A round built with an explicit role immediately has its passive, independent of the camp callback.
local fresh=fixture(false)
local owner=fresh.c.register_hero({id=1,role_id=sun,unit=unit(0,0),player={is_alive=function() return true end}})
assert(Build.effective_bonus(owner.build,'UG_004')==7)
print('PASS role traits, common-card previews and offer caps, same-role isolation, dodge receipts, revive, swapped roles and legacy card totals')
