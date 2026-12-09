-- MP_002: centimetres in the same world frame as native navigation and the minimap.
local layout = {
    map_id='MP_002',name='霜碑荒庭',minimap_half_extent=6400,
    bounds={min_x=-4750,max_x=4750,min_y=-4750,max_y=4750},
    wall_thickness=64,obstacle_nav_padding=50,road_half_width=240,
    boundary = {
        {-4300,-3400},{-3650,-3400},{-3650,-4400},{-1350,-4400},{-1350,-4000},
        {1150,-4000},{1150,-4450},{3250,-4450},{3250,-3600},{4300,-3600},
        {4300,-1500},{4650,-1500},{4650,1200},{4250,1200},{4250,3650},
        {3050,3650},{3050,4300},{500,4300},{500,3950},{-1450,3950},
        {-1450,4450},{-3550,4450},{-3550,3300},{-4300,3300},{-4300,1150},
        {-4650,1150},{-4650,-900},{-4300,-900},
    },
    obstacles = {
        {id='west_stele',x=-1050,y=-1700,radius=155,kind='pillar'},
        {id='west_stele_twin',x=850,y=-1650,radius=155,kind='pillar'},
        {id='clock_pier',x=1810,y=800,radius=235,kind='pillar'},
        {id='sunken_ice',x=-1710,y=1640,radius=275},
        {id='crypt_sill',x=-2850,y=-1650,radius=250},
        {id='gallery_ridge',x=2950,y=-2350,radius=310},
        {id='landing_plinth',x=1950,y=2630,radius=190,kind='pillar'},
        {id='court_gate',x=-2970,y=2000,radius=155,kind='pillar'},
    },
    roads = {
        {{-3200,-2600},{-900,-3000},{1400,-2850},{3100,-1380},{3350,1150},{2450,3150},{-450,3000},{-3000,2900},{-3400,0},{-3200,-2600}},
        {{-900,-3000},{-400,-1600},{0,0},{700,1300},{-450,3000}},
        {{-3400,0},{-1550,-250},{0,0},{1400,-300},{3100,-1380}},
    },
    regions = {
        spawn={x=0,y=0,radius=530},rescue={x=-400,y=340,radius=245},
        event_west={x=-1150,y=-2810,radius=400},event_east={x=1890,y=1680,radius=420},
        boss={x=2930,y=430,radius=710},
    },
    enemy_spawn_points={
        {id='inner_n',x=1010,y=260},{id='inner_e',x=0,y=1150},{id='inner_s',x=-1150,y=0},
        {id='inner_w',x=-190,y=-1200},{id='arc_sw',x=-2400,y=-850},{id='arc_se',x=-2060,y=750},
        {id='arc_nw',x=2000,y=-1120},{id='arc_ne',x=1820,y=1630},{id='west',x=-200,y=-3150},
        {id='east',x=400,y=3290},{id='north',x=3300,y=-500},{id='south',x=-3440,y=400},
        {id='far_sw',x=-2990,y=-3070},{id='far_nw',x=2330,y=-3340},{id='far_se',x=-2600,y=3350},{id='far_ne',x=2550,y=3200},
    },
    ice={
        {id='ice_west',x=-120,y=-970,rx=470,ry=650},
        {id='ice_clock',x=1140,y=1050,rx=390,ry=620},
        {id='ice_steps',x=-2520,y=540,rx=560,ry=470},
    },
    thorns={
        {id='thorn_gate',x=-830,y=900,radius=205},
        {id='thorn_gallery',x=370,y=-2310,radius=235},
        {id='thorn_steps',x=-2470,y=2500,radius=215},
    },
    springs={
        {id='spring_west',x=1030,y=-660,radius=260,offset=0},
        {id='spring_east',x=-1440,y=2420,radius=260,offset=60},
        {id='spring_boss',x=2930,y=720,radius=260,offset=100},
    },
}
return require('mifa_map_layout').bind_geometry(layout)
