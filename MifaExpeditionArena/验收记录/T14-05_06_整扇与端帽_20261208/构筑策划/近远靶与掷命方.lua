local fixture, _, point = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')

-- Each position has a real damageable combat actor. Only the SDK/unit boundary is simulated.
local function setup(spell)
    local f = fixture(true)
    local hero = f:hero(1)
    f.c.set_autocast(false)
    assert(f.c.apply_upgrade(hero, spell))
    return f, hero
end

do
    local f, hero = setup('SP_006')
    assert(f.c.apply_upgrade(hero, 'AU_014'))
    local near, far = {}, {}
    for i, xy in ipairs({{1,0}, {0,1}, {-1,0}, {0,-1}}) do
        near[i] = f:enemy(120 * xy[1], 120 * xy[2])
        far[i] = f:enemy(420 * xy[1], 420 * xy[2])
    end
    local first = assert(f.c.cast_spell(hero, 'SP_006'))
    f:step(4)
    local repeat_shots = {}
    for _, shot in ipairs(f.c.projectiles()) do
        if shot.ordinal == 2 then repeat_shots[shot.direction] = shot end
    end
    f:step(18)
    local volleys = f:records('CARDINAL_VOLLEY','SP_006')
    assert(#volleys == 2 and tonumber(volleys[2].tick) - tonumber(volleys[1].tick) == 4)
    assert(#f.c.projectiles() == 0)
    for i=1,4 do
        assert(first[i].hit_actor == near[i] and repeat_shots[i].hit_actor == near[i])
        assert(near[i].unit.hp == 10000-2*118 and far[i].unit.hp == 10000)
        print(('SP_006 dir=%d near=120 hp=%.2f hits=%d far=420 hp=%.2f hits=%d volleys=0,4'):format(
            i, near[i].unit.hp, near[i].hits, far[i].unit.hp, far[i].hits))
    end
end

do
    local f, hero = setup('SP_011')
    local targets = {}
    for i,x in ipairs({150, 400, 680, 1000}) do targets[i] = f:enemy(x, 0) end
    local arrow = assert(f.c.cast_spell(hero, 'SP_011', targets[3]))
    f:step(18)
    local hits = f:records('DAMAGE_APPLIED','SP_011')
    assert(#hits == 3 and #f.c.projectiles() == 0 and arrow.x == 900)
    for i=1,3 do
        assert(tonumber(hits[i].target) == targets[i].id and targets[i].hits == 1 and targets[i].unit.hp == 9860)
    end
    assert(targets[4].unit.hp == 10000 and targets[4].hits == 0)
    print('SP_011 targets=150,400,680,1000 hp=9860,9860,9860,10000 endpoint_cm='..arrow.x..
        ' hit_ticks='..hits[1].tick..','..hits[2].tick..','..hits[3].tick)
end

-- Reproduce two distinct faces using fixed Lua 5.4 seeds at the synchronized RNG boundary.
-- The cast, single draw, face multipliers, hit tests and health deductions use the production path.
for _, face in ipairs({1,6}) do
    local seed
    for i=1,100 do
        math.randomseed(i)
        if math.random(1,6) == face then seed = i;break end
    end
    assert(seed)
    math.randomseed(seed)
    local count=0
    GameAPI=GameAPI or {}
    GameAPI.get_random_int=function(lo, hi)
        count=count+1
        return math.random(lo, hi)
    end
    local f, hero = setup('SP_023')
    local radius=140*(80+8*(face-1))/100
    local damage=140*(30+20*face)/100
    local center=f:enemy(360,0)
    local edge=f:enemy(360,radius)
    local outside=f:enemy(360,radius+0.1)
    local die=assert(f.c.cast_spell(hero,'SP_023'))
    f:step(12)
    -- The synchronized facing conversion can put the actual landing a fraction of a micrometre off axis.
    center.unit.p=point(die.x,die.y)
    edge.unit.p=point(die.x,die.y+radius)
    outside.unit.p=point(die.x,die.y+radius+0.1)
    f:step(6)
    assert(count == 1 and die.face == face and die.radius == radius and die.damage == damage)
    assert(center.unit.hp == 10000-damage and edge.unit.hp == 10000-damage and outside.unit.hp == 10000,
        ('face=%d xy=%.10f,%.10f radius=%.2f hp=%.2f,%.2f,%.2f'):format(face,die.x,die.y,radius,center.unit.hp,edge.unit.hp,outside.unit.hp))
    print(('SP_023 seed=%d face=%d damage=%.2f radius=%.2f center=%.2f edge=%.2f outside=%.2f'):format(
        seed,face,damage,radius,center.unit.hp,edge.unit.hp,outside.unit.hp))
end
