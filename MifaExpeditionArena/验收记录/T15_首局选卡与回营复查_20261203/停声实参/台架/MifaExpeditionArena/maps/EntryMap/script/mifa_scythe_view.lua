-- A curved silver blade, purple spine and brass shaft rotate tangent to the orbit.
local View={}
local SPINE,LIGHT,SHAFT={189,139,248},{243,230,255},{246,185,99}
local shape={{-.62,-.71,.52,.05,7,SHAFT},{-.61,.53,-.14,.74,9,SPINE},
    {-.14,.74,.31,.51,9,SPINE},{.31,.51,.52,.05,8,SPINE},{.52,.05,.39,-.48,6,SPINE},
    {-.55,.62,-.12,.83,3,LIGHT},{-.12,.83,.38,.58,3,LIGHT},{.38,.58,.6,.03,3,LIGHT},{.6,.03,.39,-.53,2,LIGHT}}
local function make(viewer)
    local root=y3.ui.get_ui(viewer,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5);root:set_intercepts_operations(false);root:set_z_order(45)
    local parts={}
    for i,s in ipairs(shape) do
        local a=root:create_child('TextLabel')
        a:set_anchor(.5,.5);a:set_ui_size(72,72);a:set_font_size(24);a:set_text_alignment('中','中')
        a:set_text('■');a:set_text_color(table.unpack(s[6]));a:set_intercepts_operations(false);parts[i]=a
    end
    return {root=root,parts=parts}
end
local function project(p)
    local s=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
    return s:get_x(),s:get_y()
end
local function draw(g)
    local w,h=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=h/GameAPI.get_ui_resolution_y()
    if w<=0 or h<=0 or scale<=0 then return end
    local x,y=project(g.center)
    local rx,ry=project(g.radial)
    local tx,ty=project(g.tangent)
    if g.x==x and g.y==y and g.tx==tx and g.ty==ty and g.rx==rx and g.ry==ry and g.w==w and g.h==h and g.scale==scale then return end
    if g.w~=w or g.h~=h or g.scale~=scale then
        g.root:set_ui_size(w/scale,h/scale);g.root:set_absolute_pos(w/2,h/2)
    end
    g.x,g.y,g.tx,g.ty,g.rx,g.ry,g.w,g.h,g.scale=x,y,tx,ty,rx,ry,w,h,scale
    g.visible=x>=-50 and y>=-50 and x<=w+50 and y<=h+50
    g.root:set_visible(g.visible)
    if not g.visible then return end
    rx,ry,tx,ty=rx-x,ry-y,tx-x,ty-y
    for i,s in ipairs(shape) do
        local ax,ay=x+s[1]*rx+s[2]*tx,y+s[1]*ry+s[2]*ty
        local bx,by=x+s[3]*rx+s[4]*tx,y+s[3]*ry+s[4]*ty
        local dx,dy=bx-ax,by-ay
        local angle=math.atan(dy,dx)
        local thickness=s[5]
        local p=g.parts[i]
        p:set_widget_relative_rotation(-math.deg(angle))
        p:set_widget_relative_scale(math.max(1,math.sqrt(dx*dx+dy*dy)/scale)/11.7,thickness/11.7)
        p:set_absolute_pos((ax+bx)/2-math.sin(angle)*.30*thickness*scale,(ay+by)/2+math.cos(angle)*.30*thickness*scale)
    end
end
function View.new()
    local groups,api={},{}
    function api.track(c)
        y3.player.with_local(function(viewer)
            local g=groups[c]
            if not g then g=make(viewer);groups[c]=g end
            local z=c.source.unit:get_point():get_z()+36
            local rx,ry=math.cos(c.angle)*c.width,math.sin(c.angle)*c.width
            g.center=y3.point.create(c.x,c.y,z)
            g.radial=y3.point.create(c.x+rx,c.y+ry,z)
            g.tangent=y3.point.create(c.x-ry,c.y+rx,z)
            draw(g)
        end)
    end
    function api.remove(c)
        y3.player.with_local(function()
            local g=groups[c]
            if not g then return end
            g.root:set_visible(false)
            for _,p in ipairs(g.parts) do p:remove() end
            g.root:remove();groups[c]=nil
        end)
    end
    function api.refresh()
        if next(groups) then y3.player.with_local(function()for _,g in pairs(groups) do draw(g) end end) end
    end
    function api.inspect(c)return groups[c] end
    return api
end
return View
