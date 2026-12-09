-- Isolated experiment. The production screen projection draws independently.
local Fan={}
local function supported(lanes)
    if #lanes~=3 then return false end
    local mid=lanes[2]
    local expected_dot=math.cos(math.rad(24))
    local last_cross
    for i,s in ipairs(lanes) do
        if s.group~=mid.group or s.stage~=1 or s.x~=mid.x or s.y~=mid.y
            or s.radius~=47 or math.abs(s.span-1830)>.001 then return false end
        if i~=2 then
            local dot=mid.dx*s.dx+mid.dy*s.dy
            local cross=mid.dx*s.dy-mid.dy*s.dx
            if math.abs(dot-expected_dot)>.00001 or (last_cross and last_cross*cross>=0) then return false end
            last_cross=cross
        end
    end
    return true
end
function Fan.new(world)
    local api={}
    local staged,active={},nil
    local function remove_active()
        if not active then return end
        local handle=active.handle
        active=nil
        GameAPI.delete_deco(handle)
    end
    function api.stage(s)
        if s.kind=='barrage' then staged[#staged+1]=s end
    end
    function api.present()
        local lanes=staged
        staged={}
        if not supported(lanes) then return end
        local mid=lanes[2]
        local yaw=math.deg(math.atan(mid.dy,mid.dx))-90
        -- HUD caps and model share four chords and the same world-space endpoints.
        local ok,handle=pcall(GameAPI.create_deco,world.point(mid.x,mid.y).handle,201398761,Fix32(yaw),Fix32(0))
        local good=ok and handle and handle~=0 and handle~=-1
        if world.record then
            world.record('BOSS_FAN_WORLD',('group=%d model=134298761 carrier=deco_hud yaw=%.6f native=%d')
                :format(mid.group,yaw,good and 1 or 0))
        end
        if good then
            remove_active()
            active={handle=handle,members={[lanes[1]]=true,[mid]=true,[lanes[3]]=true}}
        end
    end
    function api.release(s)
        for i=#staged,1,-1 do
            if staged[i]==s then table.remove(staged,i) end
        end
        -- Removing a single lane invalidates the all-in-one mesh. Surviving
        -- lanes keep their individual HUD projections through any camera move.
        if active and active.members[s] then remove_active() end
    end
    function api.clear()
        staged={}
        remove_active()
    end
    return api
end
return Fan
