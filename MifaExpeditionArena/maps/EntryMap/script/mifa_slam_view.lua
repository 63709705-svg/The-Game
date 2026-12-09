-- Project both stone slabs into the current player's camera without changing the combat state.
local View={}
local colors={{74,58,61},{166,119,94},{234,185,137},{101,74,75},{101,74,75}}
local function group(p,c)
    local root=y3.ui.get_ui(p,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5);root:set_intercepts_operations(false);root:set_z_order(41);root:set_visible(false)
    local g={root=root,cast=c,parts={},z=c.target.unit:get_point():get_z()+10}
    for i=1,2 do
        g.parts[i]={}
        for j,col in ipairs(colors) do
            local w=root:create_child('TextLabel')
            w:set_anchor(.5,.5);w:set_ui_size(72,72);w:set_font_size(24);w:set_text_alignment('中','中')
            w:set_text('■');w:set_text_color(table.unpack(col));w:set_intercepts_operations(false);g.parts[i][j]=w
        end
    end
    return g
end
local function project(x,y,z)
    local world=y3.point.create(x,y,z)
    local screen=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(world.handle))
    return screen:get_x(),screen:get_y()
end
local function line(w,x,y,tx,ty,thickness,scale)
    local dx,dy=tx-x,ty-y
    local len=math.max(.01,math.sqrt(dx*dx+dy*dy))
    local bias=.30*thickness/len
    -- The rendered square covers about 9 pixels at font size 24 and its ink center precedes the anchor.
    w:set_absolute_pos(x+.60*dx-dy*bias,y+.60*dy+dx*bias)
    w:set_widget_relative_rotation(-math.deg(math.atan(dy,dx)))
    w:set_widget_relative_scale(len/(9*scale),thickness/(11.7*scale))
end
local function draw(g)
    local w,h=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=h/GameAPI.get_ui_resolution_y()
    if w<=0 or scale<=0 then return end
    if w~=g.width or h~=g.height or scale~=g.scale then
        g.root:set_ui_size(w/scale,h/scale);g.root:set_absolute_pos(w*.5,h*.5)
    end
    g.width,g.height,g.scale=w,h,scale
    local c=g.cast
    local visible=false
    g.walls={}
    for i,side in ipairs({-1,1}) do
        local cx,cy=c.x-side*c.gap*c.dy,c.y+side*c.gap*c.dx
        local wx,wy=c.dx*c.half_length,c.dy*c.half_length
        local x,y=project(cx-wx,cy-wy,g.z)
        local tx,ty=project(cx+wx,cy+wy,g.z)
        local topx,topy=project(cx-wx,cy-wy,g.z+16)
        local top_tx,top_ty=project(cx+wx,cy+wy,g.z+16)
        local parts=g.parts[i]
        line(parts[1],x,y,tx,ty,13*scale,scale)
        line(parts[2],x,y,tx,ty,9*scale,scale)
        line(parts[3],topx,topy,top_tx,top_ty,4*scale,scale)
        for j=1,2 do
            local k=(j==1 and .31 or .70)
            line(parts[j+3],x+(tx-x)*k,y+(ty-y)*k,topx+(top_tx-topx)*(k+.015),topy+(top_ty-topy)*(k+.015),2.4*scale,scale)
        end
        g.walls[i]={x=topx,y=topy,tx=top_tx,ty=top_ty}
        visible=visible or math.max(x,tx)>=0 and math.min(x,tx)<=w and math.max(y,ty)>=0 and math.min(y,ty)<=h
    end
    if visible~=g.visible then g.root:set_visible(visible);g.visible=visible end
end
function View.new()
    local api,active={},{}
    function api.show(c)
        y3.player.with_local(function(player)
            if not active[c] then active[c]=group(player,c) end
            draw(active[c])
        end)
    end
    function api.refresh()
        if next(active) then y3.player.with_local(function()for _,g in pairs(active) do draw(g) end end) end
    end
    function api.inspect(c)
        local g=active[c]
        if g then return {walls=g.walls,width=g.width,height=g.height,visible=g.visible} end
    end
    function api.hide(c)
        local g=active[c]
        if g then
            y3.player.with_local(function()
                for _,parts in ipairs(g.parts) do for _,w in ipairs(parts) do w:remove() end end
                g.root:remove()
            end)
            active[c]=nil
        end
    end
    return api
end
return View
