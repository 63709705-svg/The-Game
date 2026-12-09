-- Personal, non-stacking relics. Counters also track progress before acquisition.
local HealthReceipt=require 'mifa_health_receipt'
local Relics={}
Relics.order={'RL_004','RL_005','RL_014','RL_016','RL_017','RL_018','RL_019','RL_020','RL_021','RL_022','RL_023','RL_024','RL_001','RL_002','RL_003','RL_006','RL_009','RL_007','RL_008','RL_010','RL_011','RL_012','RL_013','RL_015'}
Relics.cards={
    RL_001={name='调律余势',icon='律',note='各术式调律增元素伤害',element_damage_per_infusion_pct=10},
    RL_002={name='定息',icon='定',note='站定时加速施法',stationary_cast_speed_pct=20},
    RL_003={name='危步',icon='危',note='生命≤60%/40%/20%',tiers={{hp_pct=60,move_pct=7},{hp_pct=40,move_pct=14},{hp_pct=20,move_pct=21}}},
    RL_004={name='履约甲',icon='甲',note='每完成一个目标，护甲 +10'},
    RL_005={name='历练壁',icon='壁',note='队伍每有一级，护甲 +1'},
    RL_006={name='蓄运',icon='运',note='升级可重抽时，未重抽直接选卡',luck_per_skip=1,max_luck=10},
    RL_007={name='共饮',icon='饮',note='饮用药水时治疗每名存活队友',min_players=2,shared_potion_heal_pct=50},
    RL_008={name='余露',icon='露',note='亲自拾取药水时提高生命上限',max_health_per_potion=40},
    RL_009={name='避伤回息',icon='避',note='闪避敌方伤害时回复自身',heal_of_dodged_damage_pct=20},
    RL_010={name='惊步',icon='惊',note='受到敌人伤害时加速，冷却7秒',move_pct=30,duration_s=2,cooldown_s=7},
    RL_011={name='援手之力',icon='援',note='成功参与救援后，本局可累加',min_players=2,damage_per_revive_pct=10,crit_damage_per_revive_pct=30},
    RL_012={name='履约回响',icon='响',note='本局完成的目标提高自身治疗量',healing_per_objective_pct=30},
    RL_013={name='险中求知',icon='知',note='低血量拾屑时增加团队所得经验',max_xp_bonus_pct=40,full_hp_pct=20,zero_hp_pct=60},
    RL_014={name='进境回息',icon='息',note='队伍升级时回复生命'},
    RL_015={name='素炼',icon='素',note='主动确认素品通用升级时提高自身暴伤',crit_damage_per_common_pct=1},
    RL_016={name='续铭',icon='卷',note='随机补领一件可用铭物'},
    RL_017={name='并肩疾行',icon='行',note='碰触队友 · 冷却10秒',min_players=2,move_pct=25,duration_s=5,cooldown_s=10},
    RL_018={name='拾屑回生',icon='生',note='亲自拾取灵屑时触发',chance_pct=15,heal=1},
    RL_019={name='负甲锋',icon='锋',note='每点护甲提高1%伤害',damage_per_armor_pct=1,move_per_armor_pct=-.25},
    RL_020={name='定期奇遇',icon='遇',note='有效幸运最高为0',luck_max=0,guaranteed_legendary_every_levels=5},
    RL_021={name='同路甲',icon='伴',note='队友4.8米内生效',min_players=2,max_armor_per_ally=20,full_cm=100,step_cm=20},
    RL_022={name='静候疾行',icon='静',note='每秒站定加1层，走动减1层',stack_interval_s=1,max_stacks=5,move_per_stack_pct=6},
    RL_023={name='背水甲',icon='背',note='生命≤60%/40%/20%',tiers={{hp_pct=60,armor=30},{hp_pct=40,armor=60},{hp_pct=20,armor=90}}},
    RL_024={name='暴击回流',icon='流',note='暴击敌人时回复自身',crit_damage_to_heal_pct=.3},
}

function Relics.attunement_count(build)
    if not build.attunements then return 0 end
    local count=0
    for _,elements in pairs(build.attunements) do count=count+#elements end
    return count
end

