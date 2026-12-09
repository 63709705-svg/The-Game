-- Reuse the game's projected ground ring and add a short branched fissure only during an impact.
local View={}
local rock={229,145,113}
local shape={{-.72,-.07},{-.28,.12},{-.04,-.09},{.25,.10},{.72,-.05},{.36,.40}}
local edges={{1,2},{2,3},{3,4},{4,5},{4,6}}
local function fissure(player,site,c)
    local root=y3.ui.get_ui(player,'GameHUD'):create_child('Layout')
    root:set_anchor(.5,.5);root:set_intercepts_operations(false);root:set_z_order(44);root:set_visible(false)
    local g={root=root,points={},lines={}}
    local z=site.point:get_z()+7
    local a=math.atan(c.dy,c.dx)+math.rad(27*(site.ordinal-1))
    local ux,uy=math.cos(a),math.sin(a)
    for i,node in ipairs(shape) do
        g.points[i]=y3.point.create(site.x+site.radius*(node[1]*ux-node[2]*uy),site.y+site.radius*(node[1]*uy+node[2]*ux),z)
    end
    for i=1,#edges do
        local line=root:create_child('TextLabel')
        line:set_anchor(.5,.5);line:set_ui_size(72,72);line:set_font_size(24);line:set_text_alignment('中','中')
        line:set_text('■');line:set_text_color(table.unpack(rock));line:set_intercepts_operations(false)
        g.lines[i]=line
    end
    return g
end
local function draw(g)
    local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
    local scale=height/GameAPI.get_ui_resolution_y()
    if width<=0 or scale<=0 then return end
    local xy={}
    for i,p in ipairs(g.points) do
        local v=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
        xy[i]={v:get_x(),v:get_y()}
    end
    local a,b=xy[1],xy[5]
    if g.width==width and g.height==height and g.scale==scale and g.x==a[1] and g.y==a[2] and g.tx==b[1] and g.ty==b[2] then return end
    g.width,g.height,g.scale,g.x,g.y,g.tx,g.ty=width,height,scale,a[1],a[2],b[1],b[2]
    g.root:set_ui_size(width/scale,height/scale);g.root:set_absolute_pos(.5*width,.5*height)
    for i,edge in ipairs(edges) do
        local p,q=xy[edge[1]],xy[edge[2]]
        local dx,dy=q[1]-p[1],q[2]-p[2]
        local len=math.max(.01,math.sqrt(dx*dx+dy*dy))
        local thick=(i==5 and 3 or 4.3)*scale
        local bias=.30*thick/len
        local w=g.lines[i]
        w:set_absolute_pos(p[1]+.60*dx-dy*bias,p[2]+.60*dy+dx*bias)
        w:set_widget_relative_rotation(-math.deg(math.atan(dy,dx)))
        w:set_widget_relative_scale(len/(9*scale),thick/(11.7*scale))
    end
    g.root:set_visible(true)
end
function View.new()
    local api,active={},{}
    local ring=require('mifa_falling_view').new()
    function api.remove(c)
        local g=active[c]
        if not g then return end
        ring.remove(g.site)
        if g.crack then
            y3.player.with_local(function()
                for _,w in ipairs(g.crack.lines) do w:remove() end
                g.crack.root:remove()
            end)
        end
        active[c]=nil
    end
    function api.show(c,site,stage)
        api.remove(c)
        local g={site=site,stage=stage}
        active[c]=g
        ring.track(site,stage,stage=='impact' and 7 or 4)
        if stage=='impact' then
            y3.player.with_local(function(player) g.crack=fissure(player,site,c);draw(g.crack) end)
        end
    end
    function api.refresh()
        if not next(active) then return end
        ring.refresh()
        y3.player.with_local(function()for _,g in pairs(active) do if g.crack then draw(g.crack) end end end)
    end
    function api.inspect(c)
        local g=active[c]
        if not g then return end
        local r=ring.inspect(g.site)
        if r then r.quake=g.site.ordinal;r.width=y3.ui.get_window_width();r.height=y3.ui.get_window_height() end
        return r
    end
    return api
end
return View
