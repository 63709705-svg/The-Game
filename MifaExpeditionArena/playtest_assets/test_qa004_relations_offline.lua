-- Independent encounters share the real cast, contacts, HP writer and death/element receipts.
local fixture, _, point = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Combat = require 'mifa_combat'
local Build = require 'mifa_spell_build'
local authored = require 'mifa_build_config_data'
local loader = require 'mifa_build_config_loader'

local function room(mode)
    local f=fixture(true)
    -- Configure the new combat before registering actors or stepping the SDK clock.
    local input={}
    for k,v in pairs(authored) do input[k]=v end
    input.friendly_fire=mode
    f.world.friendly_fire=loader.load(input).friendly_fire
    assert(f.world.friendly_fire==(mode~=false))
    f.c=Combat.new(f.world)
    f.c.set_autocast(false)
    return f,f:hero(1),f:hero(2),f:enemy(360,0,1000)
end
local function close(a,b)
    assert(math.abs(a-b)<1e-6,('got %.9f, expected %.9f'):format(a,b))
end
local function move(a,x,y) a.unit.p=point(x,y) end
local function attune(c,owner,spell)
    while Build.spell_level(owner.build,spell)<7 do assert(c.apply_upgrade(owner,spell)) end
    assert(Build.attune(owner.build,spell,7,'EL_1'))
