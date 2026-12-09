-- D training parameters. Independent spell levels, level rewards and imprints belong to one hero.
local Build={}
Build.order={'UG_006','UG_007','UG_008'}
Build.spells={'SP_003','SP_007','SP_013','SP_006'}
Build.imprints={'AU_007','AU_008','AU_009'}
Build.elements={'EL_1','EL_4'}
Build.hz,Build.slot_limit,Build.max_spell_level=20,4,14
Build.cast_range,Build.base_damage,Build.base_radius=1250,10,40
-- SP_006 catalogue damage/rate; dimensions and repeat timing are the tested project settings.
Build.cardinal={spell='SP_006',imprint='AU_014',name='四向契石',damage=118,frequency=1.46,
    speed=40,range=640,radius=24,gap=4}
Build.burst_gap_ticks=3
Build.split={count=2,damage_ratio=.5,size_ratio=.75,range=600,max_generation=1,fan_degrees=70}
local spells={
    SP_003={name='逐影珠',damage=10,radius=40,frequency=1.0},
    SP_006=Build.cardinal,
    SP_007={name='伏燃印',damage=20,radius=170,frequency=.60},
    SP_013={name='蚀光涡',damage=10,radius=200,frequency=.25},
}
local cards={
    UG_006={name='强术',stat='damage',unit='点',percent=10},
    UG_007={name='扩术',stat='radius',unit='厘米',percent=12},
    UG_008={name='疾术',stat='frequency',unit='发/秒',percent=9},
    AU_007={name='珠串',stat='burst_count',unit='发',max_rank=1},
    AU_008={name='珠裂',stat='split_count',unit='枚',max_rank=6},
    AU_009={name='珠猎',stat='hunt_rank',unit='级',max_rank=1},
}
local cardinal_imprint={name='契连',stat='burst_count',unit='轮',max_rank=1}
local starter={'SP_003'}
local element_names={EL_1='灼相',EL_4='凝相',RX_04='霜烬'}

function Build.name(id)
    local entry=spells[id] or cards[id] or id=='AU_014' and cardinal_imprint
    return entry and entry.name or element_names[id]
end
function Build.new(permanent_rank,expanded_spells)
    return {slots={'SP_003'},SP_003=1,permanent_rank=permanent_rank or 0,expanded_spells=expanded_spells or nil,
        UG_006=0,UG_007=0,UG_008=0,AU_007=0,AU_008=0,AU_009=0}
end
function Build.spell_level(state,id)
    if id=='SP_006' and not state.expanded_spells then return 0 end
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
    if not definition or (id=='SP_006' and not state.expanded_spells) then return nil end
    local multiplier=Build.rate_units(state)/100
    return definition.frequency*multiplier,multiplier
end
function Build.stats(state,id)
    id=id or 'SP_003'
    local definition=spells[id]
    if not definition or (id=='SP_006' and not state.expanded_spells) then return nil end
    local slots={table.unpack(state.slots or starter)}
    local levels={SP_003=0,SP_007=0,SP_013=0}
    local spell_elements={}
    for _,spell in ipairs(slots) do
        levels[spell]=state[spell] or 1
        spell_elements[spell]={table.unpack(elements_of(state,spell))}
    end
    if state.expanded_spells then levels.SP_006=levels.SP_006 or 0 end
    local elements=spell_elements[id] or {}
    local ranks={}
    for option,card in pairs(cards) do
        ranks[option]=math.min(card.max_rank or math.huge,state[option] or 0)
    end
    if state.expanded_spells then ranks.AU_014=math.min(cardinal_imprint.max_rank,state.AU_014 or 0) end
    local level_percent=100+10*math.max(0,levels[id]-1)
    local power_percent=100+cards.UG_006.percent*ranks.UG_006
    local size_percent=100+cards.UG_007.percent*ranks.UG_007
    local power=power_percent/100*level_percent/100
    local rank=state.permanent_rank or 0
    local permanent=rank>0 and require('mifa_account').percent(rank) or 0
    local damage=definition.damage*power_percent/100*level_percent/100*(1+permanent/100)
    local size=size_percent/100
    local frequency,rate=Build.frequency(state,id)
    return {slots=slots,slot_limit=Build.slot_limit,spell_levels=levels,spell_id=id,spell_level=levels[id],
        elements=elements,reaction=#elements==2 and 'RX_04' or nil,spell_elements=spell_elements,
        permanent_rank=rank,permanent_percent=permanent,base_damage=definition.damage,
        local_percent=(power-1)*100,ranks=ranks,damage=damage,
        radius=definition.radius*size_percent/100,
        frequency=frequency,interval_ticks=Build.hz/frequency,cast_range=definition.range or Build.cast_range,power_multiplier=power*(1+permanent/100),
        frequency_multiplier=rate,size_multiplier=size,projectile_scale=.22*size,impact_scale=.65*size,
        burst_count=1+(id=='SP_006' and ranks.AU_014 or ranks.AU_007),
        burst_gap_ticks=id=='SP_006' and Build.cardinal.gap or Build.burst_gap_ticks,
        split_count=id~='SP_006' and ranks.AU_008>0 and Build.split.count+ranks.AU_008-1 or 0,
        hunt_rank=id=='SP_006' and 0 or ranks.AU_009}
end
function Build.preview(state,id)
    if (id=='SP_006' or id=='AU_014') and not state.expanded_spells then return nil end
    if spells[id] then
        local level=Build.spell_level(state,id)
        if level>=Build.max_spell_level or (level==0 and #(state.slots or starter)>=Build.slot_limit) then return nil end
        return {id=id,name=spells[id].name,stat='spell_level',unit='级',before=level,after=level+1,
            before_rank=level,after_rank=level+1,category=level==0 and 'new_spell' or 'spell_level'}
    end
    local card=cards[id] or id=='AU_014' and cardinal_imprint
    if not card then return nil end
    local rank=state[id] or 0
    local owner=id=='AU_014' and 'SP_006' or 'SP_003'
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
