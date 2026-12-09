-- D training parameters. Independent spell levels, level rewards and imprints belong to one hero.
local Build={}
Build.order={'UG_006','UG_007','UG_008'}
Build.spells={'SP_003','SP_007','SP_013','SP_006','SP_011','SP_018','SP_005','SP_001','SP_002','SP_004',
    'SP_008','SP_012','SP_010','SP_009','SP_014','SP_015','SP_016','SP_017','SP_019','SP_020','SP_021','SP_022',
    'SP_023','SP_024','SP_025'}
Build.imprints={'AU_007','AU_008','AU_009'}
Build.elements={'EL_1','EL_4'}
Build.hz,Build.slot_limit,Build.max_spell_level=20,4,14
local credit_scale=10000
Build.cast_period=Build.hz*credit_scale
Build.cast_range,Build.base_damage,Build.base_radius=1250,10,40
-- SP_006 catalogue damage/rate; dimensions and repeat timing are the tested project settings.
Build.cardinal={spell='SP_006',imprint='AU_014',name='四向契石',damage=118,frequency=1.46,
    speed=40,range=640,radius=24,gap=4}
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
    SP_004={name='游翎',damage=165,radius=800,frequency=.4},
    -- Provisional field values shared with the existing ground trap.
    SP_005={name='行震印',damage=20,radius=170,frequency=.60},
    SP_006=Build.cardinal,
    SP_007={name='伏燃印',damage=20,radius=170,frequency=.60},
    SP_008={name='坠辉',damage=201,radius=120,range=1300,frequency=.87},
    SP_009={name='抛烬弹',damage=149,radius=144,range=360,frequency=.28},
    SP_010={name='巡火偶',damage=128,radius=480,frequency=.21},
    SP_011=Build.missile,
    SP_012={name='回弦刃',damage=57,radius=95,range=485,frequency=.53},
    SP_013={name='蚀光涡',damage=10,radius=200,frequency=.25},
    SP_014={name='前驱刃',damage=42,radius=22,range=720,frequency=.75},
    SP_015={name='脊岩径',damage=48,radius=55,frequency=.32},
    SP_016={name='烛桩连阵',damage=47,radius=36,frequency=.08},
    SP_017={name='夹岩击',damage=180,radius=300,range=650,frequency=.35},
    -- Provisional radius follows the existing areas (catalog sizes 1.7/2 -> 170/200 cm).
    SP_018={name='炽灯域',damage=51,radius=223,frequency=1.8},
    SP_019={name='落锥阵',damage=80,radius=50,range=1500,frequency=.53},
    SP_020={name='旋镰卫',damage=140,radius=250,frequency=.2},
    SP_021={name='掠幕斩',damage=138,radius=300,range=200,frequency=.75},
    SP_022={name='哨藤',damage=119,radius=300,frequency=.27},
    -- The catalogue records the behavior only. Combat values below belong to this prototype.
    SP_023={name='掷命方',damage=140,radius=140,range=360,frequency=.25},
    SP_024={name='碎地潮',damage=48,radius=100,range=700,frequency=.50},
    SP_025={name='追猎轮',damage=96,radius=48,range=800,frequency=.55},
}
local cards={
    UG_006={name='强术',stat='damage',unit='点',percent=10},
    UG_007={name='扩术',stat='radius',unit='厘米',percent=12},
    UG_008={name='疾术',stat='frequency',unit='发/秒',percent=9},
    AU_007={name='珠串',stat='burst_count',unit='发',max_rank=1},
    AU_008={name='珠裂',stat='split_count',unit='枚',max_rank=6},
    AU_009={name='珠猎',stat='hunt_rank',unit='级',max_rank=1},
}
local expanded_imprints={
    AU_002={name='岔光束',owner='SP_001',stat='beam_count',unit='束',percent=20,max_rank=6},
    -- Seeking Beam adds 35 damage percentage points. The project allows one copy.
    AU_003={name='索魁束',owner='SP_001',stat='damage',unit='点',percent=35,max_rank=1},
    AU_062={name='束域',owner='SP_001',stat='aura_damage',unit='点',percent=25,max_rank=1},
    AU_014={name='契连',owner='SP_006',stat='burst_count',unit='轮',max_rank=1},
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
    local entry=spells[id] or cards[id] or expanded_imprints[id]
    return entry and entry.name or element_names[id]
end
function Build.spell_base_damage(id) return spells[id].damage end
function Build.new(permanent_rank,expanded_spells,role)
    local first=role and assert(require('mifa_roles').catalog[role]).spell or 'SP_003'
    return {slots={first},[first]=1,starter_spell=role and first or nil,permanent_rank=permanent_rank or 0,expanded_spells=expanded_spells or nil,
        UG_006=0,UG_007=0,UG_008=0,AU_007=0,AU_008=0,AU_009=0}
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
function Build.rate_units(state)
    return 100+cards.UG_008.percent*(state.UG_008 or 0)
end
function Build.frequency(state,id)
    local definition=spells[id or 'SP_003']
    if not definition or not available(state,id) then return nil end
    local multiplier=Build.rate_units(state)/100
    return definition.frequency*multiplier,multiplier
end
function Build.advance_credit(state,id,credit)
    return (credit or 0)+math.floor(Build.frequency(state,id)*credit_scale+.5)
end
function Build.radius(state,id)
    return spells[id].radius*(100+cards.UG_007.percent*(state.UG_007 or 0))/100
end
function Build.stats(state,id)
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
        ranks[option]=math.min(card.max_rank or math.huge,state[option] or 0)
    end
    if state.expanded_spells then
        if id=='SP_001' then
            ranks.AU_002=Build.beam_count(state)-1
            ranks.AU_062=math.min(state.AU_062 or 0,expanded_imprints.AU_062.max_rank)
        end
        if id=='SP_001' or state.AU_003 then ranks.AU_003=math.min(expanded_imprints.AU_003.max_rank,state.AU_003 or 0) end
        ranks.AU_014=math.min(expanded_imprints.AU_014.max_rank,state.AU_014 or 0)
        if id=='SP_005' or state.AU_072 then ranks.AU_072=math.min(expanded_imprints.AU_072.max_rank,state.AU_072 or 0) end
        if id=='SP_009' then
            ranks.AU_076=math.min(state.AU_076 or 0,expanded_imprints.AU_076.max_rank)
            ranks.AU_077=math.min(state.AU_077 or 0,expanded_imprints.AU_077.max_rank)
        elseif id=='SP_014' then
            ranks.AU_067=math.min(state.AU_067 or 0,expanded_imprints.AU_067.max_rank)
        end
    end
    local level_percent=100+10*math.max(0,levels[id]-1)
    local power_percent=100+cards.UG_006.percent*ranks.UG_006
    if id=='SP_001' then power_percent=power_percent+expanded_imprints.AU_003.percent*ranks.AU_003 end
    local size_percent=100+cards.UG_007.percent*ranks.UG_007
    local power=power_percent/100*level_percent/100
    local rank=state.permanent_rank or 0
    local permanent=rank>0 and require('mifa_account').percent(rank) or 0
    local damage=definition.damage*power_percent/100*level_percent/100*(1+permanent/100)
    local beam_count,beam_base_damage,beam_total_damage
    if id=='SP_001' then
        beam_count,beam_base_damage=1+ranks.AU_002,damage
        beam_total_damage=damage*(100+expanded_imprints.AU_002.percent*ranks.AU_002)/100
        damage=beam_total_damage/beam_count
    end
    local size=size_percent/100
    local radius=Build.radius(state,id)
    local extra_shots=id=='SP_006' and ranks.AU_014 or not expansion_only[id] and ranks.AU_007 or 0
    local frequency,rate=Build.frequency(state,id)
    return {slots=slots,slot_limit=Build.slot_limit,spell_levels=levels,spell_id=id,spell_level=levels[id],
        elements=elements,reaction=#elements==2 and 'RX_04' or nil,spell_elements=spell_elements,
        permanent_rank=rank,permanent_percent=permanent,base_damage=definition.damage,
        local_percent=(power-1)*100,ranks=ranks,damage=damage,beam_count=beam_count,
        beam_base_damage=beam_base_damage,beam_total_damage=beam_total_damage,
        aura_damage=id=='SP_001' and damage*expanded_imprints.AU_062.percent/100*ranks.AU_062 or nil,
        radius=radius,aftershock_radius=id=='SP_005' and radius*.5*ranks.AU_072 or nil,
        bomb_children=id=='SP_009' and 2*ranks.AU_076 or nil,
        bomb_bounces=id=='SP_009' and ranks.AU_077 or nil,
        blade_targets=id=='SP_014' and 1+ranks.AU_067 or nil,
        frequency=frequency,interval_ticks=Build.hz/frequency,cast_range=(id=='SP_001' or id=='SP_002' or id=='SP_004') and radius or definition.range or Build.cast_range,power_multiplier=power*(1+permanent/100),
        frequency_multiplier=rate,size_multiplier=size,projectile_scale=.22*size,impact_scale=.65*size,
        burst_count=1+extra_shots,
        burst_gap_ticks=id=='SP_006' and Build.cardinal.gap or Build.burst_gap_ticks,
        split_count=not expansion_only[id] and ranks.AU_008>0 and Build.split.count+ranks.AU_008-1 or 0,
        hunt_rank=id=='SP_001' and ranks.AU_003 or expansion_only[id] and 0 or ranks.AU_009}
end
function Build.preview(state,id)
    if not available(state,id) then return nil end
    if spells[id] then
        local level=Build.spell_level(state,id)
        if level>=Build.max_spell_level or (level==0 and #(state.slots or starter)>=Build.slot_limit) then return nil end
        return {id=id,name=spells[id].name,stat='spell_level',unit='级',before=level,after=level+1,
            before_rank=level,after_rank=level+1,category=level==0 and 'new_spell' or 'spell_level'}
    end
    local card=cards[id] or expanded_imprints[id]
    if not card then return nil end
    local rank=state[id] or 0
    local owner=card.owner or (not card.max_rank and state.starter_spell) or 'SP_003'
    if card.max_rank and (rank>=card.max_rank or Build.spell_level(state,owner)==0) then return nil end
    local next_state={}
    for key,value in pairs(state) do next_state[key]=value end
    next_state[id]=rank+1
    return {id=id,name=card.name,stat=card.stat,unit=card.unit,percent=card.percent,
        before_rank=rank,after_rank=rank+1,before=Build.stats(state,owner)[card.stat],after=Build.stats(next_state,owner)[card.stat],
        category=card.max_rank and 'imprint' or 'generic'}
end
function Build.apply(state,id)
    local change=Build.preview(state,id)
    if not change then return false end
    if change.category=='new_spell' then
        state.slots=state.slots or {table.unpack(starter)}
        state.slots[#state.slots+1]=id
    end
    state[id]=change.after_rank
    return true,change
end
return Build
