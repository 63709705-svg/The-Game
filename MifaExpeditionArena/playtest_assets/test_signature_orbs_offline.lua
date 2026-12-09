-- Compare signatures on the same owned spells using production casts, collision and HP.
local fixture,unit=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression=require 'mifa_progression'
local f=fixture(true,6200)
local c=f.c
c.set_autocast(false)
local hunter,lamp='CH_001','CH_002'
local roles={hunter,lamp,hunter,lamp}
local origins={0,1800,-1800,3600}
local heroes={}
for seat,role in ipairs(roles) do
    local hero=c.register_hero{id=seat,role_id=role,unit=unit(origins[seat],0),player={is_alive=function() return true end}}
    heroes[seat]=hero
    assert(c.apply_upgrade(hero,role==hunter and 'SP_018' or 'SP_003'))
    assert(c.apply_upgrade(hero,'SP_007'))
end
local function equal(actual,expected)
    assert(math.abs(actual-expected)<1e-7,('%.8f expected %.8f'):format(actual,expected))
end
local make_fx=y3.particle.create
local impact_scales={}
y3.particle.create=function(options)
    if options.height==80 then impact_scales[#impact_scales+1]=options.scale end
    return make_fx(options)
end
local function resolve(shot)
    for _=1,20 do
        if shot.resolved then return end
        f:step(1)
    end
    assert(shot.resolved,'unresolved shot '..shot.id)
end
local function projectile(shot,radius)
    equal(shot.radius,radius)
    equal(shot.effect.options.scale,.22*radius/40)
    equal(shot.impact_scale,.65*radius/40)
end
local function tangent(seat,radius,offset,expect_side)
    local x=origins[seat]
    local aim=f:enemy(x+480,0,100)
    local side=f:enemy(x+120,offset,100)
    local start=#impact_scales
    local shot=assert(c.cast_spell(heroes[seat],'SP_003',aim))
    projectile(shot,radius)
    resolve(shot)
    assert(shot.hit_actor==(expect_side and side or aim))
    equal(100-side.unit:get_hp(),expect_side and 10 or 0)
    equal(100-aim.unit:get_hp(),expect_side and 0 or 10)
    assert(#impact_scales==start+1)
    equal(impact_scales[start+1],.65*radius/40)
    c.remove(aim,'test')
    c.remove(side,'test')
end
for seat,role in ipairs(roles) do
    local radius=role==hunter and 50 or 40
    for _,offset in ipairs({40,40.01,50,50.01}) do tangent(seat,radius,offset,offset<=radius) end
end
print('PASS four seats both owning the orb: Wen hits 40 / 40.01 / 50 cm and misses 50.01; He hits 40 and misses 40.01 / 50 / 50.01')

local growth=Progression.new(f.world,c,{card_roll=function() return 0 end})
for n,kind in ipairs({'EN_001','EN_005'}) do
    local drop=assert(growth.on_enemy_death({id=900+n,team='enemy',kind=kind,round=f.r,life=1,death_recorded=true},0,0))
    f.t=f.t+1
    assert(growth.try_pickup(drop.id,1))
    for _=1,8 do f.t=f.t+1;growth.step() end
end
assert(growth.state().level==2)
for seat,role in ipairs(roles) do
    local s=growth.choice_state(seat)
    assert(s.level==2 and #s.choices==3)
    local card=s.choices[2]
    local spell=role==hunter and 'SP_003' or 'SP_018'
    assert(card.id=='UG_007' and card.spell_id==spell and card.unit=='厘米' and card.delta==12)
    equal(card.before,role==hunter and 50 or 296.59)
    equal(card.after,role==hunter and 54.8 or 323.35)
    assert(growth.submit(seat,f.r,s.batch_id,s.reward_id,seat==1 and 'UG_007' or 'UG_008','ui'))
end
assert(not growth.paused() and #f:records('CHOICE_APPLIED')==4)
local radii={54.8,40,50,40}
local solar_radii={249.76,296.59,223,296.59}
for seat,radius in ipairs(radii) do
    local expanded=seat==1
    equal(c.spell_stats(heroes[seat],'SP_003').radius,radius)
    equal(c.spell_stats(heroes[seat],'SP_018').radius,solar_radii[seat])
    assert((heroes[seat].build.UG_007 or 0)==(expanded and 1 or 0))
    tangent(seat,radius,radius,true)
    tangent(seat,radius,radius+.01,false)
    local mark=assert(c.cast_spell(heroes[seat],'SP_007'))
    local mark_radius=expanded and 190.4 or 170
    equal(mark.radius,mark_radius)
    local trigger=f:enemy(mark.x,mark.y,100)
    local inside=f:enemy(mark.x,mark.y+mark_radius-.01,100)
    local outside=f:enemy(mark.x,mark.y+mark_radius+.01,100)
    f:step(1)
    equal(trigger.unit:get_hp(),80)
    equal(inside.unit:get_hp(),80)
    equal(outside.unit:get_hp(),100)
    c.remove(trigger,'test')
    c.remove(inside,'test')
    c.remove(outside,'test')
end
print('PASS shared level 2 previews 50 -> 54.8 for both Wen and 296.59 -> 323.35 for both He; only seat 1 selects size; real orb radii 54.8 / 40 / 50 / 40 and mark radii 190.4 / 170 / 170 / 170')

for seat,radius in ipairs(radii) do
    local hero,x=heroes[seat],origins[seat]
    assert(c.apply_upgrade(hero,'AU_008'))
    local anchor=f:enemy(x+180,0,100)
    local forward=f:enemy(x+510,0,100)
    local flank=f:enemy(x+130,-240,100)
    local parent=assert(c.cast_spell(hero,'SP_003',anchor))
    resolve(parent)
    assert(parent.hit_actor==anchor and anchor.unit:get_hp()==90)
    local child_radius=radius*.75
    local children={}
    for _,child in ipairs(c.projectiles()) do
        if child.parent==parent.id then
            assert(child.source==hero and child.generation==1)
            projectile(child,child_radius)
            children[child.aim]=child
        end
    end
    assert(children[forward.id] and children[flank.id])
    -- Add the two probe targets after the children choose their paths.
    local outside=f:enemy(x+260,child_radius+.01,100)
    local on_edge=f:enemy(x+350,child_radius,100)
    local start=#impact_scales
    f:step(20)
    assert(children[forward.id].hit_actor==on_edge and children[flank.id].hit_actor==flank)
    equal(on_edge.unit:get_hp(),95)
    equal(flank.unit:get_hp(),95)
    equal(outside.unit:get_hp(),100)
    equal(forward.unit:get_hp(),100)
    assert(#c.projectiles()==0 and #impact_scales==start+2)
    equal(impact_scales[start+1],.65*child_radius/40)
    equal(impact_scales[start+2],.65*child_radius/40)
    for _,a in ipairs({anchor,forward,flank,outside,on_edge}) do c.remove(a,'test') end
end
print('PASS split children take 75% of their owner’s actual radius: 41.1 / 30 / 37.5 / 30 cm; real contact damage 5 with matching projectile and impact FX scale')

c.select_role(1,lamp)
assert(c.apply_upgrade(heroes[1],'SP_003'))
tangent(1,40,40.01,false)
assert(c.apply_upgrade(heroes[1],'UG_007',2))
tangent(1,44.8,44.8,true)
tangent(1,44.8,44.81,false)
equal(c.spell_stats(heroes[3],'SP_003').radius,50)
print('PASS seat 1 switching from Wen to He and relearning the orb resets to 40 cm, then grows to 44.8 with a fresh +12%; seat 3 retains 50 cm')
