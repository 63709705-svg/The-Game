-- D training parameters. Independent spell levels, level rewards and imprints belong to one hero.
local Build={}
local Common=require 'mifa_common_upgrades'
local Relics=require 'mifa_relics'
local Roles=require 'mifa_roles'
Build.bonus=Common.bonus
Build.order={'UG_006','UG_007','UG_008'}
Build.spells={'SP_003','SP_007','SP_013','SP_006','SP_011','SP_018','SP_005','SP_001','SP_002','SP_004',
    'SP_008','SP_012','SP_010','SP_009','SP_014','SP_015','SP_016','SP_017','SP_019','SP_020','SP_021','SP_022',
    'SP_023','SP_024','SP_025'}
Build.imprints={'AU_044','AU_005','AU_007','AU_008','AU_009','AU_011'}
Build.elements={'EL_1','EL_4'}
Build.hz,Build.slot_limit,Build.max_spell_level=20,4,14
local credit_scale=10000
Build.cast_period=Build.hz*credit_scale
Build.cast_range,Build.base_damage,Build.base_radius=1250,10,40
Build.orb_hunt_percent=35
Build.falling_hunt_percent=35
-- SP_006 catalogue damage/rate; dimensions and repeat timing are the tested project settings.
Build.cardinal={spell='SP_006',imprint='AU_014',name='四向契石',damage=118,frequency=1.46,
    speed=40,range=640,radius=24,gap=4,projectiles=4}
