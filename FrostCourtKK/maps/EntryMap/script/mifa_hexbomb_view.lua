-- Draw the bomb over units at its actual air position. The impact ring uses the same world projection as Falling Stars.
local View={}
local colors={{68,34,48},{255,103,87},{255,220,129}}
local function new_body(player,n)
    local root=y3.ui.get_ui(player,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5);root:set_intercepts_operations(false);root:set_z_order(45);root:set_visible(false)
    local parts={}
    for i,rgb in ipairs(colors) do
        local a=root:create_child('TextLabel')
        a:set_anchor(.5,.5);a:set_ui_size(72,72);a:set_font_size(24);a:set_text_alignment('中','中')
        a:set_text('■');a:set_text_color(table.unpack(rgb));a:set_intercepts_operations(false)
        a:set_widget_relative_rotation(i==3 and -23 or -45)
        local size=(i==1 and 24 or i==2 and 17 or 9)*(n.ordinal==1 and 1 or .82)
        a:set_widget_relative_scale((i==3 and size*.45 or size)/11.7,size/11.7)
        parts[i]=a
    end
    return {root=root,parts=parts,node=n}
end
local function draw(g)
    local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=height/GameAPI.get_ui_resolution_y()
    if width<=0 or height<=0 or scale<=0 then return end
    local projected=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(g.p.handle))
    local x,y=projected:get_x(),projected:get_y()
    if g.x==x and g.y==y and g.width==width and g.height==height then return end
    if g.width~=width or g.height~=height then
        g.root:set_ui_size(width/scale,height/scale);g.root:set_absolute_pos(width/2,height/2)
    end
    g.x,g.y,g.width,g.height=x,y,width,height
    local visible=x>=-20 and y>=-20 and x<=width+20 and y<=height+20
    if g.visible~=visible then g.root:set_visible(visible);g.visible=visible end
    if visible then
        for i,p in ipairs(g.parts) do
            local dx=i==3 and 4 or 0
            local dy=i==3 and 15 or i==2 and 4 or 6
            p:set_absolute_pos(x+scale*dx,y+scale*dy)
        end
    end
end
function View.new()
    local api,groups={},{}
    local ground=require('mifa_falling_view').new()
    function api.show(n)
        y3.player.with_local(function(player)
            local g=groups[n]
            if not g then g=new_body(player,n);groups[n]=g end
            g.p=y3.point.create(n.x,n.y,n.point:get_z()+n.height)
            draw(g)
        end)
    end
    function api.impact(n)ground.track(n,'impact',8) end
    api.remove_impact=ground.remove
    function api.remove(n)
        y3.player.with_local(function()
            local g=groups[n]
            if g then
                g.root:set_visible(false)
                for _,p in ipairs(g.parts) do p:remove() end
                g.root:remove();groups[n]=nil
            end
        end)
    end
    function api.refresh()
        ground.refresh()
        if next(groups) then y3.player.with_local(function()for _,g in pairs(groups) do draw(g) end end) end
    end
    function api.inspect(n)
        local g=groups[n]
        if g then return {x=g.x,y=g.y,visible=g.visible,width=g.width,height=g.height} end
    end
    return api
end
return View
