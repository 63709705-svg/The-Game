local fixture = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f = fixture(false)
f.world.layout = require 'mifa_map_layout'
assert(f.world.layout.map_id == 'MP_001')
local wen, peer = f:hero(1), f:hero(2)
local Build = require 'mifa_spell_build'
for _, hero in ipairs({wen, peer}) do
    assert(hero.role_id == 'CH_001' and Build.spell_level(hero.build, 'SP_003') == 1)
    assert((hero.build.permanent_rank or 0) == 0)
end
local Potions = require 'mifa_potions'
local current_seed, roll, chance, hit, entity
local world = {
    tick=function() return 1 end,
    record=function(event, body)
        if event == 'POTION_ROLL' then
            roll, chance, hit = body:match('roll=(%d+) chance=(%d+) hit=(%d+)')
        end
    end,
    on_potion_drop=function(potion)
        assert(potion.id == 'r1.e10.l1.potion')
        entity = entity + 1
    end
}
y3 = {math={get_random_seed=function() return current_seed end}}
local api = Potions.new(world, f.c, function(seat) return f.c.hero(seat) end)
local actor = {round=1,id=10,life=1,last_source=1,kind='EN_001'}
local shard = {id='r1.e10.l1',x=0,y=0}
local baseline = Potions.chance_per_thousand
assert(baseline == 50)
local out = assert(io.open(assert(os.getenv('MIFA_SAMPLE_RESULTS')), 'w'))
local function drop(base)
    Potions.chance_per_thousand = base
    roll,chance,hit,entity = nil,nil,nil,0
    api.drop(actor, shard)
    assert(tonumber(chance) == base * 110 // 100 and tonumber(hit) == entity)
    assert(entity == #api.list())
    api.clear('sample_end')
    return tonumber(roll),entity
end
for line in io.lines(assert(os.getenv('MIFA_SAMPLE_SEEDS'))) do
    current_seed = assert(tonumber(line))
    local original, observed = drop(baseline)
    local repeat_roll, test_only = drop(60)
    assert(original == repeat_roll)
    out:write(('%d,%d,%d,%d\n'):format(current_seed,original,observed,test_only))
end
Potions.chance_per_thousand = baseline
out:close()
