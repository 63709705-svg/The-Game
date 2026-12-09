-- Set MIFA_BUILD_CONFIG_CASE to one case name to exercise the normal entry in a fresh Lua VM.
local source = require 'mifa_build_config_data'

local function copy(value)
    if type(value) ~= 'table' then return value end
    local result = {}
    for key, child in pairs(value) do result[key] = copy(child) end
    return result
end

local function record(rows, id)
    for _, row in ipairs(rows) do
        if row.id == id then return row end
    end
    error('fixture record missing: '..id)
end

local function set_source(pack)
    package.loaded.mifa_build_config_data = pack
    for _, name in ipairs({'mifa_spell_build', 'mifa_common_upgrades', 'mifa_roles', 'mifa_build_config'}) do
        package.loaded[name] = nil
    end
end

local function check_order(rows, index, order, expected)
    assert(table.concat(order, ' ') == expected, 'in-game order changed')
    local count = 0
    for _ in pairs(index) do count = count + 1 end
    assert(count == #order and count == #rows, 'list/index size mismatch')
    for i, row in ipairs(rows) do
        assert(order[i] == row.id and index[row.id].name == row.name, row.id)
    end
end

local function positive()
    local loader = require 'mifa_build_config_loader'
    local cfg = loader.load(copy(source))
    check_order(source.spells, cfg.spells, cfg.spell_order,
        'SP_003 SP_007 SP_013 SP_006 SP_011 SP_018 SP_005 SP_001 SP_002 SP_004 SP_008 SP_012 SP_010 SP_009 SP_014 SP_015 SP_016 SP_017 SP_019 SP_020 SP_021 SP_022 SP_023 SP_024 SP_025')
    check_order(source.upgrades, cfg.upgrades, cfg.upgrade_order,
        'UG_001 UG_002 UG_003 UG_004 UG_005 UG_009 UG_010 UG_011 UG_012 UG_013 UG_006 UG_007 UG_008')
    check_order(source.roles, cfg.roles, cfg.role_order, 'CH_001 CH_002')
    assert(cfg.default_role == 'CH_001' and source.spell_units.damage == '点')
    assert(cfg.friendly_fire==true)
    local rules=copy(source)
    rules.friendly_fire=false
    assert(loader.load(rules).friendly_fire==false)
    rules.friendly_fire=nil
    assert(loader.load(rules).friendly_fire==true)
    rules.friendly_fire='false'
    local valid,err=pcall(loader.load,rules)
    assert(not valid and tostring(err):find('friendly_fire',1,true))
    assert(cfg.roles.CH_001.spell == 'SP_003' and cfg.roles.CH_002.trait.card == 'UG_004')
    print('CONFIG_OFFLINE baseline spells=25 upgrades=13 roles=2 order=preserved default=CH_001')

    local pack = copy(source)
    record(pack.spells, 'SP_003').damage = 0
    record(pack.upgrades, 'UG_007').values[2] = 0
    record(pack.roles, 'CH_002').hitbox_pct = -17
    set_source(pack)
    local build = require 'mifa_spell_build'
    local config = require 'mifa_build_config'
    assert(build.spell_base_damage('SP_003') == 0 and config.spells.SP_003.damage == 0)
    local sparse = (require 'mifa_common_upgrades').cards.UG_007
    assert(sparse.opening == 2 and sparse.values[1] == nil and sparse.values[2] == 0)
    assert(sparse.values[3] == 15 and sparse.values[4] == 18)
    assert(config.upgrades.UG_007.values[2] == 0)
    assert((require 'mifa_roles').catalog.CH_002.hitbox_pct == -17 and config.roles.CH_002.hitbox_pct == -17)
    assert(build.new(0, false, 'CH_002').slots[1] == 'SP_018')
    print('CONFIG_OFFLINE legal spell_damage=0 upgrade_tiers=absent,0,15,18 opening=2 hitbox_pct=-17 starter=SP_018')
end

-- Each mutation starts from an independent copy of the same known-good pack.
-- The Y3 engine converts IEEE NaN to a fixed-point number. Its bundled mock Lua retains IEEE NaN.
local nan_input = string.unpack('<d', string.char(0, 0, 0, 0, 0, 0, 248, 127))
local cases = {
    {name='missing_unit', id='UG_004', field='unit', change=function(pack)
        record(pack.upgrades, 'UG_004').unit = nil
    end},
    {name='duplicate_id', id='SP_003', field='id', change=function(pack)
        pack.spells[#pack.spells + 1] = copy(record(pack.spells, 'SP_003'))
    end},
    {name='unknown_spell', id='CH_001', field='spell', target='SP_999', change=function(pack)
        record(pack.roles, 'CH_001').spell = 'SP_999'
    end},
    {name='missing_number', id='SP_003', field='damage', change=function(pack)
        record(pack.spells, 'SP_003').damage = nil
    end},
    {name='unknown_trait_card', id='CH_002', field='card', target='UG_999', change=function(pack)
        record(pack.roles, 'CH_002').trait.card = 'UG_999'
    end},
    {name='missing_opening_tier', id='UG_007', field='opening', change=function(pack)
        record(pack.upgrades, 'UG_007').opening = 1
    end},
    {name='negative_damage', id='SP_003', field='damage', change=function(pack)
        record(pack.spells, 'SP_003').damage = -1
    end},
    {name='missing_spell_unit', field='damage', change=function(pack)
        pack.spell_units.damage = nil
    end},
    {name='missing_provenance', id='upgrades', field='source_version', change=function(pack)
        pack.sources.upgrades.source_version = nil
    end},
    {name='wrong_unit', id='UG_004', field='unit', change=function(pack)
        record(pack.upgrades, 'UG_004').unit = '厘米'
    end},
    {name='wrong_type', id='SP_003', field='damage', change=function(pack)
        record(pack.spells, 'SP_003').damage = '10'
    end},
    {name='nan', id='SP_007', field='frequency', change=function(pack)
        assert(nan_input ~= nan_input or nan_input < 0, 'unexpected conversion of IEEE NaN')
        record(pack.spells, 'SP_007').frequency = nan_input
    end},
    {name='unknown_imprint', id='SP_006', field='imprint', target='AU_999', change=function(pack)
        record(pack.spells, 'SP_006').imprint = 'AU_999'
    end},
    {name='wrong_imprint_effect', id='SP_006', field='imprint', target='AU_013', change=function(pack)
        record(pack.spells, 'SP_006').imprint = 'AU_013'
    end},
    {name='missing_bound_upgrade', id='UG_001', field='id', change=function(pack)
        assert(pack.upgrades[1].id == 'UG_001')
        table.remove(pack.upgrades, 1)
    end},
    {name='swapped_bound_stat', id='UG_001', field='stat', change=function(pack)
        local health = record(pack.upgrades, 'UG_001')
        assert(health.unit == '点' and record(pack.upgrades, 'UG_013').unit == '点')
        health.stat = 'luck'
    end},
    {name='too_many_directions', id='SP_006', field='projectiles', change=function(pack)
        record(pack.spells, 'SP_006').projectiles = 5
    end},
}

local function reject(name, entry, fn)
    local ok, message = pcall(fn)
    assert(not ok, entry..' accepted '..name)
    assert(type(message) == 'string', 'missing diagnostic for '..name)
    print(('CONFIG_OFFLINE reject case=%s entry=%s diagnostic=%s'):format(name, entry, message))
    return message
end

local function check_diagnostic(case, message)
    local reasons = {
        missing_unit='单位', duplicate_id='重复', unknown_spell='引用', missing_number='有限',
        unknown_trait_card='引用', missing_opening_tier='档位', negative_damage='非负',
        missing_spell_unit='单位', missing_provenance='必填', wrong_unit='单位',
        wrong_type='有限', nan=nan_input ~= nan_input and '有限' or '大于零',
        unknown_imprint='连发', wrong_imprint_effect='连发', missing_bound_upgrade='引用',
        swapped_bound_stat='max_health', too_many_directions='方向',
    }
    for line in message:lower():gmatch('[^\r\n]+') do
        if line:find(case.field:lower(), 1, true)
            and (not case.id or line:find(case.id:lower(), 1, true))
            and (not case.target or line:find(case.target:lower(), 1, true))
            and line:find(reasons[case.name], 1, true) then
            return
        end
    end
    error('missing offending record, field, target or cause for '..case.name..': '..message)
end

local function arena_start()
    local pack = copy(source)
    local role = record(pack.roles, 'CH_001')
    local original_spell = role.spell
    role.spell = 'SP_999'
    set_source(pack)
    local original_api = GameAPI
    local accessed = {}
    local sentinel = {}
    GameAPI = setmetatable({}, {__index=function(_, name)
        accessed[#accessed + 1] = name
        error(sentinel, 0)
    end})
    local arena = require 'mifa_arena'
    local failed = reject('unknown_spell', 'Arena.start', arena.start)
    for _, case in ipairs(cases) do
        if case.name == 'unknown_spell' then check_diagnostic(case, failed) end
    end
    assert(#accessed == 0, 'Arena.start touched GameAPI with invalid build configuration')
    role.spell = original_spell
    local ok, err = pcall(arena.start)
    GameAPI = original_api
    assert(not ok and err == sentinel and #accessed == 1 and accessed[1] == 'get_game_init_time_stamp',
        'same Arena.start did not reach session initialization after repair')
    print('CONFIG_OFFLINE arena_start invalid_engine_reads=0 repaired_engine_reads=1 first=get_game_init_time_stamp same_arena=1')
end

local function negative(name, faults)
    local pack = copy(source)
    local direct_pack = copy(source)
    for _, fault in ipairs(faults) do
        fault.change(pack)
        fault.change(direct_pack)
    end
    if name == 'nan' then
        print(('CONFIG_OFFLINE numeric representation=%s value=%s reflexive=%s'):format(
            nan_input ~= nan_input and 'ieee_nan' or 'y3_fixed', tostring(nan_input), tostring(nan_input == nan_input)))
    end
    set_source(pack)
    local normal = reject(name, 'mifa_spell_build', function() return require 'mifa_spell_build' end)
    assert(not package.loaded.mifa_build_config and not package.loaded.mifa_spell_build,
        'partially loaded configuration: '..name)
    local loader = require 'mifa_build_config_loader'
    local direct = reject(name, 'loader', function() return loader.load(direct_pack) end)
    for _, fault in ipairs(faults) do
        check_diagnostic(fault, normal)
        check_diagnostic(fault, direct)
    end
    if name == 'combined' then
        -- Repair the same input table. Retry the normal entry without evicting any consumer or validator.
        for key, value in pairs(source) do pack[key] = copy(value) end
        local recovered = require 'mifa_spell_build'
        local cfg = require 'mifa_build_config'
        assert(recovered.spell_base_damage('SP_003') == 10)
        assert(recovered.new(0, false, 'CH_001').slots[1] == 'SP_003')
        assert(cfg.upgrades.UG_004.unit == '%' and cfg.upgrades.UG_007.opening == 2)
        assert(cfg.spells.SP_006.imprint == 'AU_014')
        assert(#cfg.spell_order == #source.spells)
        print(('CONFIG_OFFLINE recovered faults=%d same_vm=1 same_input=1 cached_modules_evicted=0'):format(#faults))
    end
end

local selected = os.getenv('MIFA_BUILD_CONFIG_CASE')
if not selected or selected == 'positive' then positive() end
local matched = selected == 'positive'
local mixed = {}
for _, case in ipairs(cases) do
    if not selected or selected == case.name then
        negative(case.name, {case})
        matched = true
    end
    if case.name == 'missing_unit' or case.name == 'duplicate_id' or case.name == 'unknown_spell'
        or case.name == 'missing_number' or case.name == 'missing_provenance' or case.name == 'wrong_imprint_effect' then
        mixed[#mixed + 1] = case
    end
end
if not selected or selected == 'combined' then
    negative('combined', mixed)
    matched = true
end
if not selected or selected == 'arena_start' then
    arena_start()
    matched = true
end
assert(matched, 'unknown MIFA_BUILD_CONFIG_CASE: '..tostring(selected))
set_source(source)
print('CONFIG_OFFLINE PASS '..(selected or 'all'))
