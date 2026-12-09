-- A banking, two-wing silhouette projected at the flight's actual world position.
local View={}
local plum={83,53,112}
local lavender={199,163,255}
local light={246,234,255}
local beak={255,207,114}
local palette={plum,plum,plum,lavender,lavender,lavender,lavender,light,beak}

local function create(player,wing)
    local root=y3.ui.get_ui(player,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5)
    root:set_intercepts_operations(false)
    root:set_z_order(44)
    root:set_visible(false)
    local parts={}
    for i,color in ipairs(palette) do
        local w=root:create_child('TextLabel')
        w:set_anchor(.5,.5)
        w:set_ui_size(72,72)
        w:set_font_size(24)
        w:set_text_alignment('中','中')
        w:set_text_color(table.unpack(color))
        w:set_text('■')
        w:set_intercepts_operations(false)
        parts[i]=w
    end
    return {root=root,parts=parts,wing=wing,viewer=player:get_id(),visible=false}
end

local function project(point)
    local p=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(point.handle))
    return p:get_x(),p:get_y()
end

local function visible(g,value)
    if value~=g.visible then g.visible=value;g.root:set_visible(value) end
end

local function feather(g,i,a,b,c,d,thickness)
    local ax,ay=g.mx+a*g.fx+b*g.lx,g.my+a*g.fy+b*g.ly
    local bx,by=g.mx+c*g.fx+d*g.lx,g.my+c*g.fy+d*g.ly
    local dx,dy=bx-ax,by-ay
    local length=math.sqrt(dx*dx+dy*dy)
    local px=math.max(2.5*g.scale,g.size*thickness)
    local baseline=.30*px/math.max(.01,length)
    local w=g.parts[i]
    w:set_absolute_pos((ax+bx)/2-dy*baseline,(ay+by)/2+dx*baseline)
    w:set_widget_relative_rotation(-math.deg(math.atan(dy,dx)))
    local span=11.7*g.scale -- rendered square glyph at size 24
    w:set_widget_relative_scale(math.max(1,length)/span,px/span)
end

local function draw(g)
    local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=height/GameAPI.get_ui_resolution_y()
    if width<=0 or height<=0 or scale<=0 then visible(g,false);return end
    local mx,my=project(g.center)
    local tx,ty=project(g.forward)
    local sx,sy=project(g.left)
    if g.visible and mx==g.mx and my==g.my and tx==g.tx and ty==g.ty and sx==g.sx and sy==g.sy
        and g.drawn_age==g.age and g.width==width and g.height==height and g.scale==scale then return end
    if g.width~=width or g.height~=height or g.scale~=scale then
        g.root:set_ui_size(width/scale,height/scale)
        g.root:set_absolute_pos(width/2,height/2)
    end
    g.mx,g.my,g.tx,g.ty,g.sx,g.sy=mx,my,tx,ty,sx,sy
    g.fx,g.fy,g.lx,g.ly=tx-mx,ty-my,sx-mx,sy-my
    g.x,g.y=mx-.85*g.fx,my-.85*g.fy
    g.width,g.height,g.scale,g.drawn_age=width,height,scale,g.age
    g.size=math.max(math.sqrt(g.fx*g.fx+g.fy*g.fy),math.sqrt(g.lx*g.lx+g.ly*g.ly))
    local pad=2*g.size
    if mx+pad<0 or mx-pad>width or my+pad<0 or my-pad>height then visible(g,false);return end
    local spread=.91+.19*math.sin(g.age*math.pi/4)
    feather(g,1,-.85,-.27,-.18,0,.18)
    feather(g,2,-.85,.27,-.18,0,.18)
    feather(g,3,-.59,0,.71,0,.39)
    for i,sign in ipairs({-1,1}) do
        local elbow=.61*sign*spread
        feather(g,2*i+2,.17,0,-.03,elbow,.31)
        feather(g,2*i+3,-.03,elbow,-.60,1.19*sign*spread,.22)
    end
    feather(g,8,-.42,0,.68,0,.20)
    feather(g,9,.62,0,1,0,.17)
    visible(g,true)
end

function View.new()
    local api,groups={},{}
    local paused=false
    function api.show(w)
        if paused then return end
        y3.player.with_local(function(player)
            local g=groups[w.id]
            if not g then g=create(player,w);groups[w.id]=g end
            g.age,g.angle,g.target=w.age,w.angle,w.target and w.target.id
            local z=w.source.unit:get_point():get_z()+66
            g.center=y3.point.create(w.x,w.y,z)
            g.forward=y3.point.create(w.x+42*w.dx,w.y+42*w.dy,z)
            g.left=y3.point.create(w.x-42*w.dy,w.y+42*w.dx,z)
            draw(g)
        end)
    end
    function api.refresh()
        if not next(groups) then return end
        y3.player.with_local(function()
            for _,g in pairs(groups) do draw(g) end
        end)
    end
    function api.pause(value) paused=value end
    function api.hide(w)
        y3.player.with_local(function()
            local g=groups[w.id]
            if not g or g.wing~=w then return end
            visible(g,false)
            for _,part in ipairs(g.parts) do part:remove() end
            g.root:remove()
            groups[w.id]=nil
        end)
    end
    function api.inspect(seat,id)
        local g=id and groups[id]
        if not id then
            for _,item in pairs(groups) do
                if item.wing.source.id==seat and (not g or g.wing.id<item.wing.id) then g=item end
            end
        end
        if not g or g.wing.source.id~=seat then return nil end
        return {viewer=g.viewer,source=seat,id=g.wing.id,age=g.age,angle=g.angle,target=g.target,
            visible=g.visible and g.root:is_visible(),x=g.x,y=g.y,tx=g.tx,ty=g.ty,mx=g.mx,my=g.my,
            width=g.width,height=g.height,scale=g.scale}
    end
    return api
end
return View