-- Y3 placeholder dimensions are centimetres; speed is centimetres per 20 Hz tick.
Build.missile={name='贯烛矢',damage=140,frequency=.44,range=900,radius=24,speed=60,fx=101743}
Build.burst_gap_ticks=3
Build.split={count=2,damage_ratio=.5,size_ratio=.75,range=600,max_generation=1,fan_degrees=70}
local spells={
    -- Catalogue reach 7.5; provisional cm scale follows the missile's 9 -> 900.
    SP_001={name='引灯束',damage=104,radius=750,frequency=1.9},
    SP_002={name='巡刃环',damage=128,radius=184,frequency=.2},
    SP_003={name='逐影珠',damage=10,radius=40,frequency=1.0},
    -- Each leg searches around the wing; the catalogue's range of 8 maps to 800 cm.
    SP_004={name='游翎',damage=165,radius=800,frequency=.4,targets=3},
    -- Provisional field values shared with the existing ground trap.
    SP_005={name='行震印',damage=20,radius=170,frequency=.60},
    SP_006=Build.cardinal,
    SP_007={name='伏燃印',damage=20,radius=170,frequency=.60},
    SP_008={name='坠辉',damage=201,radius=120,range=1300,frequency=.87},
    SP_009={name='抛烬弹',damage=149,radius=144,range=360,frequency=.28},
    SP_010={name='巡火偶',damage=128,radius=480,frequency=.21,lifetime_ticks=88},
    SP_011=Build.missile,
    SP_012={name='回弦刃',damage=57,radius=95,range=485,frequency=.53},
    SP_013={name='蚀光涡',damage=10,radius=200,frequency=.25},
    SP_014={name='前驱刃',damage=42,radius=22,range=720,frequency=.75},
    SP_015={name='脊岩径',damage=48,radius=55,frequency=.32},
    SP_016={name='烛桩连阵',damage=47,radius=36,frequency=.08,lifetime_ticks=200},
    SP_017={name='夹岩击',damage=180,radius=300,range=650,frequency=.35},
    -- Provisional radius follows the existing areas (catalog sizes 1.7/2 -> 170/200 cm).
    SP_018={name='炽灯域',damage=51,radius=223,frequency=1.8},
    SP_019={name='落锥阵',damage=80,radius=50,range=1500,frequency=.53},
    SP_020={name='旋镰卫',damage=140,radius=250,frequency=.2},
    SP_021={name='掠幕斩',damage=138,radius=300,range=200,frequency=.75},
    SP_022={name='哨藤',damage=119,radius=300,frequency=.27,lifetime_ticks=100},
    -- The catalogue records the behavior only. Combat values below belong to this prototype.
    SP_023={name='掷命方',damage=140,radius=140,range=360,frequency=.25},
    SP_024={name='碎地潮',damage=48,radius=100,range=700,frequency=.50},
    SP_025={name='追猎轮',damage=96,radius=48,range=800,frequency=.55},
}
-- Trial offers for newly learned spells. Damage and cast rate drive every implemented model.
-- Only offer a third property where the design and the live shape or timer agree.
-- Chapter 04 gives candidate tier values, not a verified four-tier table for every spell.
local spell_attributes={
    DAMAGE={name='伤害',stat='damage',unit='点',tier=1,percent=10},
    RATE={name='施法频率',stat='frequency',unit='次/秒',tier=1,percent=10},
    SIZE={name='作用半径',stat='radius',unit='厘米',tier=2,percent=17},
    RANGE={name='施法距离',stat='cast_range',unit='厘米',tier=1,percent=10},
    LIFE={name='存续时间',stat='duration',unit='秒',tier=1,percent=10},
}
local third_attribute={
    SP_001='RANGE',SP_002='SIZE',SP_003='RANGE',SP_004='RANGE',SP_006='SIZE',SP_007='SIZE',
    SP_008='RANGE',SP_010='LIFE',SP_011='RANGE',SP_012='RANGE',SP_013='SIZE',SP_016='LIFE',
    SP_017='SIZE',SP_018='SIZE',SP_019='RANGE',SP_020='SIZE',SP_021='SIZE',SP_022='LIFE',
}
local spell_cards,options_by_spell={},{}
for _,id in ipairs(Build.spells) do
    local options={}
    for _,attribute in ipairs({'DAMAGE','RATE',third_attribute[id]}) do
        local key=id..'_'..attribute
        local spec=spell_attributes[attribute]
        -- At the familiar's one-second attack cadence, 4.4s + 10% would never grant
        -- another attack. The candidate 15% tier keeps the familiar through its fifth strike.
        if id=='SP_010' and attribute=='LIFE' then
            spec={name=spec.name,stat=spec.stat,unit=spec.unit,tier=2,percent=15}
        end
        spell_cards[key]={owner=id,attribute=spec}
        options[#options+1]=key
    end
    options_by_spell[id]=options
end
function Build.spell_upgrade_owner(option)
    local card=spell_cards[option]
    return card and card.owner
end
local function local_spell_bonus(state,spell,stat)
    local values=state.spell_upgrades and state.spell_upgrades[spell]
    local entry=values and values[stat]
    return entry and entry.percent or 0
end
local cards={
    UG_006={stat='damage',unit='点'},
    UG_007={stat='radius',unit='厘米'},
    UG_008={stat='frequency',unit='发/秒'},
    AU_005={name='驻锋',owner='SP_002',stat='stationary_damage',unit='点',percent=25,max_rank=4},
    AU_007={name='珠串',stat='burst_count',unit='发',max_rank=1},
    AU_008={name='珠裂',stat='split_count',unit='枚',max_rank=6},
    AU_009={name='珠猎',stat='damage',unit='点',percent=Build.orb_hunt_percent,max_rank=1},
    AU_011={name='续翎',owner='SP_004',stat='wing_targets',unit='个',max_rank=3},
    -- The design gives +20 armor. The trial exposes one rank until further ranks are specified.
    AU_044={name='灯障',owner='SP_018',stat='lamp_guard_armor',unit='点',armor=20,max_rank=1},
}
local expanded_imprints={
    AU_002={name='岔光束',owner='SP_001',stat='beam_count',unit='束',percent=20,max_rank=6},
    -- Seeking Beam adds 35 damage percentage points. The project allows one copy.
    AU_003={name='索魁束',owner='SP_001',stat='damage',unit='点',percent=35,max_rank=1},
    AU_062={name='束域',owner='SP_001',stat='aura_damage',unit='点',percent=25,max_rank=1},
    AU_013={name='增契',owner='SP_006',stat='cardinal_projectiles',unit='枚',max_rank=6},
    AU_014={name='契连',owner='SP_006',stat='burst_count',unit='轮',max_rank=1},
    AU_020={name='群辉',owner='SP_008',stat='falling_star_count',unit='颗',percent=10,max_rank=6},
    -- The catalogue gives the damage bonus; the trial offers one rank, like Seeking Orbs.
    AU_021={name='猎辉',owner='SP_008',stat='damage',unit='点',percent=Build.falling_hunt_percent,max_rank=1},
    AU_022={name='添偶',owner='SP_010',stat='familiars_per_cast',unit='只',max_rank=6},
    AU_072={name='余震',owner='SP_005',stat='aftershock_radius',unit='厘米',max_rank=1},
    AU_076={name='烬弹分裂',owner='SP_009',stat='bomb_children',unit='枚',max_rank=1},
    AU_077={name='跃烬弹',owner='SP_009',stat='bomb_bounces',unit='次',max_rank=1},
    AU_067={name='穿刃',owner='SP_014',stat='blade_targets',unit='个',max_rank=6},
}
local starter={'SP_003'}
local expansion_only={SP_001=true,SP_002=true,SP_004=true,SP_005=true,SP_006=true,SP_008=true,SP_009=true,SP_010=true,
    SP_011=true,SP_012=true,SP_014=true,SP_015=true,SP_016=true,SP_017=true,SP_018=true,SP_019=true,
    SP_020=true,SP_021=true,SP_022=true,SP_023=true,SP_024=true,SP_025=true}
for id in pairs(expanded_imprints) do expansion_only[id]=true end
-- Project settings for the growing field centered on an Aether Beam target.
Build.beam_aura={start_radius=60,max_radius=180,growth_ticks=40}
Build.max_beams=1+expanded_imprints.AU_002.max_rank
function Build.beam_count(state)
    return 1+math.min(state.AU_002 or 0,expanded_imprints.AU_002.max_rank)
end
local element_names={EL_1='灼相',EL_4='凝相',RX_04='霜烬'}

function Build.name(id)
    if spell_cards[id] then return spell_cards[id].attribute.name end
    local entry=spells[id] or Common.cards[id] or cards[id] or expanded_imprints[id] or Relics.cards[id]
    return entry and entry.name or element_names[id]
end
function Build.spell_base_damage(id) return spells[id].damage end
function Build.new(permanent_rank,expanded_spells,role)
    local first=role and assert(Roles.catalog[role]).spell or 'SP_003'
    return {slots={first},[first]=1,role_id=role,starter_spell=role and first or nil,permanent_rank=permanent_rank or 0,expanded_spells=expanded_spells or nil,
        UG_006=0,UG_007=0,UG_008=0,AU_007=0,AU_008=0,AU_009=0}
end
-- Role traits affect gameplay, previews and soft caps, while card stacks only store purchased bonuses.
function Build.raw_bonus(state,id,companion,backwater)
    local role=Roles.catalog[state.role_id]
    local trait=role and role.trait
    local permanent=0
    if id=='UG_011' then permanent=state.permanent_pull_percent or 0
    elseif id=='UG_001' then permanent=state.permanent_health or 0
    end
    local relic=id=='UG_003' and Relics.armor(state,companion,backwater) or 0
    if state.rescue_power_stacks and state.relics and state.relics.RL_011 then
        local rule=Relics.cards.RL_011
        if id=='UG_006' then relic=state.rescue_power_stacks*rule.damage_per_revive_pct
        elseif id=='UG_010' then relic=state.rescue_power_stacks*rule.crit_damage_per_revive_pct end
    end
    if id=='UG_013' and state.relics and state.relics.RL_006 then relic=state.saved_luck or 0 end
    if id=='UG_010' and state.relics and state.relics.RL_015 then
        relic=relic+(state.common_refine_stacks or 0)*Relics.cards.RL_015.crit_damage_per_common_pct
    end
    return Common.bonus(state,id)+(trait and trait.card==id and trait.value or 0)+permanent+relic
end
local function capped_bonus(state,id,value)
    if id=='UG_013' and state.relics and state.relics.RL_020 then
        return math.min(value,Relics.cards.RL_020.luck_max)
    end
    return value
end
function Build.effective_bonus(state,id,companion,backwater)
    return capped_bonus(state,id,Build.raw_bonus(state,id,companion,backwater))
end
local function available(state,id)
    return not expansion_only[id] or state.expanded_spells or id==state.starter_spell
end
function Build.spell_level(state,id)
    if not available(state,id) then return 0 end
    for _,slot in ipairs(state.slots or starter) do
        if slot==id then return state[id] or 1 end
    end
    return 0
end
local function elements_of(state,spell)
    return state.attunements and state.attunements[spell] or {}
end
function Build.preview_attune(state,spell,node,element)
    if not spells[spell] or (element~='EL_1' and element~='EL_4')
        or (node~=7 and node~=14) or Build.spell_level(state,spell)<node then return nil end
    local elements=elements_of(state,spell)
    if #elements~=(node==7 and 0 or 1) or elements[1]==element then return nil end
    return {id=element,name=element_names[element],category='attune',spell_id=spell,node=node,
        before=#elements,after=#elements+1,before_rank=#elements,after_rank=#elements+1,
        reaction=node==14 and 'RX_04' or nil}
end
function Build.attune(state,spell,node,element)
    local change=Build.preview_attune(state,spell,node,element)
    if not change then return false end
    local elements={table.unpack(elements_of(state,spell))}
    elements[#elements+1]=element
    state.attunements=state.attunements or {}
    state.attunements[spell]=elements
    return true,change
end
function Build.rate_units(state,id)
    return 100+Common.bonus(state,'UG_008')+local_spell_bonus(state,id or 'SP_003','frequency')+(state.stationary_cast_speed_pct or 0)
end
function Build.frequency(state,id)
    local definition=spells[id or 'SP_003']
    if not definition or not available(state,id) then return nil end
    local multiplier=Build.rate_units(state,id)/100
    return definition.frequency*multiplier,multiplier
end
function Build.advance_credit(state,id,credit)
    return (credit or 0)+math.floor(Build.frequency(state,id)*credit_scale+.5)
end
function Build.radius(state,id)
    local role=state and Roles.catalog[state.role_id]
    -- The trial adds both size bonuses against the spell's unmodified radius.
    local signature=role and role.spell==id and role.signature_size_pct or 0
    return spells[id].radius*(100+signature+Common.bonus(state,'UG_007')+local_spell_bonus(state,id,'radius'))/100
end
function Build.reach(state,id,radius)
    local base=spells[id].range or Build.cast_range
    if id=='SP_001' or id=='SP_002' or id=='SP_004' then base=radius or Build.radius(state,id) end
    return base*(100+local_spell_bonus(state,id,'cast_range'))/100
end
function Build.lamp_guard_armor(state)
    return (state.AU_044 or 0)>0 and Build.spell_level(state,'SP_018')>0 and cards.AU_044.armor or 0
end
function Build.armor_edge_total(state,guard)
    if not (state.relics and state.relics.RL_019) then return 0 end
    return math.max(0,Build.effective_bonus(state,'UG_003')+(guard or state.armor_edge_guard or 0))
end
function Build.armor_edge_rates(armor)
    local rule=Relics.cards.RL_019
    return armor*rule.damage_per_armor_pct,math.max(-100,armor*rule.move_per_armor_pct)
end
function Build.stats(state,id,edge_armor,companion,backwater)
    id=id or 'SP_003'
    local definition=spells[id]
    if not definition or not available(state,id) then return nil end
    local slots={table.unpack(state.slots or starter)}
    local levels={SP_003=0,SP_007=0,SP_013=0}
    local spell_elements={}
    for _,spell in ipairs(slots) do
        levels[spell]=state[spell] or 1
        spell_elements[spell]={table.unpack(elements_of(state,spell))}
    end
    if state.expanded_spells then
        levels.SP_006=levels.SP_006 or 0
        if expansion_only[id] then levels[id]=levels[id] or 0 end
    end
    local elements=spell_elements[id] or {}
    local ranks={}
    for option,card in pairs(cards) do
        if not card.owner or card.owner==id then ranks[option]=math.min(card.max_rank or math.huge,state[option] or 0) end
    end
    if state.expanded_spells then
        if id=='SP_001' then
            ranks.AU_002=Build.beam_count(state)-1
            ranks.AU_062=math.min(state.AU_062 or 0,expanded_imprints.AU_062.max_rank)
        end
        if id=='SP_001' or state.AU_003 then ranks.AU_003=math.min(expanded_imprints.AU_003.max_rank,state.AU_003 or 0) end
        ranks.AU_014=math.min(expanded_imprints.AU_014.max_rank,state.AU_014 or 0)
        if id=='SP_006' then ranks.AU_013=math.min(state.AU_013 or 0,expanded_imprints.AU_013.max_rank) end
        if id=='SP_008' then
            ranks.AU_020=math.min(state.AU_020 or 0,expanded_imprints.AU_020.max_rank)
            ranks.AU_021=math.min(state.AU_021 or 0,expanded_imprints.AU_021.max_rank)
        end
        if id=='SP_010' then ranks.AU_022=math.min(state.AU_022 or 0,expanded_imprints.AU_022.max_rank) end
        if id=='SP_005' or state.AU_072 then ranks.AU_072=math.min(expanded_imprints.AU_072.max_rank,state.AU_072 or 0) end
        if id=='SP_009' then
            ranks.AU_076=math.min(state.AU_076 or 0,expanded_imprints.AU_076.max_rank)
            ranks.AU_077=math.min(state.AU_077 or 0,expanded_imprints.AU_077.max_rank)
        elseif id=='SP_014' then
            ranks.AU_067=math.min(state.AU_067 or 0,expanded_imprints.AU_067.max_rank)
        end
    end
    local level_percent=100+10*math.max(0,levels[id]-1)
    local power_percent=100+Build.raw_bonus(state,'UG_006')+local_spell_bonus(state,id,'damage')
    if id=='SP_001' then power_percent=power_percent+expanded_imprints.AU_003.percent*ranks.AU_003 end
    if id=='SP_003' then power_percent=power_percent+cards.AU_009.percent*ranks.AU_009 end
    if id=='SP_008' then power_percent=power_percent+expanded_imprints.AU_021.percent*ranks.AU_021 end
    edge_armor=edge_armor or Build.armor_edge_total(state)
    local edge_damage,edge_move=Build.armor_edge_rates(edge_armor)
    local power=power_percent/100*level_percent/100*(1+edge_damage/100)
    local rank=state.permanent_rank or 0
    local permanent=rank>0 and require('mifa_account').percent(rank) or 0
    local damage=definition.damage*power_percent/100*level_percent/100*(1+permanent/100)*(1+edge_damage/100)
    local beam_count,beam_base_damage,beam_total_damage
    local falling_star_count,falling_total_damage
    if id=='SP_001' then
        beam_count,beam_base_damage=1+ranks.AU_002,damage
        beam_total_damage=damage*(100+expanded_imprints.AU_002.percent*ranks.AU_002)/100
        damage=beam_total_damage/beam_count
    elseif id=='SP_008' then
        falling_star_count=1+ranks.AU_020
        falling_total_damage=damage*(100+expanded_imprints.AU_020.percent*ranks.AU_020)/100
        damage=falling_total_damage/falling_star_count
    end
    local radius=Build.radius(state,id)
    local size=radius/definition.radius
    local extra_shots=id=='SP_006' and ranks.AU_014 or id=='SP_003' and ranks.AU_007 or 0
    local frequency,rate=Build.frequency(state,id)
    local lifetime=definition.lifetime_ticks and math.floor(definition.lifetime_ticks*(100+local_spell_bonus(state,id,'duration'))/100+.5)
    local attunements=Relics.attunement_count(state)
    local element_bonus=state.relics and state.relics.RL_001 and attunements*Relics.cards.RL_001.element_damage_per_infusion_pct or 0
    return {slots=slots,slot_limit=Build.slot_limit,spell_levels=levels,spell_id=id,spell_level=levels[id],
        elements=elements,reaction=#elements==2 and 'RX_04' or nil,spell_elements=spell_elements,
        attunement_count=attunements,element_damage_bonus_pct=element_bonus,
        stationary_cast_speed_pct=state.stationary_cast_speed_pct or 0,
        risk_stride_move_pct=state.risk_stride_move_pct or 0,
        shock_stride_move_pct=state.shock_stride_move_pct or 0,
        saved_luck=state.saved_luck or 0,saved_luck_owned=state.relics~=nil and state.relics.RL_006==true,
        rescue_power_stacks=state.relics and state.relics.RL_011 and (state.rescue_power_stacks or 0) or nil,
        common_refine_stacks=state.relics and state.relics.RL_015 and (state.common_refine_stacks or 0) or nil,
        echo_healing_pct=state.relics and state.relics.RL_012 and Relics.healing_bonus(state) or nil,
        permanent_rank=rank,permanent_percent=permanent,base_damage=definition.damage,
        armor_edge_owned=state.relics~=nil and state.relics.RL_019==true,
        armor_edge_armor=edge_armor,armor_edge_damage_pct=edge_damage,armor_edge_move_pct=edge_move,
        companion_armor_owned=state.relics~=nil and state.relics.RL_021==true,
        companion_armor=state.relics and state.relics.RL_021 and (companion or state.companion_armor or 0) or 0,
        backwater_armor=state.relics and state.relics.RL_023 and (backwater or state.backwater_armor or 0) or nil,
        still_stride_stacks=state.relics and state.relics.RL_022 and (state.still_stride_stacks or 0) or nil,
        still_stride_move_pct=state.relics and state.relics.RL_022 and (state.still_stride_move_pct or 0) or nil,
        local_percent=(power-1)*100,ranks=ranks,damage=damage,beam_count=beam_count,
        stationary_damage=id=='SP_002' and damage*(100+cards.AU_005.percent*ranks.AU_005)/100 or nil,
        wing_targets=id=='SP_004' and definition.targets+ranks.AU_011 or nil,
        falling_star_count=falling_star_count,falling_total_damage=falling_total_damage,
        cardinal_projectiles=id=='SP_006' and definition.projectiles+ranks.AU_013 or nil,
        familiars_per_cast=id=='SP_010' and 1+ranks.AU_022 or nil,
        beam_base_damage=beam_base_damage,beam_total_damage=beam_total_damage,
        aura_damage=id=='SP_001' and damage*expanded_imprints.AU_062.percent/100*ranks.AU_062 or nil,
        radius=radius,aftershock_radius=id=='SP_005' and radius*.5*ranks.AU_072 or nil,
        lamp_guard_armor=id=='SP_018' and Build.lamp_guard_armor(state) or nil,
        bomb_children=id=='SP_009' and 2*ranks.AU_076 or nil,
        bomb_bounces=id=='SP_009' and ranks.AU_077 or nil,
        blade_targets=id=='SP_014' and 1+ranks.AU_067 or nil,
        lifetime_ticks=lifetime,duration=lifetime and lifetime/Build.hz,
        frequency=frequency,interval_ticks=Build.hz/frequency,cast_range=Build.reach(state,id,radius),power_multiplier=power*(1+permanent/100),
        frequency_multiplier=rate,size_multiplier=size,projectile_scale=.22*size,impact_scale=.65*size,
        burst_count=1+extra_shots,
        burst_gap_ticks=id=='SP_006' and Build.cardinal.gap or Build.burst_gap_ticks,
        split_count=id=='SP_003' and ranks.AU_008>0 and Build.split.count+ranks.AU_008-1 or 0,
        hunt_rank=id=='SP_001' and ranks.AU_003 or id=='SP_003' and ranks.AU_009 or id=='SP_008' and ranks.AU_021 or 0}
end
-- Copy only the part being changed. Frozen previews and older in-flight casts must keep their numbers.
local function advance_spell_attribute(state,card)
    local spell,attribute=card.owner,card.attribute
    local values={}
    for k,v in pairs(state.spell_upgrades and state.spell_upgrades[spell] or {}) do values[k]=v end
    local previous=values[attribute.stat]
    values[attribute.stat]={rank=(previous and previous.rank or 0)+1,percent=(previous and previous.percent or 0)+attribute.percent}
    state.spell_upgrades[spell]=values
end
-- The second slot follows the current team's first spell offer. Slots three and four
-- have explicit acquisition levels. A direct model grant has no team reward attached.
local slot_unlock_levels={[3]=13,[4]=20}
function Build.is_slot_unlock_level(level)
    return level==slot_unlock_levels[3] or level==slot_unlock_levels[4]
end
function Build.preview(state,id,tier,reward_level)
    local special=spell_cards[id]
    if special then
        local spell,attribute=special.owner,special.attribute
        if Build.spell_level(state,spell)<1 or tier and tier~=attribute.tier then return nil end
        local next_state=setmetatable({spell_upgrades={}}, {__index=state})
        next_state.spell_upgrades[spell]=state.spell_upgrades and state.spell_upgrades[spell]
        advance_spell_attribute(next_state,special)
        local rank=next_state.spell_upgrades[spell][attribute.stat].rank
        return {id=id,name=attribute.name,category='spell_upgrade',spell_id=spell,stat=attribute.stat,unit=attribute.unit,
            tier=attribute.tier,delta=attribute.percent,percent=attribute.percent,before_rank=rank-1,after_rank=rank,
            before=Build.stats(state,spell)[attribute.stat],after=Build.stats(next_state,spell)[attribute.stat]}
    end
    if not available(state,id) then return nil end
    if spells[id] then
        local level=Build.spell_level(state,id)
        if level==0 then
            local slot=#(state.slots or starter)+1
            if slot>Build.slot_limit then return nil end
            local unlock=slot_unlock_levels[slot]
            if reward_level and unlock and reward_level<unlock then return nil end
            local initial=reward_level and unlock and slot or 1
            return {id=id,name=spells[id].name,stat='spell_level',unit='级',before=0,after=initial,
                before_rank=0,after_rank=initial,category='new_spell',slot=slot,reward_level=reward_level}
        end
        if level>=Build.max_spell_level then return nil end
        return {id=id,name=spells[id].name,stat='spell_level',unit='级',before=level,after=level+1,
            before_rank=level,after_rank=level+1,category='spell_level'}
    end
    local common=Common.cards[id]
    local card=cards[id] or common or expanded_imprints[id]
    if not card then return nil end
    local rank=state[id] or 0
    local amount,before_bonus
    if common then
        tier=tier or common.opening or 1
        amount=common.values[tier]
        before_bonus=Build.raw_bonus(state,id)
        if not amount or (common.soft_cap and before_bonus>=common.soft_cap) then return nil end
        if not common.opening then
            return {id=id,name=common.name,stat=common.stat,unit=common.unit,tier=tier,delta=amount,
                before_rank=rank,after_rank=rank+1,before=capped_bonus(state,id,before_bonus),
                after=capped_bonus(state,id,before_bonus+amount),category='generic'}
        end
    end
    local owner=card.owner or (not card.max_rank and state.starter_spell) or 'SP_003'
    if card.max_rank and (rank>=card.max_rank or Build.spell_level(state,owner)==0) then return nil end
    local next_state={}
    for key,value in pairs(state) do next_state[key]=value end
    next_state[id]=rank+1
    if common then
        next_state.common_bonuses={}
        for other,v in pairs(state.common_bonuses or {}) do next_state.common_bonuses[other]=v end
        next_state.common_bonuses[id]=before_bonus+amount
    end
    return {id=id,name=common and common.name or card.name,spell_id=owner,stat=card.stat,unit=card.unit,percent=amount or card.percent,tier=tier,delta=amount,
        before_rank=rank,after_rank=rank+1,before=Build.stats(state,owner)[card.stat],after=Build.stats(next_state,owner)[card.stat],
        category=card.max_rank and 'imprint' or 'generic'}
end
function Build.spell_upgrade_options(state,spell)
    local options={}
    for _,id in ipairs(options_by_spell[spell] or {}) do
        local card=Build.preview(state,id)
        if card then options[#options+1]=card end
    end
    return options
end
function Build.apply(state,id,tier,reward_level)
    local change=Build.preview(state,id,tier,reward_level)
    if not change then return false end
    if spell_cards[id] then
        state.spell_upgrades=state.spell_upgrades or {}
        advance_spell_attribute(state,spell_cards[id])
        return true,change
    end
    if change.category=='new_spell' then
        state.slots=state.slots or {table.unpack(starter)}
        state.slots[#state.slots+1]=id
    end
    if change.delta then
        local total=Common.bonus(state,id)+change.delta
        state.common_bonuses=state.common_bonuses or {}
        state.common_bonuses[id]=total
    end
    state[id]=change.after_rank
    return true,change
end
return Build
