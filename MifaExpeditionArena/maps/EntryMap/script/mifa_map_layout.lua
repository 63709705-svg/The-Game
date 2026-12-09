-- MP_001. Coordinates and clearances are in centimetres; north is +X, east is +Y.
local layout = {
    map_id = 'MP_001',
    minimap_half_extent = 6400, -- Original playable terrain in cm, excluding the outer camera scenery.
    bounds = { min_x = -6272, max_x = 6272, min_y = -6272, max_y = 6272 },
    wall_thickness = 64,
    obstacle_nav_padding = 50,
    -- Walk around the wall centreline in order. The final west terrace closes on the first point.
    boundary = {
        {-5510,-5580}, {-5510,-4640}, {-6140,-4640}, {-6140,-2700}, {-5670,-2700},
        {-5670,-1850}, {-5280,-1850}, {-5280,-750}, {-5900,-750}, {-5900,1920},
        {-6170,1920}, {-6170,4020}, {-5540,4020}, {-5540,5500},
        {-3950,5500}, {-3950,6120}, {-1680,6120}, {-1680,5480}, {-480,5480},
        {-480,5850}, {1420,5850}, {1420,5350}, {2520,5350}, {2520,6080},
        {4300,6080}, {4300,5550}, {5580,5550},
        {5580,4330}, {6160,4330}, {6160,1800}, {5560,1800}, {5560,780},
        {6020,780}, {6020,-1470}, {5480,-1470}, {5480,-2800}, {6050,-2800},
        {6050,-4660}, {5460,-4660}, {5460,-5630},
        {3400,-5630}, {3400,-6170}, {1010,-6170}, {1010,-5430}, {-450,-5430},
        {-450,-5930}, {-2400,-5930}, {-2400,-5290}, {-3610,-5290}, {-3610,-6030},
        {-4770,-6030}, {-4770,-5580},
    },
    obstacles = {
        { id = 'west_outcrop',       x = 1152,  y = -1664, radius = 256 },
        { id = 'split_spine',        x = 1730,  y = -2000, radius = 180 },
        { id = 'low_watch',          x = -1320, y = -1330, radius = 190 },
        { id = 'southwest_spur',     x = -2310, y = -1920, radius = 365 },
        { id = 'eastern_rise',       x = 800,   y = 2380,  radius = 320 },
        { id = 'northern_shelf',     x = 2450,  y = -1110, radius = 375 },
        { id = 'southern_rise',      x = -2550, y = 1600,  radius = 360 },
        { id = 'northwest_crag',     x = 4690,  y = -3970, radius = 530 },
        { id = 'west_bluff',         x = -1250, y = -4940, radius = 410 },
        { id = 'southeast_crag',     x = -4550, y = 3810,  radius = 440 },
        { id = 'northeast_rocks',    x = 4390,  y = 4470,  radius = 475 },
        { id = 'southwest_boulders', x = -4360, y = -3860, radius = 390 },
        { id = 'east_basalt',        x = -1320, y = 2140,  radius = 260 },
        { id = 'north_buttress',     x = 4460,  y = -2080, radius = 200 },
        { id = 'east_pass_ledge',    x = 1700,  y = 2950,  radius = 150 },
        { id = 'east_path_cairn',    x = -2110, y = 4630,  radius = 160 },
        { id = 'spawn_root',         x = -910,  y = -745,  radius = 100, kind = 'stump' },
        { id = 'spawn_milestone',    x = -690,  y = -1080, radius = 105, kind = 'pillar' },
        { id = 'west_root',          x = 475,   y = -2140, radius = 120, kind = 'stump' },
        { id = 'west_milestone',     x = 520,   y = -2730, radius = 98,  kind = 'pillar' },
        { id = 'grove_root',         x = -2440, y = 2170,  radius = 130, kind = 'stump' },
        { id = 'grove_remnant',      x = -1780, y = 1730,  radius = 96,  kind = 'stump' },
        { id = 'pass_marker',        x = 4590,  y = 1350,  radius = 125, kind = 'pillar' },
        { id = 'pass_marker_twin',   x = 4840,  y = 1900,  radius = 91,  kind = 'pillar' },
        { id = 'western_stump',      x = -2980, y = -4650, radius = 118, kind = 'stump' },
        { id = 'eastern_column',     x = 1880,  y = 4770,  radius = 116, kind = 'pillar' },
        { id = 'south_marker',       x = -4630, y = -870,  radius = 114, kind = 'pillar' },
        { id = 'south_marker_root',  x = -4780, y = -1510, radius = 102, kind = 'stump' },
    },
    -- Geometry for MP_001 painting and director clearances. OB_001 reads the baked surface.
    road_half_width = 350,
    roads = {
        { {-3540,-2440}, {-2340,-3520}, {-260,-3710}, {1930,-3530}, {3410,-2260},
          {3590,200}, {3120,2390}, {1660,3760}, {-480,3950}, {-2260,3300},
          {-3640,2270}, {-3960,60}, {-3540,-2440} },
        { {-260,-3710}, {-460,-2220}, {-150,-790}, {100,240}, {90,1330}, {-480,3950} },
        { {-3960,60}, {-2250,160}, {-1030,280}, {100,240}, {1570,570}, {3590,200} },
    },
    regions = {
        spawn = { x = 0, y = 0, radius = 900 },
        rescue = { x = -340, y = 380, radius = 300 },
        event_west = { x = -710, y = -2560, radius = 380 },
        event_east = { x = 2040, y = 1730, radius = 420 },
        boss = { x = 3110, y = 1300, radius = 720 },
    },
    -- EN_001 出生带，厘米。每次生成仍检查当前玩家、岩障、墙和原生导航。
    enemy_spawn_points = {
        {id='start_south', x=-1190,y=-170}, {id='start_southeast',x=-730,y=930},
        {id='start_southwest',x=-530,y=-1320}, {id='start_north',x=1010,y=230},
        {id='start_east',x=140,y=1180}, {id='start_west',x=-100,y=-1300},
        {id='inner_sw',x=-1870,y=-700}, {id='inner_se',x=-1700,y=800},
        {id='inner_nw',x=1880,y=-1110}, {id='inner_ne',x=1730,y=1430},
        {id='loop_s',x=-3900,y=0}, {id='loop_n',x=3550,y=0},
        {id='loop_w',x=-170,y=-3720}, {id='loop_e',x=-480,y=3950},
        {id='loop_sw',x=-3000,y=-2980}, {id='loop_nw',x=2910,y=-2650},
        {id='loop_se',x=-3250,y=2550}, {id='loop_ne',x=2400,y=3070},
        {id='outer_w',x=1360,y=-5000}, {id='outer_e',x=1170,y=5100},
        {id='outer_s',x=-5150,y=-1290}, {id='outer_n',x=5100,y=-1060},
        {id='far_sw',x=-5280,y=-4970}, {id='far_nw',x=5240,y=-4930},
        {id='far_se',x=-5140,y=4900}, {id='far_ne',x=5160,y=5100},
    },
}

