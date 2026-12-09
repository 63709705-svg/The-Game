-- Draw a spinning two-edged blade at the flight's measured position in each viewport.
local View={}
local coral={255,143,164}
local edge={255,228,188}
local steel={101,61,83}

local function create(player,blade)
    local root=y3.ui.get_ui(player,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5)
    root:set_intercepts_operations(false)
    root:set_z_order(43)
    root:set_visible(false)
    local parts={}
    for i,color in ipairs({steel,steel,coral,coral,edge,edge}) do
        local p=root:create_child('TextLabel')
        p:set_anchor(.5,.5)
        p:set_ui_size(72,72)
        p:set_font_size(24)
        p:set_text_alignment('中','中')
        p:set_text_color(table.unpack(color))
        p:set_text('■')
        p:set_intercepts_operations(false)
        parts[i]=p
    end
    return {root=root,blade=blade,parts=parts,visible=false}
end
local function visible(g,value)
    if value~=g.visible then g.visible=value;g.root:set_visible(value) end
end
local function project(p)
    local v=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
    return v:get_x(),v:get_y()
end
local function bar(p,x,y,tx,ty,thickness,scale)
    local dx,dy=tx-x,ty-y
    local length=math.max(.01,math.sqrt(dx*dx+dy*dy))
    local offset=.30*thickness/length
    p:set_absolute_pos((x+tx)/2-dy*offset,(y+ty)/2+dx*offset)
    p:set_widget_relative_rotation(-math.deg(math.atan(dy,dx)))
    p:set_widget_relative_scale(length/(11.7*scale),thickness/(11.7*scale))
end
local function draw(g)
    local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=height/GameAPI.get_ui_resolution_y()
    if width<=0 or height<=0 or scale<=0 then visible(g,false);return end
    local cx,cy=project(g.center)
    local ax,ay=project(g.first)
    local bx,by=project(g.second)
    local kx,ky=project(g.elbow)
    if g.cx==cx and g.cy==cy and g.ax==ax and g.ay==ay and g.bx==bx and g.by==by and g.kx==kx
        and g.ky==ky and g.width==width and g.height==height and g.scale==scale then return end
    if g.width~=width or g.height~=height or g.scale~=scale then
        g.root:set_ui_size(width/scale,height/scale)
        g.root:set_absolute_pos(width/2,height/2)
    end
    g.width,g.height,g.scale=width,height,scale
    g.cx,g.cy,g.ax,g.ay,g.bx,g.by,g.kx,g.ky=cx,cy,ax,ay,bx,by,kx,ky
    if math.max(ax,bx,kx)<0 or math.min(ax,bx,kx)>width or math.max(ay,by,ky)<0 or math.min(ay,by,ky)>height then
        visible(g,false);return
    end
    local thick=math.max(4*scale,.14*math.sqrt((ax-bx)^2+(ay-by)^2))
    bar(g.parts[1],ax,ay,kx,ky,thick*1.3,scale)
    bar(g.parts[2],bx,by,kx,ky,thick*1.3,scale)
    bar(g.parts[3],ax,ay,kx,ky,thick*.85,scale)
    bar(g.parts[4],bx,by,kx,ky,thick*.85,scale)
    bar(g.parts[5],ax,ay,.70*ax+.30*kx,.70*ay+.30*ky,thick*.45,scale)
    bar(g.parts[6],bx,by,.70*bx+.30*kx,.70*by+.30*ky,thick*.45,scale)
    visible(g,true)
end

function View.new()
    local api,groups={},{}
    function api.show(b)
        y3.player.with_local(function(player)
            local g=groups[b.id]
            if not g then g=create(player,b);groups[b.id]=g end
            local angle=b.age*math.pi/7
            local dx,dy=math.cos(angle),math.sin(angle)
            local z=b.source.unit:get_point():get_z()+65
            local function p(a,c)
                return y3.point.create(b.x+b.radius*(a*dx-c*dy),b.y+b.radius*(a*dy+c*dx),z)
            end
            g.center,g.first,g.second,g.elbow=p(0,0),p(-.36,.76),p(-.36,-.76),p(.42,0)
            draw(g)
        end)
    end
    function api.refresh()
        if next(groups) then y3.player.with_local(function() for _,g in pairs(groups) do draw(g) end end) end
    end
    function api.pause() end -- The flight clock owns the spin; refresh only reprojects a fixed pose.
    function api.hide(b)
        y3.player.with_local(function()
            local g=groups[b.id]
            if g and g.blade==b then
                visible(g,false)
                for _,p in ipairs(g.parts) do p:remove() end
                g.root:remove()
                groups[b.id]=nil
            end
        end)
    end
    function api.inspect(id)
        local g=groups[id]
        if g then return {visible=g.visible and g.root:is_visible(),x=g.cx,y=g.cy,ax=g.ax,ay=g.ay,
            bx=g.bx,by=g.by,kx=g.kx,ky=g.ky} end
    end
    return api
end
return View