function Relics.companion_points(distance)
    local rule=Relics.cards.RL_021
    -- Trial curve. Round the center distance once, to the same .001 cm precision as pickups.
    local milli_cm=math.floor(distance*1000+.5)
    local zero_cm=rule.full_cm+rule.max_armor_per_ally*rule.step_cm
    return math.max(0,math.min(rule.max_armor_per_ally,(zero_cm*1000-milli_cm)//(rule.step_cm*1000)))
end

local function health_tier(hp,maximum,tiers,field)
    if hp<=0 or maximum<=0 then return 0 end
    for i=#tiers,1,-1 do
        -- Compute the threshold in native HP units so equality survives the
        -- engine's fixed-point rounding for fractional maximum health.
        if hp<=maximum*tiers[i].hp_pct/100 then return tiers[i][field] end
    end
    return 0
end

function Relics.backwater_points(hp,maximum)
    return health_tier(hp,maximum,Relics.cards.RL_023.tiers,'armor')
end

function Relics.risk_stride_percent(hp,maximum)
    return health_tier(hp,maximum,Relics.cards.RL_003.tiers,'move_pct')
end

-- Hundredths of a percentage point, so fractional HP and the team's XP carry stay deterministic.
function Relics.peril_xp_basis_points(hp,maximum)
    if hp<=0 or maximum<=0 then return 0 end
    local rule=Relics.cards.RL_013
    local missing=rule.zero_hp_pct-hp/maximum*100
    local fraction=math.max(0,math.min(1,missing/(rule.zero_hp_pct-rule.full_hp_pct)))
    return math.floor(fraction*rule.max_xp_bonus_pct*100+.5)
end

function Relics.armor(build,companion,backwater)
    local held=build and build.relics
    if not held then return 0 end
    return (held.RL_004 and 10*(build.relic_objectives or 0) or 0)
        +(held.RL_005 and (build.relic_level or 1) or 0)
        +(held.RL_021 and (companion or build.companion_armor or 0) or 0)
        +(held.RL_023 and (backwater or build.backwater_armor or 0) or 0)
end

function Relics.party_eligible(id,seats)
    local card=Relics.cards[id]
    return card~=nil and (not card.min_players or (seats or 1)>=card.min_players)
end

function Relics.preview(build,id,seats)
    local card=Relics.cards[id]
    if not build or not Relics.party_eligible(id,seats) then return nil end
    if (build.locked_relics and build.locked_relics[id]) or (build.relics and build.relics[id]) then return nil end
    local value
    if id=='RL_001' then
        local per_slot=card.element_damage_per_infusion_pct
        value=('每槽+%d%% 共+%d%%'):format(per_slot,Relics.attunement_count(build)*per_slot)
    elseif id=='RL_002' then value=('施法速度 +%d%%'):format(card.stationary_cast_speed_pct)
    elseif id=='RL_003' then value=('移速 +%d/%d/%d%%'):format(card.tiers[1].move_pct,card.tiers[2].move_pct,card.tiers[3].move_pct)
    elseif id=='RL_004' then value=('已完成 %d 个 · 护甲 +%d'):format(build.relic_objectives or 0,10*(build.relic_objectives or 0))
    elseif id=='RL_005' then value=('当前护甲 +%d'):format(build.relic_level or 1)
    elseif id=='RL_006' then value=('幸运 +%d · 最多 +%d'):format(card.luck_per_skip,card.max_luck)
    elseif id=='RL_007' then value=('队友各回复本人实回量的%d%%'):format(card.shared_potion_heal_pct)
    elseif id=='RL_008' then value=('每瓶最大生命 +%d'):format(card.max_health_per_potion)
    elseif id=='RL_009' then value=('回复护甲减免后被躲伤害的%d%%'):format(card.heal_of_dodged_damage_pct)
    elseif id=='RL_010' then value=('移速 +%d%%，持续 %d 秒'):format(card.move_pct,card.duration_s)
    elseif id=='RL_011' then value=('每次增伤 %d%%、暴伤 +%d 个百分点'):format(card.damage_per_revive_pct,card.crit_damage_per_revive_pct)
    elseif id=='RL_012' then value=('每个目标 +%d%%，当前 +%d%%'):format(card.healing_per_objective_pct,(build.relic_objectives or 0)*card.healing_per_objective_pct)
    elseif id=='RL_013' then value=('生命 ≤%d%% 时经验 +%d%%'):format(card.full_hp_pct,card.max_xp_bonus_pct)
    elseif id=='RL_014' then value='回复最大生命的 10%'
    elseif id=='RL_015' then value=('每张素品通用升级 · 暴伤 +%d 个百分点'):format(card.crit_damage_per_common_pct)
    elseif id=='RL_016' then value='同一原匣只再生一箱'
    elseif id=='RL_017' then value=('双方移速+%d%% · %d秒'):format(card.move_pct,card.duration_s)
    elseif id=='RL_018' then value=('%d%%概率回复%d点生命'):format(card.chance_pct,card.heal)
    elseif id=='RL_019' then value=('每点护甲使移速%g%%'):format(card.move_per_armor_pct)
    elseif id=='RL_020' then value=('每升%d级保底一张圣遗'):format(card.guaranteed_legendary_every_levels)
    elseif id=='RL_021' then value=('%g米内每人+%d甲'):format(card.full_cm/100,card.max_armor_per_ally)
    elseif id=='RL_022' then value=('移速+%d%%/层 · 最多%d层'):format(card.move_per_stack_pct,card.max_stacks)
    elseif id=='RL_023' then value=('护甲 +%d / %d / %d'):format(card.tiers[1].armor,card.tiers[2].armor,card.tiers[3].armor)
    elseif id=='RL_024' then value=('回复实际伤害的%g%%'):format(card.crit_damage_to_heal_pct) end
    return {id=id,name=card.name,category='relic',before=0,after=1,before_rank=0,after_rank=1,unit='件',display_value=value}
end

function Relics.on_objective(hero)
    local build=hero.build
    build.relic_objectives=(build.relic_objectives or 0)+1
end

-- Only the original direct heal is amplified. A shared potion distributes
-- half the actual HP restored by its owner, after that owner's cap.
function Relics.healing_bonus(build)
    if not (build and build.relics and build.relics.RL_012) then return 0 end
    return (build.relic_objectives or 0)*Relics.cards.RL_012.healing_per_objective_pct
end

function Relics.heal_amount(hero,base)
    local bonus=Relics.healing_bonus(hero.build)
    if bonus==0 then return base end
    return base*(100+bonus)/100
end

function Relics.reset(build)
    build.relics,build.relic_level,build.relic_objectives,build.armor_edge_guard=nil,nil,nil,nil
    build.omen_count=nil
    build.saved_luck=nil
    build.rescue_power_stacks=nil
    build.common_refine_stacks=nil
    build.companion_armor,build.backwater_armor=nil,nil
    build.still_stride_stacks,build.still_stride_move_pct=nil,nil
    build.stationary_cast_speed_pct=nil
    build.risk_stride_move_pct=nil
end

function Relics.on_level(hero,level,record)
    local build=hero.build
    if level<=(build.relic_level or 1) then return end
    build.relic_level=level
    if not (build.relics and build.relics.RL_014) or hero.ghost or hero.locked or hero.departed then return end
    local unit=hero.unit
    if not unit or not unit:is_exist() or not unit:is_alive() then return end
    local hp,maximum=unit:get_hp(),unit:get_attr('最大生命')
    if hp<=0 or maximum<=0 then return end
    local base=maximum/10
    local requested=Relics.heal_amount(hero,base)
    if hp<maximum then unit:set_hp(math.min(maximum,hp+requested)) end
    if record then
        local after=unit:get_hp()
        record('RELIC_LEVEL_HEAL',('player=%d level=%d before=%.9f after=%.9f max=%.9f'):format(hero.id,level,hp,after,maximum)
            ..HealthReceipt.heal_fields(base,requested/base,requested,hp,after,maximum))
    end
end

function Relics.on_shard_pickup(hero,shard_id,record)
    local held=hero and hero.build and hero.build.relics
    if not (held and held.RL_018) or hero.ghost or hero.locked or hero.departed then return 0 end
    if not hero.player or not hero.player:is_alive() then return 0 end
    local unit=hero.unit
    if not unit or not unit:is_exist() or not unit:is_alive() then return 0 end
    local before,maximum=unit:get_hp(),unit:get_attr('最大生命')
    if before<=0 or maximum<=0 then return 0 end

    local rule=Relics.cards.RL_018
    local seed=y3.math.get_random_seed()
    local roll=GameAPI.get_random_int(1,100)
    local hit=roll<=rule.chance_pct
    local base=hit and rule.heal or 0
    local requested=Relics.heal_amount(hero,base)
    local after=before
    if hit and before<maximum then
        unit:set_hp(math.min(maximum,before+requested))
        after=unit:get_hp()
    end
    local restored=after-before
    record('RELIC_SHARD_HEAL',('player=%d shard=%s seed=%d roll=%d chance=%d hit=%d before=%.6f after=%.6f max=%.6f restored=%.6f')
        :format(hero.id,shard_id,seed,roll,rule.chance_pct,hit and 1 or 0,before,after,maximum,restored)
        ..HealthReceipt.heal_fields(base,Relics.heal_amount(hero,1),requested,before,after,maximum))
    return restored
end

return Relics
