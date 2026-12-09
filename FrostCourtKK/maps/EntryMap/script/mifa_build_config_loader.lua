-- Validate authored rows before assigning stable IDs to the runtime lookups.
local Loader = {}

local spell_units = {
    damage='点', radius='厘米', frequency='次/秒', range='厘米', speed='厘米/拍',
    gap='拍', lifetime_ticks='拍', targets='个', projectiles='个', fx='资源ID',
}
local role_units = {
    signature_size_pct='%', hitbox_pct='%', road_speed_pct='%', trait_value='继承通用升级单位',
}
local stat_units = {
    max_health='点', regen='点/秒', armor='点', dodge_pct='%', move_pct='%', damage_pct='%',
    size_pct='%', cast_speed_pct='%', crit_chance_pct='%', crit_damage_pct='%',
    pickup_range_pct='%', xp_pct='%', luck='点',
}
-- Combat and progression read these effects by stable ID, including before a card is drawn.
local bound_stats = {
    UG_001='max_health', UG_002='regen', UG_003='armor', UG_004='dodge_pct',
    UG_005='move_pct', UG_006='damage_pct', UG_007='size_pct', UG_008='cast_speed_pct',
    UG_009='crit_chance_pct', UG_010='crit_damage_pct', UG_011='pickup_range_pct',
    UG_012='xp_pct', UG_013='luck',
}
local integer_fields = {gap=true, lifetime_ticks=true, targets=true, projectiles=true, fx=true}
local base_fields = {damage=true, radius=true, frequency=true}
local model_fields = {
    SP_004={targets=true}, SP_006={speed=true, range=true, gap=true, projectiles=true},
    SP_010={lifetime_ticks=true}, SP_011={speed=true, fx=true},
    SP_016={lifetime_ticks=true}, SP_022={lifetime_ticks=true},
}

local function present(value)
    return type(value) == 'string' and value:find('%S') ~= nil
end

local function finite(value)
    return type(value) == 'number' and value == value and math.abs(value) < math.huge
end

local function text_field(row, key, path, issue)
    if not present(row[key]) then issue(path..'.'..key, '缺少必填文本') end
end

local function units(actual, expected, path, issue)
    if type(actual) ~= 'table' then issue(path, '缺少单位表'); return end
    for key, unit in pairs(expected) do
        if actual[key] ~= unit then issue(path..'.'..key, '单位必须为 '..unit) end
    end
end

local function reference(id, index, path, issue)
    if not present(id) then
        issue(path, '缺少稳定 ID 引用')
    elseif not index[id] then
        issue(path, '引用不存在 '..id)
    end
end

local function validate_spell(row, path, issue)
    local needed = model_fields[row.id] or {}
    for field in pairs(spell_units) do
        local value = row[field]
        if value ~= nil or base_fields[field] or needed[field] then
            local location = path..'.'..field
            if not finite(value) then
                issue(location, '必需为有限数值')
            elseif integer_fields[field] and not math.tointeger(value) then
                issue(location, '必须为整数')
            elseif field == 'damage' then
                if value < 0 then issue(location, '伤害必须非负') end
            elseif value <= 0 then
                issue(location, '必须大于零')
            end
        end
    end
    if row.id == 'SP_006' then
        if row.spell ~= row.id then issue(path..'.spell', '发射器必须引用自身的术式 ID') end
        text_field(row, 'imprint', path, issue)
    end
end

local function dependency(name, issue)
    local ok, result = pcall(require, name)
    if ok and type(result) == 'table' then return result end
    issue('dependencies.'..name, ok and '模块必须返回表' or tostring(result))
end

local function resource(catalog, kind, value, path, issue)
    if not catalog then return end
    if type(catalog[kind]) ~= 'table' then
        issue(path, '缺少随包资源类别 '..kind)
    elseif math.type(value) ~= 'integer' or not catalog[kind][value] then
        issue(path, '未登记的 '..kind..' 资源 ID '..tostring(value))
    end
end

