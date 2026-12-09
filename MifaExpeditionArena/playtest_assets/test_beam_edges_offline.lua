-- Exercise the production target filter, damage receipts and lock teardown on
-- the 20 Hz battle clock. Only engine objects and the clock are simulated.
local fixture, unit, point = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local spell = 'SP_001'
local create_particle = y3.particle.create
function y3.particle.create(options)
    local effect = create_particle(options)
    effect.mid, effect.facing = options.target, options.angle
    function effect:set_point(p) self.mid=p end
    function effect:set_scale(x,y,z) self.scale={x,y,z} end
    function effect:set_facing(deg) self.facing=deg end
    return effect
end

local function teach(world, hero)
    assert(world.c.apply_upgrade(hero, spell))
end
local function receipts(world)
    return world:records('DAMAGE_APPLIED', spell)
end

local trial = fixture(false)
local trial_owner = trial:hero(1)
assert(not trial.c.apply_upgrade(trial_owner, spell))
assert(not trial.c.cast_spell(trial_owner, spell))
local filtered = fixture(true)
local owner = filtered:hero(1)
local ally = filtered:hero(2, 20, 0)
local seal = filtered.c.register_objective(unit(40,0), 'seal', 1000)
local shielded = filtered:enemy(50,0)
shielded.unit.flags['无敌'] = true
teach(filtered,owner)
local far = filtered:enemy(750.01,0)
assert(not filtered.c.cast_spell(owner,spell))
assert(not filtered.c.beam.current(owner))
local first = filtered:enemy(750,0,1000)
local equal = filtered:enemy(0,750,1000)
filtered.c.set_autocast(false)
filtered:step(1)
local lock = assert(filtered.c.cast_spell(owner,spell))
assert(lock.target==first and first.id<equal.id)
assert(not filtered.c.beam.current(ally) and far.hits==0 and shielded.hits==0 and seal.hits==0)
assert(ally.unit:get_hp()==100)
local hits = receipts(filtered)
assert(#hits>=1 and hits[1].target==tostring(first.id))
assert(not filtered.c.resolve(hits[1].key,'spell',owner,first,104))
print('PASS base game gate and expansion filter: allies, objectives, invulnerable units and 750.01 cm are skipped; the lower ID wins a tie at exactly 750 cm; replayed hit key is rejected.')

local requests=fixture(true)
local repeated=requests:hero(1)
teach(requests,repeated)
requests:enemy(200,0,20000)
requests.c.set_autocast(false)
assert(requests.c.cast_spell(repeated,spell))
for t=0,22 do
    if t>0 then requests:step(1) end
    requests.c.cast_spell(repeated,spell)
    requests.c.cast_spell(repeated,spell)
end
local admitted=receipts(requests)
assert(#admitted==3 and admitted[1].tick==0 and admitted[2].tick==11 and admitted[3].tick==22)
print('PASS duplicate requests every tick: the shared damage gate admits only ticks 0, 11 and 22.')

local geometry=fixture(true)
local moving=geometry:hero(1)
teach(geometry,moving)
local moving_target=geometry:enemy(300,400,1000)
geometry.c.set_autocast(false)
local tracked=assert(geometry.c.cast_spell(moving,spell))
local visual=assert(tracked.fx)
local function approx(a,b) return math.abs(a-b)<0.0001 end
assert(visual.mid:get_x()==150 and visual.mid:get_y()==200 and approx(visual.facing,53.130102))
assert(approx(visual.scale[1]*202,500))
moving.unit.p=point(10,20)
moving_target.unit.p=point(-110,180)
geometry:step(1)
assert(tracked.fx==visual and visual.mid:get_x()==-50 and visual.mid:get_y()==100)
assert(approx(visual.facing,126.869898) and approx(visual.scale[1]*202,200))
geometry.c.finish_round()
assert(not visual.alive)
print('PASS both endpoints move: one visual updates its midpoint, heading (53.13 to 126.87 degrees) and length (500 to 200 cm); settlement removes it.')

-- Crossing on a scheduled damage tick must invalidate the previous lock before spending that tick.
local edge = fixture(true)
local source = edge:hero(1)
teach(edge,source)
local target = edge:enemy(740,0,20000)
edge:step(21)
local prior = assert(edge.c.beam.current(source))
assert(#receipts(edge)==1)
target.unit.p=point(751,0)
edge:step(1)
assert(not edge.c.beam.current(source) and prior.ended and #receipts(edge)==1)
edge:step(22)
assert(#receipts(edge)==1)
target.unit.p=point(749,0)
edge:step(12)
local again=assert(edge.c.beam.current(source))
assert(again~=prior and again.id~=prior.id)
for i,r in ipairs(receipts(edge)) do
    if i>1 then assert(r.cast==tostring(again.id)) end
end
print('PASS boundary crossed on tick 22: zero damage from the old lock on that tick and for two intervals outside; returning inside creates a distinct lock.')

local sustained = fixture(true)
local holder = sustained:hero(1)
teach(sustained,holder)
local locked = sustained:enemy(500,100,100000)
sustained:step(11)
local held = assert(sustained.c.beam.current(holder))
local closer = sustained:enemy(15,0,10000)
sustained.c.set_paused(true)
for _=1,15 do sustained.c.step() end
assert(#receipts(sustained)==1)
sustained.c.set_paused(false)
sustained:step(189)
local all = receipts(sustained)
local seen={}
assert(#all==19)
for n,r in ipairs(all) do
    assert(r.tick==(n*200+18)//19 and tonumber(r.amount)==104)
    assert(r.cast==tostring(held.id) and r.target==tostring(locked.id) and not seen[r.key])
    seen[r.key]=true
end
assert(sustained.c.beam.current(holder)==held and held.target~=closer)
print('PASS sustained lock for 200 active ticks: 19 unique 104-point pulses, 10/11 ticks apart, all on the original target despite a closer enemy and 15 paused callbacks.')

local shared = fixture(true)
local a,b=shared:hero(1),shared:hero(2)
teach(shared,a)
teach(shared,b)
local shared_target=shared:enemy(600,0,20000)
shared:step(11)
local first_lock=assert(shared.c.beam.current(a))
local second_lock=assert(shared.c.beam.current(b))
assert(first_lock.id~=second_lock.id and first_lock.target==shared_target and second_lock.target==shared_target)
shared.c.leave_seat(a.id,'test_departure')
shared:step(22)
assert(not shared.c.beam.current(a) and shared.c.beam.current(b)==second_lock)
local a_hits,b_hits=0,0
for _,r in ipairs(receipts(shared)) do
    if r.source=='1' then a_hits=a_hits+1 else assert(r.source=='2');b_hits=b_hits+1 end
end
assert(a_hits==1 and b_hits==3)
shared.c.remove(shared_target,'test_removed')
shared:step(1)
assert(not shared.c.beam.current(b) and second_lock.ended)
print('PASS two owners on one target: distinct locks; a departing owner stops at one hit while the other reaches three; removing the target clears the remaining beam.')

local finish=fixture(true)
local attacker=finish:hero(1)
teach(finish,attacker)
local dying=finish:enemy(100,0,90)
local untouched=finish:enemy(130,0,1000)
finish.world.on_enemy_death=function(actor)
    assert(actor==dying)
    finish.c.finish_round()
end
finish.c.set_autocast(false)
finish.c.cast_spell(attacker,spell)
finish:step(30)
assert(dying.deaths==1 and untouched.hits==0 and #receipts(finish)==1)
assert(not finish.c.beam.current(attacker))
print('PASS lethal pulse with synchronous settlement: one death receipt, spare target unharmed and the beam fully released.')