end
local function damage(f,actor)
    local found={}
    for _,e in ipairs(f:records('DAMAGE_APPLIED')) do
        if e.target==tostring(actor.id) then found[#found+1]=e end
    end
    return found
end
local function expect_hit(f,owner,target,loss,ratio,id)
    local hits=damage(f,target)
    if loss==0 then assert(#hits==0 and target.hits==0);return end
    assert(#hits==1 and target.hits==1 and hits[1].source==tostring(owner.id))
    assert(hits[1].target==tostring(target.id) and hits[1].key==id)
    close(tonumber(hits[1].hp_loss),loss)
    close(tonumber(hits[1].friendly_multiplier),ratio)
end
local function report(mode,spell,scenario,src,ally,enemy,casts,contacts,activator)
    print(('QA004 mode=%s spell=%s scenario=%s owner_hp=%.3f ally_hp=%.3f enemy_hp=%.3f owner_hits=%d ally_hits=%d enemy_hits=%d cast=%s receipts=%s activator=%s')
        :format(mode==nil and 'default' or (mode and 'on' or 'off'),spell,scenario,
            src.unit:get_hp(),ally.unit:get_hp(),enemy.unit:get_hp(),src.hits,ally.hits,enemy.hits,
            tostring(casts),contacts,activator or '-'))
end
local function orb(mode,scenario)
    local enabled=mode~=false
    local f,h,mate,mob=room(mode)
    attune(f.c,h,'SP_003')
    move(mate,120,scenario=='clear' and 400 or 0)
    if scenario=='ghost' then assert(f.c.set_ghost(mate,true)) end
    if scenario=='immune' then mate.unit.flags['无敌']=true end
    local lethal=scenario=='lethal'
    if lethal then mate.unit:set_hp(1);mob.unit:set_hp(1) end
    local before_ally,before_enemy=mate.unit:get_hp(),mob.unit:get_hp()
    local deaths={ally=0,enemy=0}
    f.world.on_hero_death=function(a) assert(a==mate); deaths.ally=deaths.ally+1 end
    f.world.on_enemy_death=function(a) assert(a==mob); deaths.enemy=deaths.enemy+1 end
    assert(not f.c.cast(h,mate) and not f.c.cast(h,h))
    local shot=assert(f.c.cast_spell(h,'SP_003',mob))
    assert(shot.target==mob and shot.snapshot.element1=='EL_1')
    for _=1,16 do if not shot.resolved then f:step(1) end end
    local intercepted=enabled and (scenario=='intercept' or lethal)
    local target=intercepted and mate or mob
    local ally_loss=intercepted and math.min(before_ally,shot.damage*.1) or 0
    local enemy_loss=intercepted and 0 or math.min(before_enemy,shot.damage)
    assert(shot.resolved and shot.hit_actor==target and #f.c.projectiles()==0,
        ('SP_003 mode=%s case=%s target=%s expected=%d hp(self/ally/enemy)=%.3f/%.3f/%.3f')
            :format(tostring(mode),scenario,tostring(shot.hit_actor and shot.hit_actor.id),target.id,
                    h.unit:get_hp(),mate.unit:get_hp(),mob.unit:get_hp()))
    close(h.unit:get_hp(),100);close(mate.unit:get_hp(),before_ally-ally_loss);close(mob.unit:get_hp(),before_enemy-enemy_loss)
    expect_hit(f,h,h,0);expect_hit(f,h,mate,ally_loss,.1,shot.key);expect_hit(f,h,mob,enemy_loss,1,shot.key)
    assert(#f:records('FRIENDLY_FIRE')==(intercepted and 1 or 0))
    assert(#f.c.elements.state(mate).burns==0 and #f.c.elements.state(h).burns==0)
    local burns=f.c.elements.state(mob).burns
    assert(#burns==(not intercepted and not lethal and 1 or 0))
    if #burns>0 then assert(burns[1].source_id==1 and burns[1].spell=='SP_003') end
    if lethal then
        local died=f:records('UNIT_DIED')
        assert(#died==1 and died[1].target==tostring(target.id) and died[1].source=='1' and died[1].key==shot.key)
        assert(deaths.ally==(intercepted and 1 or 0) and deaths.enemy==(intercepted and 0 or 1))
    else assert(deaths.ally==0 and deaths.enemy==0) end
    local ok,why=f.c.resolve(shot.key,'spell',h,target,shot.damage)
    assert(not ok and why=='duplicate' and #f:records('DAMAGE_APPLIED')==1)
    report(mode,'SP_003',scenario,h,mate,mob,shot.key,('p1>t%d;enemy_burn=%d;death_credit=%d'):format(target.id,#burns,lethal and 1 or 0))
end

local function armored_critical(mode)
    local f,h,mate,mob=room(mode)
    assert(f.c.apply_upgrade(h,'UG_009',1) and f.c.apply_upgrade(mate,'UG_003',1))
    h.build.relics={RL_024=true}
    h.unit:set_hp(50)
    move(mate,120,0)
    local draws=0
    local saved_api=GameAPI
    GameAPI={get_random_int=function(lo,hi)
        assert(lo==1 and hi==100);draws=draws+1;return 1
    end}
    local shot=assert(f.c.cast_spell(h,'SP_003',mob))
    for _=1,16 do if not shot.resolved then f:step(1) end end
    GameAPI=saved_api
    local target=mode and mate or mob
    assert(shot.hit_actor==target and draws==1)
    local e=assert(damage(f,target)[1])
    assert(e.critical=='1' and e.crit_roll=='1' and e.source=='1' and e.key==shot.key)
    local armor=mode and Build.effective_bonus(mate.build,'UG_003') or 0
    if mode then assert(armor>0) end
    local direct=shot.damage*1.5
    local expected=direct*.99^armor*(mode and .1 or 1)
    close(tonumber(e.armor),armor);close(tonumber(e.direct),direct);close(tonumber(e.hp_loss),expected)
    local heals=f:records('RELIC_CRIT_HEAL')
    local hp_gain=mode and 0 or expected*.003
    close(h.unit:get_hp(),50+hp_gain);close(mate.unit:get_hp(),100-(mode and expected or 0))
    close(mob.unit:get_hp(),1000-(mode and 0 or expected))
    assert(#heals==(mode and 0 or 1))
    if not mode then
        assert(heals[1].key==shot.key and heals[1].player=='1' and heals[1].target==tostring(mob.id))
        close(tonumber(heals[1].restored),hp_gain)
    end
    print(('QA004 mode=%s spell=SP_003 scenario=armored_crit target=%d armor=%g direct=%g hp_loss=%.9f caster_heal=%.6f draws=%d'):format(
        mode and 'on' or 'off',target.id,armor,direct,expected,hp_gain,draws))
end
local function blast(mode,spell,timeout)
    local f,h,mate,mob=room(mode)
    attune(f.c,h,spell)
    local g=assert(f.c.cast_spell(h,spell))
    local mark=spell=='SP_007'
    local node=not mark and g.nodes[1]
    local x,y=mark and g.x or node.tx,mark and g.y or node.ty
    move(h,x,y);move(mate,x,y);move(mob,x+1000,y)
    local trigger=0
    if mark then
        if not mode then
            local record=f.world.record
            f.world.record=function(name,body)
                record(name,body)
                if name=='AREA_PULSE' then
                    local ok,reason=f.c.area_hit(g,g.pulse,mate,g.damage)
                    assert(not ok and reason=='ineligible' and not (g.hit_pulses and g.hit_pulses[mate.id]))
                end
            end
        end
        f:step(timeout and g.expires-f.t-1 or 2)
        assert(not g.triggered and #f:records('AREA_PULSE')==0)
        if timeout then
            assert(g.radius>g.trigger)
            move(mob,x+(g.radius+g.trigger)/2,y)
        else
            move(mob,x,y);trigger=mob.id
        end
        f:step(1)
        local pulses=f:records('AREA_PULSE',spell)
        assert(#pulses==1 and pulses[1].reason==(timeout and 'timeout' or 'contact'))
        assert(tonumber(pulses[1].activator)==trigger)
    else
        move(mob,x,y);f:step(node.total)
        assert(#f:records('HEXBOMB_IMPACT',spell)==1 and g.impacts==1)
    end
    local base=mark and g.damage or node.damage
    local ally_loss=mode and base*.1 or 0
    close(h.unit:get_hp(),100);close(mate.unit:get_hp(),100-ally_loss);close(mob.unit:get_hp(),1000-base)
    local function hitkey(target)
        if mark then return ('r%d.a%d.p1.t%d'):format(f.r,g.id,target.id) end
        return node.key..'.t'..target.id
    end
    expect_hit(f,h,h,0);expect_hit(f,h,mate,ally_loss,.1,hitkey(mate));expect_hit(f,h,mob,base,1,hitkey(mob))
    assert(#f:records('FRIENDLY_FIRE')==(mode and 1 or 0))
    assert(#f.c.elements.state(mate).burns==0 and #f.c.elements.state(h).burns==0)
    local burns=f.c.elements.state(mob).burns
    assert(#burns==1 and burns[1].source_id==1 and burns[1].spell==spell)
    local n=#f:records('DAMAGE_APPLIED')
    assert(not f.c.resolve(hitkey(mob),'spell',h,mob,base) and #f:records('DAMAGE_APPLIED')==n)
    f:step(2);assert(#f:records('DAMAGE_APPLIED')==n)
    report(mode,spell,mark and (timeout and 'timeout' or 'contact') or 'impact',h,mate,mob,g.id,
        ('p1>t%d;ally_hits=%d;enemy_burn=%d'):format(mob.id,mate.hits,#burns),trigger)
end

orb(nil,'intercept')
for _,mode in ipairs({true,false}) do
    for _,scenario in ipairs({'clear','intercept','ghost','immune','lethal'}) do orb(mode,scenario) end
    blast(mode,'SP_007',false)
    blast(mode,'SP_007',true)
    blast(mode,'SP_009',false)
    armored_critical(mode)
end
print('QA004 PASS 19 encounters')
