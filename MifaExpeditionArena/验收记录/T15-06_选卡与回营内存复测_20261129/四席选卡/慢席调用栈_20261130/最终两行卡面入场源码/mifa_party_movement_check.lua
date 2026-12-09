-- Test input for four independent players. Each move goes through the usual walk order.
local Movement = {}
local headings = {}
for i=0,15 do
    local angle=i*math.pi/8
    headings[i+1]={x=math.cos(angle),y=math.sin(angle)}
end
local starts={{1,-1},{1,1},{-1,-1},{-1,1}}

local function distance(x,y)
    return math.sqrt(x*x+y*y)
end

-- Score only what is visible in the arena: pursuing enemies, nearby players,
-- rocks, announced firing lanes and dropped experience. Never change actor state.
local function danger(x,y,threats,lanes)
    local penalty=0
    for _,t in ipairs(threats) do
        local d=distance(x-t.x,y-t.y)
        penalty=penalty+math.max(0,t.radius-d)^2/t.radius*t.weight
    end
    for _,lane in ipairs(lanes) do
        local dx,dy=x-lane.x,y-lane.y
        local along=dx*lane.dx+dy*lane.dy
        if along>=-80 and along<=lane.span+60 then
            penalty=penalty+math.max(0,175-math.abs(dx*lane.dy-dy*lane.dx))*5
        end
    end
    return penalty
end

function Movement.new(ctx)
    local departed_camp,previous={},{}
    return function(tick)
        local objects={}
        for _,mob in ipairs(ctx.enemies.targets()) do
            local p=mob.unit:get_point()
            objects[#objects+1]={x=p:get_x(),y=p:get_y(),radius=mob.kind=='EN_005' and 360 or 640,weight=6}
        end
        for _,rock in ipairs(ctx.layout.obstacles) do
            objects[#objects+1]={x=rock.x,y=rock.y,radius=rock.radius+215,weight=8}
        end
        local party={}
        local ghosts={}
        for id=1,4 do
            local hero=ctx.combat.hero(id)
            if ctx.combat.alive(hero) then
                local p=hero.unit:get_point()
                party[id]={point=p,x=p:get_x(),y=p:get_y(),hero=hero}
                objects[#objects+1]={x=p:get_x(),y=p:get_y(),radius=620,weight=2,id=id}
            elseif hero and hero.ghost_unit and hero.ghost_unit:is_exist() then
                ghosts[#ghosts+1]=hero.ghost_unit
            end
        end
        if #ghosts>0 and ctx.rescue.state().remaining>0 then
            for _,ghost in ipairs(ghosts) do
                local p=ghost:get_point()
                local nearest,range=nil,math.huge
                for id=1,4 do
                    local ally=party[id]
                    if ally then
                        local d=p:get_distance_with(ally.point)
                        if d<range then nearest,range=ally.point,d end
                    end
                end
                if nearest then ghost:move_to_pos(nearest) end
            end
        end
        local lanes=ctx.enemies.visible_lanes()
        local orbs=ctx.growth.orbs()
        for id=1,4 do
            local player=party[id]
            if player then
                local x,y=player.x,player.y
                local r=math.max(1,distance(x,y))
                local gx,gy=starts[id][1],starts[id][2]
                if r>2000 then departed_camp[id]=true end
                if departed_camp[id] then
                    local inward=math.max(-1.5,math.min(1.5,(2550-r)/500))
                    gx,gy=(-y+inward*x)/r,(x+inward*y)/r
                end
                local length=distance(gx,gy)
                gx,gy=gx/length,gy/length
                local nearest_orb,orb_distance=nil,450
                for _,orb in ipairs(orbs) do
                    local d=distance(orb.x-x,orb.y-y)
                    if d<orb_distance then nearest_orb,orb_distance=orb,d end
                end
                local threats={}
                for _,obj in ipairs(objects) do
                    if obj.id~=id and distance(obj.x-x,obj.y-y)<obj.radius+600 then
                        threats[#threats+1]=obj
                    end
                end
                local choices={}
                for i,d in ipairs(headings) do
                    local nx,ny=x+350*d.x,y+350*d.y
                    if ctx.layout.contains(nx,ny,85) then
                        local score=120*(gx*d.x+gy*d.y)
                            -danger(x+d.x*100,y+d.y*100,threats,lanes)
                            -danger(nx,ny,threats,lanes)*.8
                        if previous[id] then score=score+36*(d.x*previous[id].x+d.y*previous[id].y) end
                        if nearest_orb then
                            score=score+.30*(orb_distance-distance(nx-nearest_orb.x,ny-nearest_orb.y))
                        end
                        choices[#choices+1]={score=score,index=i}
                    end
                end
                table.sort(choices,function(a,b)
                    if a.score==b.score then return a.index<b.index end
                    return a.score>b.score
                end)
                for _,choice in ipairs(choices) do
                    local d=headings[choice.index]
                    local goal=ctx.point(x+350*d.x,y+350*d.y)
                    if player.hero.unit:can_walk_to(player.point,goal) then
                        player.hero.unit:move_to_pos(goal)
                        previous[id]=d
                        break
                    end
                end
                if tick%120==1 then
                    ctx.record('NATURAL_STEER',('seat=%d x=%.1f y=%.1f hp=%.2f'):format(id,x,y,player.hero.unit:get_hp()))
                end
            end
        end
    end
end
return Movement