local function line_distance_squared(line,x,y)
    local best=math.huge
    for i=2,#line do
        local a,b=line[i-1],line[i]
        local dx,dy=b[1]-a[1],b[2]-a[2]
        local t=math.max(0,math.min(1,((x-a[1])*dx+(y-a[2])*dy)/(dx*dx+dy*dy)))
        local ex,ey=x-(a[1]+t*dx),y-(a[2]+t*dy)
        best=math.min(best,ex*ex+ey*ey)
    end
    return best
end

local function bind_geometry(layout)
function layout.road_distance(x,y)
    local closest,branches=math.huge,0
    for _,line in ipairs(layout.roads) do
        local distance=line_distance_squared(line,x,y)
        closest=math.min(closest,distance)
        if distance<=layout.road_half_width^2 then branches=branches+1 end
    end
    return math.sqrt(closest),branches
end

-- The boundary segments are axis aligned. The wall and its square corner caps use
-- the same closed rectangles as the native collision areas.
function layout.contains(x,y,pad)
    local half=layout.wall_thickness/2+(pad or 0)
    local inside=false
    local a=layout.boundary[#layout.boundary]
    for _,b in ipairs(layout.boundary) do
        if x>=math.min(a[1],b[1])-half and x<=math.max(a[1],b[1])+half
            and y>=math.min(a[2],b[2])-half and y<=math.max(a[2],b[2])+half then return false end
        if a[1]==b[1] and ((a[2]>y)~=(b[2]>y)) and a[1]>x then inside=not inside end
        a=b
    end
    return inside
end

-- Midpoints of four representative re-entrant profiles, nearest their visible turn.
function layout.wall_probes()
    local sides={{'north','W',1,0,-1820},{'south','S',-1,0,-1080},
        {'east','D',0,1,1810},{'west','A',0,-1,-2690}}
    for _,s in ipairs(sides) do
        local a=layout.boundary[#layout.boundary]
        for _,b in ipairs(layout.boundary) do
            local i=s[3]~=0 and 1 or 2
            local j=3-i
            if a[i]==b[i] and a[i]*(s[3]+s[4])>0
                and s[5]>math.min(a[j],b[j]) and s[5]<math.max(a[j],b[j]) then
                s[6]=math.abs(a[i])-layout.wall_thickness/2
                break
            end
            a=b
        end
        assert(s[6],'wall probe misses boundary')
    end
    return sides
end

return layout
end

layout.bind_geometry=bind_geometry
return bind_geometry(layout)
