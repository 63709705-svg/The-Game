-- Run against the normal arena entry. Only the tables in this Lua VM are mutated.
local data = require 'mifa_build_config_data'
local icons = require 'mifa_spell_icons'
local catalog = require 'mifa_resource_catalog'
local effects = require 'mifa_build_card_rules'
local arena = require 'mifa_arena'
local engine_reads = {}
local stop = {}
local original_api = GameAPI
GameAPI = setmetatable({}, {__index=function(_, key)
    engine_reads[#engine_reads+1] = key
    error(stop, 0)
end})

local function fail_before_match(name, expected)
    local ok, err = pcall(arena.start, {expanded_spells=true})
    assert(not ok and type(err) == 'string', name..' did not fail at validation')
    for _, tokens in ipairs(expected) do
        local found
        for line in err:gmatch('[^\r\n]+') do
            local match = true
            for _, token in ipairs(tokens) do
                if not line:find(token, 1, true) then match = false; break end
            end
            if match then print('RELEASE_CONFIG '..name..' '..line); found = true; break end
        end
        assert(found, name..' missing diagnostic: '..table.concat(tokens, ', ')..' in '..err)
    end
    assert(#engine_reads == 0, name..' read the engine before preflight')
end

local missile
for _, row in ipairs(data.spells) do if row.id == 'SP_011' then missile = row end end
local fx, icon, imprint_icon = missile.fx, icons.SP_003, icons.AU_013
local rank, axis, unit = effects.expanded.AU_013, effects.cardinal_axes[2], data.spell_units.range
assert(catalog.effect_id[fx] and catalog.icon_id[icon])
missile.fx, icons.SP_003, icons.AU_013 = icon, fx, nil
effects.expanded.AU_013, effects.cardinal_axes[2], data.spell_units.range = nil, {0}, '秒'
fail_before_match('combined', {
    {'spells[SP_011].fx','effect_id',tostring(icon)}, {'spells[SP_003].icon','icon_id',tostring(fx)},
    {'AU_013.max_rank','缺少'}, {'cardinal_axes[2]','两个有限数值'}, {'spell_units.range','厘米'},
})
assert(not package.loaded.mifa_build_config and not package.loaded.mifa_spell_build)
effects.expanded.AU_013, effects.cardinal_axes[2], data.spell_units.range = rank, axis, unit
missile.fx, icons.SP_003 = 99999999, icon
fail_before_match('missing_assets', {{'spells[SP_011].fx','99999999'}, {'expanded.AU_013.icon','icon_id','nil'}})
missile.fx, icons.AU_013 = fx, imprint_icon

local original_require = require
require = function(name)
    if name == 'mifa_resource_catalog' then error('module unavailable: '..name, 0) end
    return original_require(name)
end
fail_before_match('missing_index', {{'dependencies.mifa_resource_catalog','module unavailable'}})
require = original_require

local catalog_count, icon_count = 0, 0
for _, ids in pairs(catalog) do for _ in pairs(ids) do catalog_count = catalog_count+1 end end
for _ in pairs(icons) do icon_count = icon_count+1 end
assert(require('mifa_spell_build').missile.fx == fx)
local real_buzzsaw = require 'mifa_buzzsaw'
package.loaded.mifa_buzzsaw = {}
require = function(name)
    if name == 'mifa_cardinal' then error('module unavailable: '..name, 0) end
    return original_require(name)
end
fail_before_match('controllers', {{'spells[SP_006].controller','mifa_cardinal','module unavailable'},
    {'spells[SP_025].controller','mifa_buzzsaw','new'}})
require = original_require
package.loaded.mifa_buzzsaw = real_buzzsaw
local controllers, count = require('mifa_spell_controllers').load(), 0
for key, lib in pairs(controllers) do assert(lib == require('mifa_'..key)); count = count+1 end
assert(count == 19)
local ok, message = pcall(arena.start, {expanded_spells=true})
GameAPI = original_api
assert(not ok and message == stop and #engine_reads == 1 and engine_reads[1] == 'get_game_init_time_stamp')
print(('RELEASE_CONFIG repaired same_arena=1 rejected_engine_reads=0 first_valid_read=%s bundled_ids=%d icon_bindings=%d controllers=%d')
    :format(engine_reads[1], catalog_count, icon_count, count))