local function check_dependencies(config, issue)
    local catalog = dependency('mifa_resource_catalog', issue)
    local icons = dependency('mifa_spell_icons', issue)
    local effects = dependency('mifa_build_card_rules', issue)
    local function icon(id, path)
        if icons then resource(catalog, 'icon_id', icons[id], path..'.icon', issue) end
    end
    for id, spell in pairs(config.spells) do
        local path = 'spells['..id..']'
        icon(id, path)
        if spell.fx ~= nil then resource(catalog, 'effect_id', spell.fx, path..'.fx', issue) end
    end
    icon('EL_1', 'elements[EL_1]')
    icon('EL_4', 'elements[EL_4]')
    if not effects then return end
    for _, group in ipairs({'cards', 'expanded'}) do
        if type(effects[group]) ~= 'table' then
            issue('mifa_build_card_rules.'..group, '缺少刻印规则表')
            return
        end
    end
    for _, group in ipairs({'cards', 'expanded'}) do
        for id, card in pairs(effects[group]) do
            local path = 'mifa_build_card_rules.'..group..'.'..tostring(id)
            if type(card) ~= 'table' then
                issue(path, '刻印规则必须为表')
            else
                if card.owner ~= nil then reference(card.owner, config.spells, path..'.owner', issue) end
                if type(id) == 'string' and id:match('^AU_') then
                    icon(id, path)
                    if math.type(card.max_rank) ~= 'integer' or card.max_rank < 1 then
                        issue(path..'.max_rank', '刻印层数上限必须为正整数')
                    end
                end
            end
        end
    end
    if icons then
        for id in pairs(icons) do
            if type(id) == 'string' and id:match('^AU_') and not (effects.cards[id] or effects.expanded[id]) then
                issue('imprints['..id..'].rule', '缺少图标对应的刻印规则')
            end
        end
    end
    -- These fields are read when the build and its projectile models are created.
    for _, field in ipairs({{'cards','AU_009','percent'}, {'expanded','AU_021','percent'},
        {'expanded','AU_002','max_rank'}, {'expanded','AU_013','max_rank'}}) do
        local rule = effects[field[1]][field[2]]
        if type(rule) ~= 'table' or not finite(rule[field[3]]) then
            issue('mifa_build_card_rules.'..table.concat(field, '.'), '战斗依赖缺少数值')
        end
    end
    local cardinal = config.spells.SP_006
    if not cardinal then return end
    local axes, rank = effects.cardinal_axes, effects.expanded.AU_013
    if type(axes) ~= 'table' or #axes == 0 then
        issue('mifa_build_card_rules.cardinal_axes', '缺少 SP_006 发射方向')
    else
        for i = 1, #axes do
            local axis = axes[i]
            if type(axis) ~= 'table' or not finite(axis[1]) or not finite(axis[2]) then
                issue('mifa_build_card_rules.cardinal_axes['..i..']', '发射方向需要两个有限数值')
            end
        end
        if finite(cardinal.projectiles) and type(rank) == 'table' and finite(rank.max_rank)
            and cardinal.projectiles + rank.max_rank > #axes then
            issue('spells[SP_006].projectiles', '加上增契全部层数后，发射数不能超过 '..#axes..' 个方向')
        end
    end
    if present(cardinal.imprint) then
        local card = effects.cards[cardinal.imprint] or effects.expanded[cardinal.imprint]
        if type(card) ~= 'table' or card.owner ~= 'SP_006' or card.stat ~= 'burst_count' then
            issue('SP_006.imprint', '需要引用本术式的连发刻印，实际为 '..cardinal.imprint)
        end
    end
end

local function validate_upgrade(row, path, issue)
    local unit = stat_units[row.stat]
    if not unit then issue(path..'.stat', '未知升级属性') end
    if bound_stats[row.id] and row.stat ~= bound_stats[row.id] then
        issue(path..'.stat', '此稳定 ID 的战斗属性必须为 '..bound_stats[row.id])
    end
    if not present(row.unit) or (unit and row.unit ~= unit) then
        issue(path..'.unit', '缺失或错误的单位，应为 '..(unit or '属性指定单位'))
    end
    local values = row.values
    if type(values) ~= 'table' or not next(values) then
        issue(path..'.values', '缺少可用稀有度的数值')
    else
        -- Missing tiers stay unavailable. Only the starting tier must be present.
        for tier, amount in pairs(values) do
            if math.type(tier) ~= 'integer' or tier < 1 or tier > 4 then
                issue(path..'.values', '稀有度编号必须为 1 至 4 的整数')
            elseif not finite(amount) or amount < 0 then
                issue(path..'.values['..tier..']', '必须为非负有限数值')
            end
        end
        local opening = row.opening
        if opening == nil then opening = 1 end
        if math.type(opening) ~= 'integer' or opening < 1 or opening > 4 or values[opening] == nil then
            issue(path..'.opening', '起始稀有度必须指向已定义的档位')
        end
    end
    if row.soft_cap ~= nil and (not finite(row.soft_cap) or row.soft_cap < 0) then
        issue(path..'.soft_cap', '软上限必须为非负有限数值')
    end
end

local function validate_role(row, path, issue, config)
    reference(row.spell, config.spells, path..'.spell', issue)
    for _, key in ipairs({'signature_size_pct', 'hitbox_pct', 'road_speed_pct'}) do
        local value = row[key]
        if key == 'signature_size_pct' or value ~= nil then
            if not finite(value) or not math.tointeger(value) then
                issue(path..'.'..key, '必须为有限整数百分比')
            elseif (key == 'signature_size_pct' or key == 'hitbox_pct') and value <= -100 then
                issue(path..'.'..key, '尺寸修正必须大于 -100%')
            end
        end
    end
    local trait = row.trait
    if type(trait) ~= 'table' then issue(path..'.trait', '缺少角色特性'); return end
    reference(trait.card, config.upgrades, path..'.trait.card', issue)
    if not finite(trait.value) or not math.tointeger(trait.value) then
        issue(path..'.trait.value', '必须为有限整数')
    end
    text_field(trait, 'label', path..'.trait', issue)
end

local function collection(rows, name, prefix, check, issue, config)
    local by_id, order, positions = {}, {}, {}
    if type(rows) ~= 'table' or not next(rows) then
        issue(name, '缺少有序的配置行')
        return by_id, order
    end
    for position in pairs(rows) do
        if math.type(position) == 'integer' and position > 0 then
            positions[#positions+1] = position
        else
            issue(name, '行号必须为正整数')
        end
    end
    table.sort(positions)
    for ordinal, position in ipairs(positions) do
        local row = rows[position]
        local path = name..'['..position..']'
        if ordinal ~= position and (ordinal == 1 or position ~= positions[ordinal-1]+1) then
            issue(path, '记录列表存在缺行')
        end
        if type(row) ~= 'table' then
            issue(path, '配置行必须为表')
        else
            local id = row.id
            if type(id) ~= 'string' or not id:match('^'..prefix..'_%d%d%d$') then
                issue(path..'.id', '稳定 ID 必须使用 '..prefix..'_ 加三位数字')
            else
                path = path..'('..id..')'
                if by_id[id] then
                    issue(path..'.id', '稳定 ID 重复')
                else
                    by_id[id] = row
                    order[#order+1] = id
                end
            end
            text_field(row, 'name', path, issue)
            check(row, path, issue, config)
        end
    end
    return by_id, order
end

function Loader.load(pack)
    if type(pack) ~= 'table' then error('构筑配置缺少数据表', 0) end
    local errors = {}
    local function issue(path, reason)
        errors[#errors+1] = path..' — '..reason
    end
    for _, name in ipairs({'spells', 'upgrades', 'roles'}) do
        local source = type(pack.sources) == 'table' and pack.sources[name]
        local path = 'sources.'..name
        if type(source) ~= 'table' then
            issue(path, '缺少来源')
        else
            for _, key in ipairs({'source_url', 'source_version', 'status'}) do
                text_field(source, key, path, issue)
            end
            if source.evidence ~= 'O' and source.evidence ~= 'C' and source.evidence ~= 'D' then
                issue(path..'.evidence', '来源类别必须为 O、C 或 D')
            end
        end
    end
    units(pack.spell_units, spell_units, 'spell_units', issue)
    units(pack.role_units, role_units, 'role_units', issue)
    local config = {default_role=pack.default_role}
    if pack.friendly_fire~=nil and type(pack.friendly_fire)~='boolean' then
        issue('friendly_fire','队友伤害开关必须为布尔值')
    end
    config.friendly_fire=pack.friendly_fire~=false
    config.spells, config.spell_order = collection(pack.spells, 'spells', 'SP', validate_spell, issue)
    -- The fallback build and the two projectile controllers bind these rows directly.
    for _, id in ipairs({'SP_003','SP_006','SP_011'}) do
        reference(id, config.spells, 'spells['..id..'].id', issue)
    end
    config.upgrades, config.upgrade_order = collection(pack.upgrades, 'upgrades', 'UG', validate_upgrade, issue)
    for id in pairs(bound_stats) do
        reference(id, config.upgrades, 'upgrades['..id..'].id', issue)
    end
    config.roles, config.role_order = collection(pack.roles, 'roles', 'CH', validate_role, issue, config)
    reference(pack.default_role, config.roles, 'default_role', issue)
    check_dependencies(config, issue)
    if #errors > 0 then
        table.sort(errors)
        error('构筑配置未载入\n'..table.concat(errors, '\n'), 0)
    end
    return config
end

return Loader
