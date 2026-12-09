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

return bind_geometry
