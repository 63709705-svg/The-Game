-- Local projection keeps the light between the two candle wicks visible over units and health bars.
local View={}
local INK,TEAL,WAX,FLAME={33,45,58},{95,234,207},{246,183,101},{255,230,141}
local function widget(root,rgb)
    local p=root:create_child('TextLabel')
    p:set_anchor(.5,.5);p:set_ui_size(72,72);p:set_font_size(24);p:set_text_alignment('中','中')
    p:set_text('■');p:set_text_color(table.unpack(rgb));p:set_intercepts_operations(false)
    return p
end
local function segment(w,x,y,tx,ty,k,scale)
    local dx,dy=tx-x,ty-y
    local angle=math.atan(dy,dx)
    w:set_widget_relative_rotation(-math.deg(angle))
    w:set_widget_relative_scale(math.max(1,math.sqrt(dx*dx+dy*dy)/scale)/11.7,k/11.7)
    w:set_absolute_pos((x+tx)/2-math.sin(angle)*.30*k*scale,(y+ty)/2+math.cos(angle)*.30*k*scale)
end
local function project(p)
    local screen=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
    return screen:get_x(),screen:get_y()
end
local function raised(n,h)return y3.point.create(n.x,n.y,n.point:get_z()+h) end
local function draw(g)
    local w,h=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=h/GameAPI.get_ui_resolution_y()
    if w<=0 or h<=0 or scale<=0 then return end
    local x,y=project(g.a)
    local tx,ty=project(g.b)
    if x==g.x and y==g.y and tx==g.tx and ty==g.ty and w==g.w and h==g.h and scale==g.scale then return end
    if w~=g.w or h~=g.h or scale~=g.scale then
        g.root:set_ui_size(w/scale,h/scale);g.root:set_absolute_pos(w/2,h/2)
    end
    g.x,g.y,g.tx,g.ty,g.w,g.h,g.scale=x,y,tx,ty,w,h,scale
    g.visible=math.max(x,tx)>=-12 and math.min(x,tx)<=w+12 and math.max(y,ty)>=-12 and math.min(y,ty)<=h+12
    g.root:set_visible(g.visible)
    if not g.visible then return end
    if g.line then
        segment(g.parts[1],x,y,tx,ty,9,scale)
        segment(g.parts[2],x,y,tx,ty,4,scale)
    else
        segment(g.parts[1],x,y,tx,ty,12,scale)
        segment(g.parts[2],x,y,tx,ty,7,scale)
        segment(g.parts[3],tx-2*scale,ty+2*scale,tx+2*scale,ty+10*scale,6,scale)
    end
end
function View.new()
    local api,groups={},{}
    local function show(key,line)
        y3.player.with_local(function(viewer)
            local root=y3.ui.get_ui(viewer,'GameHUD'):create_child('Layout')
            root:set_anchor(.5,.5);root:set_intercepts_operations(false);root:set_z_order(line and 42 or 43)
            local g={root=root,line=line,parts={widget(root,INK),widget(root,line and TEAL or WAX)}}
            if line then g.a,g.b=raised(key.posts[1],35),raised(key.posts[2],35)
            else g.parts[3]=widget(root,FLAME);g.a,g.b=raised(key,0),raised(key,35) end
            groups[key]=g
            draw(g)
        end)
    end
    function api.post(n)show(n,false) end
    function api.line(g)show(g,true) end
    function api.remove(key)
        y3.player.with_local(function()
            local g=groups[key]
            if not g then return end
            g.root:set_visible(false)
            for _,p in ipairs(g.parts) do p:remove() end
            g.root:remove();groups[key]=nil
        end)
    end
    function api.refresh()
        if next(groups) then y3.player.with_local(function()for _,g in pairs(groups) do draw(g) end end) end
    end
    function api.inspect(key)return groups[key] end
    return api
end
return View
