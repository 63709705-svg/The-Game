-- Ordered configuration rows. The loader indexes them before a room uses any build.
local catalog='秘法远征_策划资料包_20261028/数据/combat_catalog.json'

return {
    default_role='CH_001',
    friendly_fire=true,
    spell_units={
        damage='点',radius='厘米',range='厘米',frequency='次/秒',speed='厘米/拍',
        gap='拍',lifetime_ticks='拍',targets='个',projectiles='个',fx='资源ID',
    },
    role_units={
        signature_size_pct='%',hitbox_pct='%',road_speed_pct='%',trait_value='继承通用升级单位',
    },
    sources={
        spells={
            evidence='D',source_url=catalog,source_version='2026-10-28 策划目录 / 2026-12-07 试玩配置',
            status='术式名称与机制对照目录 spell 条目。伤害、厘米尺寸、20 Hz 节奏与缺值采用本项目试玩参数。',
        },
        upgrades={
            evidence='D',source_url=catalog,source_version='2026-10-28 策划目录 / 2026-12-07 试玩配置',
            status='通用升级名称及稀有度候选值对照目录 upgrade 条目。缺档保持禁用，开局档位与软上限采用本项目试玩规则。',
        },
        roles={
            evidence='D',source_url=catalog,source_version='2026-10-28 策划目录 / 2026-12-07 试玩配置',
            status='已开放两名角色对照目录 character 条目。起始术式、签名与特性按本项目已启用字段生效。',
        },
    },
    spells={
        {id='SP_003',name='逐影珠',damage=10,radius=40,frequency=1.0},
        {id='SP_007',name='伏燃印',damage=20,radius=170,frequency=.60},
        {id='SP_013',name='蚀光涡',damage=10,radius=200,frequency=.25},
        -- 伤害、频率参考目录，尺寸与连发间隔沿用项目实测参数。
        {id='SP_006',spell='SP_006',imprint='AU_014',name='四向契石',damage=118,frequency=1.46,speed=40,range=640,radius=24,gap=4,projectiles=4},
        {id='SP_011',name='贯烛矢',damage=140,frequency=.44,range=900,radius=24,speed=60,fx=101743},
        -- 范围按已有场地术式的试玩比例从 2.23 换算为 223 厘米。
        {id='SP_018',name='炽灯域',damage=51,radius=223,frequency=1.8},
        -- 行震印与伏燃印暂用同一组场地尺寸和节奏。
        {id='SP_005',name='行震印',damage=20,radius=170,frequency=.60},
        -- 目录距离 7.5 按试玩比例换算为厘米。
        {id='SP_001',name='引灯束',damage=104,radius=750,frequency=1.9},
        {id='SP_002',name='巡刃环',damage=128,radius=184,frequency=.2},
        -- 每一段从游翎当前位置搜索，目录距离 8 按试玩比例换算为厘米。
        {id='SP_004',name='游翎',damage=165,radius=800,frequency=.4,targets=3},
        {id='SP_008',name='坠辉',damage=201,radius=120,range=1300,frequency=.87},
        {id='SP_012',name='回弦刃',damage=57,radius=95,range=485,frequency=.53},
        {id='SP_010',name='巡火偶',damage=128,radius=480,frequency=.21,lifetime_ticks=88},
        {id='SP_009',name='抛烬弹',damage=149,radius=144,range=360,frequency=.28},
        {id='SP_014',name='前驱刃',damage=42,radius=22,range=720,frequency=.75},
        {id='SP_015',name='脊岩径',damage=48,radius=55,frequency=.32},
        {id='SP_016',name='烛桩连阵',damage=47,radius=36,frequency=.08,lifetime_ticks=200},
        {id='SP_017',name='夹岩击',damage=180,radius=300,range=650,frequency=.35},
        {id='SP_019',name='落锥阵',damage=80,radius=50,range=1500,frequency=.53},
        {id='SP_020',name='旋镰卫',damage=140,radius=250,frequency=.2},
        {id='SP_021',name='掠幕斩',damage=138,radius=300,range=200,frequency=.75},
        {id='SP_022',name='哨藤',damage=119,radius=300,frequency=.27,lifetime_ticks=100},
        -- SP_023～025 的原目录只有行为方向，战斗数值使用本项目试玩设定。
        {id='SP_023',name='掷命方',damage=140,radius=140,range=360,frequency=.25},
        {id='SP_024',name='碎地潮',damage=48,radius=100,range=700,frequency=.50},
        {id='SP_025',name='追猎轮',damage=96,radius=48,range=800,frequency=.55},
    },
    upgrades={
        {id='UG_001',name='壮息',stat='max_health',unit='点',values={100,200,300,400},note='提高上限并补入新增生命'},
        {id='UG_002',name='复息',stat='regen',unit='点/秒',values={1,2,3,4},note='每秒恢复生命'},
        {id='UG_003',name='筑壁',stat='armor',unit='点',values={16,26,36,50},note='增加护甲，降低所受伤害'},
        {id='UG_004',name='轻避',stat='dodge_pct',unit='%',values={4,6,9,12},soft_cap=75,note='提高闪避概率'},
        {id='UG_005',name='疾步',stat='move_pct',unit='%',values={8,12,18},note='提高移动速度'},
        {id='UG_009',name='准术',stat='crit_chance_pct',unit='%',values={4,6,9,12},soft_cap=80,note='提高术式暴击概率'},
        {id='UG_010',name='锐术',stat='crit_damage_pct',unit='%',values={10,20,35,50},note='提高暴击伤害倍率'},
        {id='UG_011',name='广引',stat='pickup_range_pct',unit='%',values={8,12,18,24},note='提高灵屑吸取距离'},
        {id='UG_012',name='精进',stat='xp_pct',unit='%',values={7,12,17,21},soft_cap=200,note='提高所收灵屑的共享经验'},
        {id='UG_013',name='好运',stat='luck',unit='点',values={2,4,6,8},soft_cap=25,note='提高通用卡高档概率'},
        {id='UG_006',name='强术',stat='damage_pct',unit='%',values={5,10,15,20},opening=2},
        {id='UG_007',name='扩术',stat='size_pct',unit='%',values={[2]=12,[3]=15,[4]=18},opening=2},
        {id='UG_008',name='疾术',stat='cast_speed_pct',unit='%',values={6,9,12,18},opening=2},
    },
    roles={
        {id='CH_001',name='闻烛',spell='SP_003',signature_size_pct=25,trait={card='UG_013',value=2,label='幸运 +%d'}},
        {id='CH_002',name='赫照',spell='SP_018',signature_size_pct=33,hitbox_pct=-25,road_speed_pct=7,trait={card='UG_004',value=7,label='闪避 +%d%%'}},
    },
}
