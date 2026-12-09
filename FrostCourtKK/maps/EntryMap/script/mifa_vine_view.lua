-- Root and flower occupy fixed world coordinates. A short vine marks the enemy actually struck.
local View={}
local LEAF,STEM,LASH={106,219,127},{68,147,103},{212,233,141}
local FLOWERS={{255,166,108},{151,195,255},{229,173,250},{255,219,119}}
local function project(p)
    local q=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
    return q:get_x(),q:get_y()
end
local function line(w,x,y,tx,ty,thick,scale)
    local dx,dy=tx-x,ty-y
    local angle=math.atan(dy,dx)
    local bias=.30*thick*scale
    w:set_widget_relative_rotation(-math.deg(angle))
    w:set_widget_relative_scale(math.max(1,math.sqrt(dx*dx+dy*dy)/scale)/11.7,thick/11.7)
    w:set_absolute_pos((x+tx)/2-math.sin(angle)*bias,(y+ty)/2+math.cos(angle)*bias)
end
local function create(pl,v)
    local root=y3.ui.get_ui(pl,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5);root:set_visible(false);root:set_z_order(42);root:set_intercepts_operations(false)
    local g={root=root,v=v,parts={},base=y3.point.create(v.x,v.y,v.z+8),head=y3.point.create(v.x,v.y,v.z+93)}
    for i,ink in ipairs({LASH,LASH,STEM,LEAF,LEAF,FLOWERS[v.source.id]}) do
        local w=root:create_child('TextLabel')
        w:set_anchor(.5,.5);w:set_ui_size(72,72);w:set_font_size(24);w:set_text_alignment('中','中')
        w:set_text('■');w:set_text_color(table.unpack(ink));w:set_intercepts_operations(false)
        if i<3 then w:set_visible(false) end
        g.parts[i]=w
    end
    return g
end
local function draw(g)
    local v=g.v
    local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=height/GameAPI.get_ui_resolution_y()
    if width<=0 or scale<=0 then return end
    local bx,by=project(g.base)
    local cx,cy=project(g.head)
    if g.bx==bx and g.by==by and g.cx==cx and g.cy==cy and g.last_flash==v.flash
        and g.width==width and g.height==height and g.scale==scale then return end
    if g.width~=width or g.height~=height or g.scale~=scale then
        g.root:set_ui_size(width/scale,height/scale);g.root:set_absolute_pos(width/2,height/2)
    end
    g.width,g.height,g.scale,g.bx,g.by,g.cx,g.cy=width,height,scale,bx,by,cx,cy
    local dx,dy=cx-bx,cy-by
    local length=math.max(1,math.sqrt(dx*dx+dy*dy))
    local nx,ny=-dy/length,dx/length
    local arm=math.max(11*scale,math.min(length*.48,22*scale))
    line(g.parts[3],bx,by,cx,cy,5.5,scale)
    for i,side in ipairs({-1,1}) do
        local k=side<0 and .33 or .51
        local x,y=bx+k*dx,by+k*dy
        line(g.parts[i+3],x,y,x+side*nx*arm+.22*dx,y+side*ny*arm+.22*dy,8.5,scale)
    end
    line(g.parts[6],cx-4*scale,cy-3*scale,cx+4*scale,cy+3*scale,9,scale)
    local visible=math.max(bx,cx)+arm>=0 and math.min(bx,cx)-arm<=width and
        math.max(by,cy)+arm>=0 and math.min(by,cy)-arm<=height
    if g.last_flash~=v.flash then
        g.parts[1]:set_visible(v.flash~=nil);g.parts[2]:set_visible(v.flash~=nil)
        g.last_flash=v.flash
    end
    if v.flash then
        local f=v.flash
        local tx,ty=project(y3.point.create(f.x,f.y,f.z+42))
        local mx,my=(cx+tx)/2,(cy+ty)/2+9*scale
        line(g.parts[1],cx,cy,mx,my,4,scale)
        line(g.parts[2],mx,my,tx,ty,4,scale)
        g.mx,g.my,g.tx,g.ty=mx,my,tx,ty
        visible=visible or (tx>=0 and tx<=width and ty>=0 and ty<=height)
    end
    if g.visible~=visible then g.root:set_visible(visible);g.visible=visible end
end
function View.new()
    local api,groups={},{}
    function api.track(v)
        y3.player.with_local(function(pl)
            local g=groups[v]
            if not g then g=create(pl,v);groups[v]=g end
            draw(g)
        end)
    end
    function api.refresh()
        if next(groups) then y3.player.with_local(function()for _,g in pairs(groups) do draw(g) end end) end
    end
    function api.remove(v)
        y3.player.with_local(function()
            local g=groups[v]
            if g then
                g.root:set_visible(false);for _,part in ipairs(g.parts) do part:remove() end
                g.root:remove();groups[v]=nil
            end
        end)
    end
    function api.inspect(v)
        local g=groups[v]
        if g then return {visible=g.visible,bx=g.bx,by=g.by,cx=g.cx,cy=g.cy,mx=g.mx,my=g.my,tx=g.tx,ty=g.ty,
            target=g.last_flash and g.last_flash.target or 0} end
    end
    return api
end
return View
