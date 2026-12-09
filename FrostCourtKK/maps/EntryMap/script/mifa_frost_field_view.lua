-- The baked court supplies the material masks, stone rims and low standing stones.
-- These ranged effects communicate the changing strength of a bush and the spring's warning.
local View={}
function View.new(world)
    local api={}
    local bushes,warnings,jets={},{},{}
    local weather=false
    local function spawn(z,type_id,scale,height)
        return y3.particle.create{type=type_id,target=world.point(z.x,z.y),height=height,scale=scale,time=-1,immediate=true}
    end
    local function clear(bucket,key)
        local obj=bucket[key]
        if obj then obj.fx:remove();bucket[key]=nil end
    end
    function api.trample(z,percent)
        clear(bushes,z.id)
        if percent>0 then bushes[z.id]={fx=spawn(z,100511,.25+.65*percent/35,0)} end
    end
    function api.start(layout)
        if y3.game and y3.game.set_global_weather then weather=pcall(y3.game.set_global_weather,'小雪') end
        for _,z in ipairs(layout.thorns) do api.trample(z,35) end
    end
    function api.clear_warning(id) clear(warnings,id);clear(jets,id) end
    function api.warn(z)
        api.clear_warning(z.id)
        warnings[z.id]={fx=spawn(z,101492,z.radius/101,1)}
    end
    function api.fire(z,tick)
        api.clear_warning(z.id)
        jets[z.id]={fx=spawn(z,100855,1.45,22),expires=tick+7}
    end
    function api.step(tick)
        for id,item in pairs(jets) do if tick>=item.expires then clear(jets,id) end end
    end
    function api.reset()
        for _,bucket in ipairs({bushes,warnings,jets}) do for key in pairs(bucket) do clear(bucket,key) end end
        if weather then pcall(y3.game.set_global_weather,'无');weather=false end
    end
    function api.state()
        local function count(t)local n=0;for _ in pairs(t) do n=n+1 end;return n end
        return {bushes=count(bushes),warnings=count(warnings),jets=count(jets)}
    end
    return api
end
return View
