-- A projected rose wing with a straight leading edge and three scalloped trailing ribs.
local View={}
local colors={{85,38,71},{239,124,184},{169,75,140},{169,75,140},{169,75,140},{120,57,112},{120,57,112}}
local segments={{1,2,7},{1,2,3.8},{2,3,4},{4,5,4},{6,7,4},{3,4,3},{5,6,3}}
local nodes={{.08,0},{1,0},{.75,-12},{.64,-2},{.49,-16},{.39,-2},{.22,-13}}
local function new_group(player)
    local root=y3.ui.get_ui(player,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5);root:set_intercepts_operations(false);root:set_z_order(41);root:set_visible(false)
    local g={root=root,parts={}}
    for i,color in ipairs(colors) do
        local w=root:create_child('TextLabel')
        w:set_anchor(.5,.5);w:set_ui_size(72,72);w:set_font_size(24);w:set_text_alignment('中','中')
        w:set_text('■');w:set_text_color(table.unpack(color));w:set_intercepts_operations(false);g.parts[i]=w
    end
    return g
end
local function update_points(g,s)
    local z=s.source.unit:get_point():get_z()+32
    if g.age==s.age and g.cx==s.cx and g.cy==s.cy and z==g.z then return end
    g.age,g.cx,g.cy,g.z=s.age,s.cx,s.cy,z
    g.points={}
    for i,node in ipairs(nodes) do
        local a=math.max(s.heading-s.half_angle,s.angle+math.rad(node[2]))
        local r=s.radius*node[1]
        g.points[i]=y3.point.create(s.cx+math.cos(a)*r,s.cy+math.sin(a)*r,z)
    end
end
local function draw(g)
    local w,h=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=h/GameAPI.get_ui_resolution_y()
    if w<=0 or scale<=0 then return end
    if w~=g.width or h~=g.height or g.scale~=scale then
        g.width,g.height,g.scale=w,h,scale
        g.root:set_ui_size(w/scale,h/scale);g.root:set_absolute_pos(w*.5,h*.5)
    end
    local xy={}
    for i,p in ipairs(g.points) do
        local v=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
        xy[i]={v:get_x(),v:get_y()}
    end
    local first,tip=xy[1],xy[2]
    if g.draw_age==g.age and g.x==first[1] and g.y==first[2] and g.tx==tip[1] and g.ty==tip[2] and g.draw_scale==scale then return end
    g.draw_age,g.draw_scale,g.x,g.y,g.tx,g.ty=g.age,scale,first[1],first[2],tip[1],tip[2]
    for i,seg in ipairs(segments) do
        local p,q=xy[seg[1]],xy[seg[2]]
        local dx,dy=q[1]-p[1],q[2]-p[2]
        local length=math.max(.01,math.sqrt(dx*dx+dy*dy))
        local thickness=seg[3]*scale
        local control=g.parts[i]
        local bias=.30*thickness/length
        control:set_absolute_pos(p[1]+.60*dx-dy*bias,p[2]+.60*dy+dx*bias)
        control:set_widget_relative_rotation(-math.deg(math.atan(dy,dx)))
        control:set_widget_relative_scale(length/(9*scale),thickness/(11.7*scale))
    end
    local visible=math.max(first[1],tip[1])>=0 and math.min(first[1],tip[1])<=w
        and math.max(first[2],tip[2])>=0 and math.min(first[2],tip[2])<=h
    if visible~=g.visible then g.root:set_visible(visible);g.visible=visible end
end
function View.new()
    local api,active={},{}
    function api.show(s)
        y3.player.with_local(function(player)
            local g=active[s]
            if not g then g=new_group(player);active[s]=g end
            update_points(g,s);draw(g)
        end)
    end
    function api.refresh()
        if next(active) then y3.player.with_local(function()for _,g in pairs(active) do draw(g) end end) end
    end
    function api.inspect(s)
        local g=active[s]
        if g then return {visible=g.visible,x=g.x,y=g.y,tx=g.tx,ty=g.ty,width=g.width,height=g.height} end
    end
    function api.hide(s)
        local g=active[s]
        if not g then return end
        y3.player.with_local(function()for _,w in ipairs(g.parts) do w:remove() end;g.root:remove() end)
        active[s]=nil
    end
    return api
end
return View
