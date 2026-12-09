-- Run upgrades from combat_catalog.json. A missing rarity is never offered.
local Common={}
Common.names={'素品','精制','秘藏','圣遗'}
Common.rotation={'UG_001','UG_002','UG_003','UG_004','UG_005','UG_009','UG_010','UG_011','UG_012','UG_013',
    'UG_006','UG_007','UG_008'}
Common.cards={
    UG_001={name='壮息',stat='max_health',unit='点',values={100,200,300,400},note='提高上限并补入新增生命'},
    UG_002={name='复息',stat='regen',unit='点/秒',values={1,2,3,4},note='每秒恢复生命'},
    UG_003={name='筑壁',stat='armor',unit='点',values={16,26,36,50},note='增加护甲，降低所受伤害'},
    UG_004={name='轻避',stat='dodge_pct',unit='%',values={4,6,9,12},soft_cap=75,note='提高闪避概率'},
    UG_005={name='疾步',stat='move_pct',unit='%',values={8,12,18},note='提高移动速度'},
    UG_006={name='强术',stat='damage_pct',unit='%',values={5,10,15,20},opening=2},
    UG_007={name='扩术',stat='size_pct',unit='%',values={[2]=12,[3]=15,[4]=18},opening=2},
    UG_008={name='疾术',stat='cast_speed_pct',unit='%',values={6,9,12,18},opening=2},
    UG_009={name='准术',stat='crit_chance_pct',unit='%',values={4,6,9,12},soft_cap=80,note='提高术式暴击概率'},
    UG_010={name='锐术',stat='crit_damage_pct',unit='%',values={10,20,35,50},note='提高暴击伤害倍率'},
    UG_011={name='广引',stat='pickup_range_pct',unit='%',values={8,12,18,24},note='提高灵石吸取距离'},
    UG_012={name='精进',stat='xp_pct',unit='%',values={7,12,17,21},soft_cap=200,note='提高所收灵石的共享经验'},
    UG_013={name='好运',stat='luck',unit='点',values={2,4,6,8},soft_cap=25,note='提高通用卡高档概率'},
}

function Common.bonus(state,id)
    local values=state and state.common_bonuses
    if values and values[id]~=nil then return values[id] end
    local card=Common.cards[id]
    -- Builds created before rarity support used the opening value for every stack.
    return state and (state[id] or 0)*card.values[card.opening or 1] or 0
end

function Common.tier(luck,roll)
    -- At 25 luck the pool stops offering UG_013. A drawn card or later RL_006
    -- stacks can still raise effective luck above that offer threshold.
    if roll<710-12*luck then return 1 end
    if roll<960-7*luck then return 2 end
    if roll<1000-3*luck then return 3 end
    return 4
end

return Common
