-- Exercise production healing paths using the regular combat and progression unit fixtures.
local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Relics=require 'mifa_relics'
local Potions=require 'mifa_potions'
local Build=require 'mifa_spell_build'
local function near(actual,expected,label)
    assert(math.abs(actual-expected)<.000001,('%s: %.8f vs %.8f'):format(label,actual,expected))
end
for objectives=0,2 do
    local f=fixture(true)
    local c=f.c
    c.set_autocast(false)
    local h,ally,other=f:hero(1),f:hero(2,500,0),f:hero(3,600,0)
    local g=require('mifa_progression').new(f.world,c,{choices=false,potions=true})
    local face,seed=1,0
    GameAPI={get_random_int=function(a,b) assert(a==1 and b==100);return face end}
    y3.math={get_random_seed=function()return seed end}
    h.build.relics={RL_007=true,RL_009=true,RL_014=true,RL_018=true,RL_024=true}
    ally.build.relics={RL_007=true,RL_012=true}
    local function success(id)
        local receipt={event=id,round=f.r,tick=f.t}
        g.on_event_success(receipt)
        g.on_event_success(receipt)
    end
    if objectives>0 then success('EV_002') end
    assert(Relics.healing_bonus(h.build)==0)
    h.build.relics.RL_012=true
    if objectives==2 then success('EV_001') end
    assert(Relics.healing_bonus(h.build)==30*objectives)
    assert(Relics.healing_bonus(ally.build)==30*objectives and Relics.healing_bonus(other.build)==0)

    local factor=1+.3*objectives
    local next_id=800
    local function potion(missing,role,grow)
        h.role_id=role or 'CH_001'
        h.build.relics.RL_008=grow
        next_id=next_id+1
        local enemy={id=next_id,life=1,round=f.r,team='enemy',kind='EN_001',death_recorded=true,last_source=1}
        seed=0
        while Potions.roll(seed,f.r,enemy.id,1)>50 do seed=seed+1 end
        assert(g.on_enemy_death(enemy,0,0))
        assert(not g.on_enemy_death(enemy,0,0))
        local bottle=assert(g.potions()[1])
        h.unit.p=point(bottle.x,bottle.y)
        local before_max=h.unit:get_attr('最大生命')
        h.unit:set_hp(before_max-missing)
        ally.unit:set_hp(35)
        other.unit:set_hp(98)
        f.t=f.t+1
        assert(g.try_pickup_potion(bottle.id,1))
        for seat=1,3 do assert(not g.try_pickup_potion(bottle.id,seat)) end
        local actual=h.unit:get_hp()-(before_max-missing)
        local base=role=='CH_012' and 24 or 20
        near(actual,math.min(missing,base*factor),'potion HP')
        near(ally.unit:get_hp()-35,actual/2,'second dual holder HP')
        near(other.unit:get_hp()-98,math.min(2,actual/2),'non-holder share cap')
        near(h.unit:get_attr('最大生命')-before_max,grow and 40 or 0,'max HP')
        local order={}
        for _,event in ipairs(f.events) do
            if event.id==bottle.id and (event.event=='POTION_PICKUP' or event.event=='POTION_SHARE' or event.event=='POTION_MAX') then
                order[#order+1]=event.event
                if event.event=='POTION_SHARE' then near(tonumber(event.requested),actual/2,'shared request') end
            end
        end
        assert(table.concat(order,',')=='POTION_PICKUP,POTION_SHARE,POTION_SHARE'..(grow and ',POTION_MAX' or ''))
        return actual
    end
    local regular=potion(60)
    local capped=potion(10)
    local healer_role=potion(60,'CH_012')
    h.role_id='CH_001'
    h.unit.p=point(0,0)

    assert(c.apply_upgrade(h,'UG_004',1))
    assert(c.apply_upgrade(h,'UG_009',1))
    local foe=f:enemy(50,0,200)
    h.unit:set_hp(40)
    local ok,why,key=c.melee(foe,h,40,150)
    assert(ok and why=='dodged')
    local dodge=h.unit:get_hp()-40
    near(dodge,8*factor,'dodge')
    assert(not c.resolve(key,'melee',foe,h,40,150))
    h.unit:set_hp(40)
    assert(c.resolve('echo_crit','spell',h,foe,200))
    near(foe.unit:get_hp(),0,'actual critical HP loss')
    local crit=h.unit:get_hp()-40
    near(crit,.6*factor,'critical drain')
    assert(not c.resolve('echo_crit','spell',h,foe,200))
    h.unit:set_hp(40)
    local shard=Relics.on_shard_pickup(h,'echo.hit',f.world.record)
    near(shard,factor,'shard')
    face=100
    near(Relics.on_shard_pickup(h,'echo.miss',f.world.record),0,'missed shard')
    near(h.unit:get_hp(),40+factor,'HP after missed shard')
    h.unit:set_hp(40)
    Relics.on_level(h,2)
    Relics.on_level(h,2)
    local level=h.unit:get_hp()-40
    near(level,10*factor,'one level')
    h.unit:set_hp(40)
    h.regen,h.regen_ticks=2,0
    f:step(Build.hz)
    local regen=h.unit:get_hp()-40
    near(regen,2*factor,'one second regen')
    local full=potion(0,nil,true)
    print(('MEASURE objectives=%d potion=%.3f shared=%.3f capped=%.3f capped_share=%.3f CH012=%.3f dodge=%.3f critical=%.3f shard=%.3f level=%.3f regen=%.3f full=%.3f full_share=0 max_gain=40')
        :format(objectives,regular,regular/2,capped,capped/2,healer_role,dodge,crit,shard,level,regen,full))
    g.reset()
    assert(Relics.healing_bonus(h.build)==0 and not h.build.relic_objectives and h.unit:get_attr('最大生命')==100)
end
print('PASS 0/1/2 objectives, retroactive grants, all six direct healing sources, CH_012 role base, capped dual-holder shares, full HP +40 max last, duplicate receipt/claim/level/hit and run reset.')

-- Exercise the level-heal recorder through real kills, pickup travel and the team-level boundary.
do
    local f=fixture(true)
    local h=f:hero(1)
    f.c.set_autocast(false)
    local g=require('mifa_progression').new(f.world,f.c,{choices=false,card_roll=function() return 0 end})
    h.build.relics={RL_012=true,RL_014=true,RL_018=true}
    g.on_event_success({event='EV_002',round=1,tick=0})
    local roll=100
    GameAPI.get_random_int=function() return roll end
    local orb
    f.world.on_enemy_death=function(enemy)
        orb=assert(g.on_enemy_death(enemy,0,0))
    end
    local function collect(i)
        local foe=f:enemy(0,0,1)
        assert(f.c.resolve('fixture.sync05.kill'..i,'spell',h,foe,1))
        h.unit.p=point(orb.x,orb.y)
        f.t=f.t+1
        assert(g.try_pickup(orb.id,1))
        for _=1,8 do f.t=f.t+1;g.step() end
        assert(not g.try_pickup(orb.id,1))
    end
    h.unit:set_hp(95.5)
    local i=0
    while g.state().level==1 do
        i=i+1;assert(i<=20);collect(i)
    end
    local row=assert(f:records('RELIC_LEVEL_HEAL')[1])
    local function check(e,base,applied,overflow)
        near(tonumber(e.heal_base),base,'base')
        near(tonumber(e.heal_multiplier),1.3,'multiplier')
        near(tonumber(e.heal_requested),base*1.3,'requested')
        near(tonumber(e.heal_restored),applied,'restored')
        near(tonumber(e.heal_overflow),overflow,'overflow')
    end
    assert(row.player=='1' and row.level=='2' and h.unit:get_hp()==100)
    check(row,10,4.5,8.5)
    Relics.on_level(h,2,f.world.record)
    assert(#f:records('RELIC_LEVEL_HEAL')==1)
    check(f:records('RELIC_SHARD_HEAL')[1],0,0,0)
    h.unit:set_hp(99.75)
    roll=1
    collect(i+1)
    local shards=f:records('RELIC_SHARD_HEAL')
    local shard=shards[#shards]
    check(shard,1,.25,1.05)
    assert(h.unit:get_hp()==100)
    print(('SYNC05_HEAL_RELIC level=%s base=%s multiplier=%s requested=%s restored=%s overflow=%s shard_requested=%s shard_restored=%s shard_overflow=%s')
        :format(row.level,row.heal_base,row.heal_multiplier,row.heal_requested,row.heal_restored,row.heal_overflow,
            shard.heal_requested,shard.heal_restored,shard.heal_overflow))
end
