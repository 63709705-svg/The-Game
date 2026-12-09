-- Render the combat orbit's blade in each viewer's own camera projection.
local View={}
local colors={{48,51,60},{165,245,215},{231,255,243},{165,245,215},{96,64,43},{246,184,91}}
local glyph_span=11.7 -- Pixel width of the square at size 24 in the HUD font.

local function make_group(player)
    local root=y3.ui.get_ui(player,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5)
    root:set_intercepts_operations(false)
    root:set_z_order(40)
    root:set_visible(false)
    local parts={}
    for i,color in ipairs(colors) do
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
    return {root=root,parts=parts,viewer=player:get_id(),visible=false}
end

local function line(control,x,y,tx,ty,thickness,scale)
    local dx,dy=tx-x,ty-y
    local length=math.sqrt(dx*dx+dy*dy)
    local factor=.30*thickness/math.max(length,.01)
    -- Correct the square glyph's baseline after rotation.
    control:set_absolute_pos((x+tx)/2-dy*factor,(y+ty)/2+dx*factor)
    control:set_widget_relative_rotation(-math.deg(math.atan(dy,dx)))
    control:set_widget_relative_scale(math.max(1,length)/(scale*glyph_span),thickness/(scale*glyph_span))
end

local function project(point)
    local p=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(point.handle))
    return p:get_x(),p:get_y()
end

local function visible(g,value)
    if g.visible~=value then
        g.visible=value
        g.root:set_visible(value)
    end
end

local function draw(g)
    local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=height/GameAPI.get_ui_resolution_y()
    if width<=0 or height<=0 or scale<=0 then visible(g,false);return end
    local x,y=project(g.start)
    local tx,ty=project(g.tip)
    local wx,wy=project(g.side)
    if g.x==x and g.y==y and g.tx==tx and g.ty==ty and g.wx==wx and g.wy==wy
        and g.width==width and g.height==height and g.scale==scale and g.visible then return end
    if g.width~=width or g.height~=height or g.scale~=scale then
        g.root:set_ui_size(width/scale,height/scale)
        g.root:set_absolute_pos(width/2,height/2)
    end
    g.width,g.height,g.scale=width,height,scale
    g.x,g.y,g.tx,g.ty,g.wx,g.wy=x,y,tx,ty,wx,wy
    local dx,dy=tx-x,ty-y
    local nx,ny=wx-x,wy-y
    local half=math.max(2.8*scale,math.sqrt(nx*nx+ny*ny))
    if math.max(x,tx)+half<0 or math.min(x,tx)-half>width
        or math.max(y,ty)+half<0 or math.min(y,ty)-half>height then visible(g,false);return end
    local gx,gy=x+.18*dx,y+.18*dy
    local ex,ey=x+.80*dx,y+.80*dy
    -- The blade has a mint spine, a bright bevel, a tapered point and a brass crossguard.
    line(g.parts[1],gx,gy,ex,ey,1.65*half,scale)
    line(g.parts[2],gx,gy,ex,ey,1.12*half,scale)
    line(g.parts[3],gx+.32*nx,gy+.32*ny,tx,ty,.42*half,scale)
    line(g.parts[4],ex,ey,tx,ty,.55*half,scale)
    line(g.parts[5],x,y,gx,gy,.85*half,scale)
    line(g.parts[6],gx-.9*nx,gy-.9*ny,gx+.9*nx,gy+.9*ny,.65*half,scale)
    visible(g,true)
end

function View.new()
    local api,groups={},{}
    local paused=false
    function api.show(orbit)
        if paused then return end
        y3.player.with_local(function(player)
            local seat=orbit.source.id
            local g=groups[seat]
            if not g then g=make_group(player);groups[seat]=g end
            g.orbit,g.age,g.angle=orbit,orbit.age,orbit.angle
            local a=math.rad(orbit.angle)
            local dx,dy=math.cos(a),math.sin(a)
            local x,y=orbit.cx+dx*orbit.inner_radius,orbit.cy+dy*orbit.inner_radius
            local z=orbit.source.unit:get_point():get_z()+8
            g.start=y3.point.create(x,y,z)
            g.tip=y3.point.create(orbit.cx+dx*orbit.radius,orbit.cy+dy*orbit.radius,z)
            g.side=y3.point.create(x-dy*orbit.half_width,y+dx*orbit.half_width,z)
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
    function api.hide(orbit)
        y3.player.with_local(function()
            local seat=orbit.source.id
            local g=groups[seat]
            if not g or g.orbit~=orbit then return end
            visible(g,false)
            for _,part in ipairs(g.parts) do part:remove() end
            g.root:remove()
            groups[seat]=nil
        end)
    end
    function api.inspect(seat)
        local g=groups[seat]
        if not g then return nil end
        return {viewer=g.viewer,source=seat,id=g.orbit.id,age=g.age,angle=g.angle,
            visible=g.visible and g.root:is_visible(),x=g.x,y=g.y,tx=g.tx,ty=g.ty,
            width=g.width,height=g.height,scale=g.scale}
    end
    return api
end

return View
