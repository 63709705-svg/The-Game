local View={}
local BLADE,TOOTH,HOT,HUB,LOCK={166,211,232},{250,183,97},{251,113,92},{91,109,147},{223,133,212}
local N=7
local function glyph(g,ink)
    local w=g.root:create_child('TextLabel')
    w:set_anchor(.5,.5);w:set_ui_size(72,72);w:set_font_size(24);w:set_text_alignment('中','中')
    w:set_text('■');w:set_text_color(table.unpack(ink));w:set_intercepts_operations(false)
    g.items[#g.items+1]=w;return w
end
local function line(w,x,y,tx,ty,thick,scale)
    local dx,dy=tx-x,ty-y;local a=math.atan(dy,dx)
    local bias=.30*thick*scale
    w:set_widget_relative_rotation(-math.deg(a))
    w:set_widget_relative_scale(math.max(1,math.sqrt(dx*dx+dy*dy)/scale)/11.7,thick/11.7)
    w:set_absolute_pos((x+tx)/2-math.sin(a)*bias,(y+ty)/2+math.cos(a)*bias)
end
local function project(x,y,z)
    local p=y3.point.create(x,y,z)
    local q=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
    return q:get_x(),q:get_y()
end
local function create(pl,c)
    local root=y3.ui.get_ui(pl,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5);root:set_intercepts_operations(false);root:set_z_order(43);root:set_visible(false)
    local g={root=root,cast=c,items={},rim={},teeth={},reticle={}}
    for i=1,4 do g.reticle[i]=glyph(g,LOCK) end
    for i=1,N do g.rim[i]=glyph(g,BLADE);g.teeth[i]=glyph(g,i==1 and HOT or TOOTH) end
    g.hub=glyph(g,HUB);return g
end
local function draw(g)
    local c=g.cast
    local w,h=y3.ui.get_window_width(),y3.ui.get_window_height();local scale=h/GameAPI.get_ui_resolution_y()
    if w<=0 or scale<=0 or not c.lock.unit:is_exist() then return end
    local z=c.z+57;local x,y=project(c.x,c.y,z);local rx,ry=project(c.x+c.radius,c.y,z)
    local p=c.lock.unit:get_point();local lx,ly=project(p:get_x(),p:get_y(),p:get_z()+66)
    local size=math.max(10*scale,math.sqrt((x-rx)^2+(y-ry)^2))
    if g.x==x and g.y==y and g.w==w and g.h==h and g.scale==scale and g.size==size and
        g.angle==c.angle and g.lx==lx and g.ly==ly then return end
    if g.w~=w or g.h~=h or g.scale~=scale then g.root:set_ui_size(w/scale,h/scale);g.root:set_absolute_pos(w/2,h/2) end
    g.w,g.h,g.scale,g.x,g.y,g.lx,g.ly,g.size,g.angle=w,h,scale,x,y,lx,ly,size,c.angle
    local visible=(x+size>=0 and x-size<=w and y+size>=0 and y-size<=h) or (lx>=0 and lx<=w and ly>=0 and ly<=h)
    local function point(a,r)return x+r*size*math.cos(a),y+r*size*.78*math.sin(a) end
    for i=1,N do
        local a=math.rad(c.angle)+2*math.pi*(i-1)/N
        local bx,by=point(a,.65);local ex,ey=point(a+2*math.pi/N,.65);local tx,ty=point(a+.22,1)
        line(g.rim[i],bx,by,ex,ey,5.8,scale)
        line(g.teeth[i],bx,by,tx,ty,5,scale)
        if i==1 then g.tx,g.ty=tx,ty;g.bx,g.by=bx,by end
    end
    line(g.hub,x-3.8*scale,y,x+3.8*scale,y,8,scale)
    local arm=11*scale
    for i=1,4 do
        local a=math.pi/2*(i-1)
        line(g.reticle[i],lx+arm*math.cos(a),ly+arm*math.sin(a),lx+1.6*arm*math.cos(a),ly+1.6*arm*math.sin(a),3.4,scale)
    end
    if g.visible~=visible then g.root:set_visible(visible);g.visible=visible end
end
function View.new()
    local api,groups={},{}
    function api.track(c)
        y3.player.with_local(function(pl)local g=groups[c];if not g then g=create(pl,c);groups[c]=g end;draw(g) end)
    end
    function api.refresh()
        if next(groups) then y3.player.with_local(function()for _,g in pairs(groups) do draw(g) end end) end
    end
    function api.remove(c)
        y3.player.with_local(function()
            local g=groups[c]
            if g then g.root:set_visible(false);for _,w in ipairs(g.items) do w:remove() end;g.root:remove();groups[c]=nil end
        end)
    end
    function api.inspect(c)
        local g=groups[c]
        if g then return {visible=g.visible,x=g.x,y=g.y,bx=g.bx,by=g.by,tx=g.tx,ty=g.ty,lx=g.lx,ly=g.ly,size=g.size} end
    end
    return api
end
return View
