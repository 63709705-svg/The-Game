local View={}
local layouts={
    {{0,0}},{{-1,1},{1,-1}},{{-1,1},{0,0},{1,-1}},
    {{-1,1},{1,1},{-1,-1},{1,-1}},{{-1,1},{1,1},{0,0},{-1,-1},{1,-1}},
    {{-1,1},{1,1},{-1,0},{1,0},{-1,-1},{1,-1}}
}
local cycle={1,4,2,5,3,6}
local function widget(root,rgb)
    local w=root:create_child('TextLabel')
    w:set_anchor(.5,.5);w:set_ui_size(72,72);w:set_font_size(24);w:set_text_alignment('中','中')
    w:set_text('■');w:set_text_color(table.unpack(rgb));w:set_intercepts_operations(false)
    return w
end
local function create(viewer)
    local root=y3.ui.get_ui(viewer,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5);root:set_intercepts_operations(false);root:set_z_order(45)
    local g={root=root,shadow=widget(root,{40,30,70}),rim=widget(root,{67,45,98}),face=widget(root,{112,90,206}),pips={}}
    for i=1,6 do g.pips[i]=widget(root,{255,238,181}) end
    return g
end
local function square(w,x,y,size,angle,scale)
    w:set_widget_relative_rotation(-math.deg(angle))
    w:set_widget_relative_scale(size/11.7,size/11.7)
    w:set_absolute_pos(x-math.sin(angle)*size*.30*scale,y+math.cos(angle)*size*.30*scale)
end
local function draw(g)
    local w,h=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=h/GameAPI.get_ui_resolution_y()
    if w<=0 or h<=0 or scale<=0 then return end
    local q=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(g.point.handle))
    local x,y=q:get_x(),q:get_y()
    local c=g.cast
    local shown=c.face or cycle[1+math.floor(c.spin/90)%6]
    local a=c.face and 0 or math.rad(c.spin)
    if g.x==x and g.y==y and g.w==w and g.h==h and g.scale==scale and g.value==shown and g.angle==a then return end
    if g.w~=w or g.h~=h or g.scale~=scale then g.root:set_ui_size(w/scale,h/scale);g.root:set_absolute_pos(w/2,h/2) end
    g.x,g.y,g.w,g.h,g.scale,g.value,g.angle=x,y,w,h,scale,shown,a
    g.visible=x>=-40 and y>=-40 and x<=w+40 and y<=h+40
    g.root:set_visible(g.visible)
    if not g.visible then return end
    square(g.shadow,x+3.5*scale,y-5*scale,45,a,scale)
    square(g.rim,x,y,45,a,scale)
    square(g.face,x,y,39,a,scale)
    for i,p in ipairs(g.pips) do
        local offset=layouts[shown][i]
        p:set_visible(offset~=nil)
        if offset then
            local u,v=offset[1]*11*scale,offset[2]*11*scale
            square(p,x+u*math.cos(a)-v*math.sin(a),y+u*math.sin(a)+v*math.cos(a),6,a,scale)
        end
    end
end
function View.new()
    local api,groups={},{}
    local ground=require('mifa_falling_view').new()
    function api.track(c)
        y3.player.with_local(function(viewer)
            local g=groups[c]
            if not g then g=create(viewer);groups[c]=g end
            g.cast=c;g.point=y3.point.create(c.x,c.y,c.point:get_z()+c.height)
            draw(g)
        end)
    end
    function api.blast(c)ground.track(c,'impact',8) end
    function api.remove(c)
        ground.remove(c)
        y3.player.with_local(function()
            local g=groups[c]
            if g then
                g.root:set_visible(false);g.shadow:remove();g.rim:remove();g.face:remove()
                for _,p in ipairs(g.pips) do p:remove() end
                g.root:remove();groups[c]=nil
            end
        end)
    end
    function api.refresh()
        ground.refresh()
        if next(groups) then y3.player.with_local(function()for _,g in pairs(groups) do draw(g) end end) end
    end
    function api.inspect(c)return groups[c],ground.inspect(c) end
    return api
end
return View
