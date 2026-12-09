-- Fixed catalogue expectations are compared to cast footprints, HP loss and conditional armor.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local sun,orb,solar='CH_002','CH_001','SP_018'
GameAPI={get_random_int=function(lo,hi) assert(lo==1 and hi==100);return 100 end}

local function near(actual,expected,label)
    assert(math.abs(actual-expected)<1e-7,('%s: actual %.9f expected %.9f'):format(label,actual,expected))
end
local function hero(f,seat,role)
    return f.c.register_hero({id=seat,role_id=role,unit=unit(0,800*seat-2000),
        player={is_alive=function() return true end}})
end
local function add_shooter(f)
    f.c.set_autocast(false)
    return f.c.register_enemy(unit(1600,0),'EN_005',1000)
end
local function grant_guard(f,holder)
    local card=assert(f.c.preview_upgrade(holder,'AU_044'))
    assert(card.name=='灯障' and card.spell_id==solar and card.before==0 and card.after==20)
    assert(f.c.apply_upgrade(holder,'AU_044') and not f.c.preview_upgrade(holder,'AU_044'))
end
local function enlarge(f,holder,before,after)
    local card=assert(f.c.preview_upgrade(holder,'UG_007',2))
    assert(card.name=='扩术' and card.unit=='厘米' and card.spell_id==holder.build.starter_spell and card.delta==12)
    near(card.before,before,'size card before')
    near(card.after,after,'size card after')
    assert(f.c.apply_upgrade(holder,'UG_007',2))
    near(f.c.spell_stats(holder).radius,after,'size card applied')
end
local function check_edges(f,shooter,holder,radius,guard,stage)
    local c=f.c
    local stats=c.spell_stats(holder,solar)
    near(stats.radius,radius,'solar build radius')
    assert(stats.damage==51 and stats.frequency==1.8 and stats.lamp_guard_armor==guard)
    local y=holder.unit:get_point():get_y()
    local enemy=f:enemy(radius,y,1000)
    local losses={}
    for offset=0,1 do
        enemy.unit.p=point(radius+offset,y)
        local before=enemy.unit:get_hp()
        local zone=assert(c.cast_spell(holder,solar))
        near(zone.radius,radius,'pulse radius')
        near(zone.effects[1].options.scale*101,radius,'visible boundary radius')
        local pulse_loss=before-enemy.unit:get_hp()
        near(pulse_loss,offset==0 and 51 or 0,'pulse HP loss')
        local hp=holder.unit:get_hp()
        local key=('r%d.v%d.%d'):format(f.r,shooter.id,shooter.issued_ranged+1)
        assert(c.open_ranged(shooter,key) and c.ranged(shooter,holder,40,key))
        local armor=offset==0 and guard or 0
        local impact_loss=hp-holder.unit:get_hp()
        near(impact_loss,40*.99^armor,'ranged HP loss')
        holder.unit:set_hp(hp)
        losses[#losses+1]=impact_loss
    end
    c.remove(enemy,'edge_checked')
    print(('MEASURE %s P%d %s radius=%.2f outer=%.2f pulse_loss=51/0 ranged_loss=%.6f/%.6f')
        :format(stage,holder.id,holder.role_id,radius,radius+1,losses[1],losses[2]))
end

-- Normal play, four identical choices. One extra size card and two guards have distinct owners.
local same=fixture(false)
local shooter=add_shooter(same)
local party={}
for seat=1,4 do party[seat]=hero(same,seat,sun) end
grant_guard(same,party[1])
grant_guard(same,party[3])
enlarge(same,party[3],296.59,323.35)
for seat,holder in ipairs(party) do
    check_edges(same,shooter,holder,seat==3 and 323.35 or 296.59,(seat==1 or seat==3) and 20 or 0,'four_sun')
end
same.c.clear('reset')

-- In an expanded room both roles learn each other's spell. Only the role's own spell gets its signature.
local mixed=fixture(true)
local c=mixed.c
shooter=add_shooter(mixed)
for seat,role in ipairs({sun,orb,sun,orb}) do
    local holder=hero(mixed,seat,role)
    party[seat]=holder
    local other=role==sun and 'SP_003' or solar
    local card=assert(c.preview_upgrade(holder,other))
    assert(card.category=='new_spell' and card.before==0 and card.after==1 and c.apply_upgrade(holder,other))
    grant_guard(mixed,holder)
end
enlarge(mixed,party[1],296.59,323.35)
enlarge(mixed,party[2],50,54.8)
local radii={323.35,249.76,296.59,223}
local orb_radii={44.8,54.8,40,50}
for seat,holder in ipairs(party) do
    near(c.spell_stats(holder,'SP_003').radius,orb_radii[seat],'orb radius after mutual learning')
    check_edges(mixed,shooter,holder,radii[seat],20,'mixed_learning')
end

local returning=party[1]
local y=returning.unit:get_point():get_y()
local killer=mixed:enemy(20,y,1000)
assert(c.melee(killer,returning,1000,60) and returning.death_recorded and not c.cast_spell(returning,solar))
c.remove(killer,'revive_check')
returning.unit.reborn=function(self,p) self.p,self.hp=p,100 end
assert(c.revive(returning,point(0,y)) and returning.life==2)
check_edges(mixed,shooter,returning,323.35,20,'revived')
assert(c.leave_seat(1,'test') and not c.cast_spell(returning,solar))
check_edges(mixed,shooter,party[2],249.76,20,'ally_left')
c.clear('reset')
mixed.r=mixed.r+1
mixed.t=0
shooter=add_shooter(mixed)
local fresh=hero(mixed,1,sun)
assert(c.preview_upgrade(fresh,'AU_044') and not c.cast_spell(returning,solar))
check_edges(mixed,shooter,fresh,296.59,0,'new_round')
print('PASS four equal and mixed roles, mutual learning, card previews, actual pulse and armor at the edge and 1 cm outside, rescue, departure and fresh round')
