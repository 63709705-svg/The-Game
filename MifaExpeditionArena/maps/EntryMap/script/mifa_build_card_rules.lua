-- Spell-specific upgrade effects and the unlocks used by both build validation and combat.
local cards={
    UG_006={stat='damage',unit='点'},
    UG_007={stat='radius',unit='厘米'},
    UG_008={stat='frequency',unit='发/秒'},
    AU_005={name='驻锋',owner='SP_002',stat='stationary_damage',unit='点',percent=25,max_rank=4},
    AU_007={name='珠串',stat='burst_count',unit='发',max_rank=1},
    AU_008={name='珠裂',stat='split_count',unit='枚',max_rank=6},
    AU_009={name='珠猎',stat='damage',unit='点',percent=35,max_rank=1},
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
    AU_021={name='猎辉',owner='SP_008',stat='damage',unit='点',percent=35,max_rank=1},
    AU_022={name='添偶',owner='SP_010',stat='familiars_per_cast',unit='只',max_rank=6},
    AU_072={name='余震',owner='SP_005',stat='aftershock_radius',unit='厘米',max_rank=1},
    AU_076={name='烬弹分裂',owner='SP_009',stat='bomb_children',unit='枚',max_rank=1},
    AU_077={name='跃烬弹',owner='SP_009',stat='bomb_bounces',unit='次',max_rank=1},
    AU_067={name='穿刃',owner='SP_014',stat='blade_targets',unit='个',max_rank=6},
}
local cardinal_axes={{1,0},{0,1},{-1,0},{0,-1}}
-- Ranks fill opposite gaps in pairs without changing earlier directions.
for _,angle in ipairs({45,225,135,315,22.5,202.5}) do
    local radians=math.rad(angle)
    cardinal_axes[#cardinal_axes+1]={math.cos(radians),math.sin(radians)}
end
return {cards=cards,expanded=expanded_imprints,cardinal_axes=cardinal_axes}
