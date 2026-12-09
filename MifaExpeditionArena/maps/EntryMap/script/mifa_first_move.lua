-- A real key press or ground click must result in locomotion by the same hero.
local Guide={}

function Guide.new(ctx)
    local api={}
    local watches={}
    local function position(unit)
        local p=unit:get_point()
        return p:get_x(),p:get_y()
    end
    local function waiting(id)
        return watches[id] and ctx.active(id)
    end
    local function pair_mouse(w)
        local click,order=w.click,w.order
        if not click or not order or math.abs(click.tick-order.tick)>8 then return end
        -- The click and the engine order can arrive in either order. Match their
        -- actual ground coordinates; a right click over UI or an unrelated Lua
        -- move_to_pos by itself is not an instruction from this player.
        if math.abs(click.x-order.target_x)>1 or math.abs(click.y-order.target_y)>1 then return end
        order.input='mouse'
        w.intent,w.click,w.order=order,nil,nil
    end
    function api.clear(id)
        local w=watches[id]
        if w then w.intent,w.click,w.order=nil,nil,nil end
    end
    function api.keyboard(id,unit)
        local w=watches[id]
        if not waiting(id) or w.unit~=unit then return end
        local x,y=position(unit)
        w.intent={input='keyboard',x=x,y=y,tick=ctx.tick()}
        w.click,w.order=nil,nil
    end
    local channel='mifa_first_move_click'
    y3.game:event('本地-鼠标-按下','RIGHT',function(_,data)
        if data.is_click_swallowed_by_ui or not data.pointing_world_pos or not waiting(data.player:get_id()) then return end
        local p=data.pointing_world_pos
        y3.sync.send(channel,{round=ctx.round(),x=p:get_x(),y=p:get_y()})
    end)
    y3.sync.onSync(channel,function(data,player)
        if type(data)~='table' or data.round~=ctx.round() or not player then return end
        local id=player:get_id()
        if not waiting(id) or type(data.x)~='number' or type(data.y)~='number'
            or math.abs(data.x)>=math.huge or math.abs(data.y)>=math.huge or data.x~=data.x or data.y~=data.y then return end
        local w=watches[id]
        w.click={x=data.x,y=data.y,tick=ctx.tick()}
        pair_mouse(w)
    end)
    function api.watch(id,unit)
        local w={unit=unit}
        watches[id]=w
        w.listener=unit:event('单位-接收命令',function(_,data)
            if not waiting(id) then return end
            if tonumber(data.cmd_type)~=1 or not data.point then
                api.clear(id)
                return
            end
            local x,y=position(unit)
            local target_x,target_y=data.point:get_x(),data.point:get_y()
            if w.intent and w.intent.input=='keyboard' and not w.intent.target_x then
                w.intent.target_x,w.intent.target_y=target_x,target_y
            elseif w.intent then
                w.intent=nil
            end
            w.order={x=x,y=y,target_x=target_x,target_y=target_y,tick=ctx.tick()}
            pair_mouse(w)
        end)
    end
    local function unwatch(id)
        watches[id].listener:remove()
        watches[id]=nil
    end
    function api.step()
        for id=1,4 do
            local w=watches[id]
            if w then
                if ctx.done(id) then unwatch(id)
                elseif not ctx.active(id) then api.clear(id)
                elseif w.intent then
                    local intent=w.intent
                    local x,y=position(w.unit)
                    local dx,dy=x-intent.x,y-intent.y
                    local distance2=dx*dx+dy*dy
                    local ticks=math.max(1,ctx.tick()-intent.tick)
                    -- Ignore navigation jitter and relocation (spawn, teleport or
                    -- revive). A nearby destination can be reached between samples.
                    local reachable=w.unit:get_attr('移动速度')*(ticks+1)/20+1
                    local arrived=intent.target_x and (x-intent.target_x)^2+(y-intent.target_y)^2<=1
                    if distance2>.01 and distance2<=reachable^2 and (w.unit:is_moving() or arrived) then
                        if ctx.complete(id,intent.input) then unwatch(id) end
                    elseif distance2>reachable^2 or ticks>60 then api.clear(id) end
                end
            end
        end
    end
    function api.reset()
        for id=1,4 do if watches[id] then unwatch(id) end end
    end
    return api
end
return Guide
