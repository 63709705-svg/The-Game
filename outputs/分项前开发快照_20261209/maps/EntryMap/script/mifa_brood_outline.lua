-- Ground-space boundaries for BS_002. Screen coordinates and widgets remain local to each viewer.
local Strip=require 'mifa_warning_strip'
local Outline={}
local counts={tongue=6,whirl=24}
local circle={}
for i=1,counts.whirl do
    local angle=(i-1)*2*math.pi/counts.whirl
    circle[i]={math.cos(angle),math.sin(angle)}
end
function Outline.new(world,combat)
    local api,groups={},{}
    local function group(kind,viewer)
        if groups[kind] then return groups[kind] end
        local root=y3.ui.get_ui(viewer,'GameHUD'):create_child('Layout')
        root:set_anchor(.5,.5)
        root:set_intercepts_operations(false)
        root:set_z_order(10)
        root:set_visible(false)
        local g={root=root,edges={},group_ui={edge_backs={}},last_lines={},kind=kind}
        groups[kind]=g
        return g
    end
    local function add(g)
        local i=#g.edges+1
        g.group_ui.edge_backs[i]=Strip.create(g.root,30,22,32)
        g.edges[i]=g.kind=='tongue' and Strip.create(g.root,255,158,44) or Strip.create(g.root,237,117,240)
    end
    local function remove()
        for _,g in pairs(groups) do
            if g.item then g.item.hud_lines=nil end
            g.root:set_visible(false)
            for i,w in ipairs(g.edges) do w:remove();g.group_ui.edge_backs[i]:remove() end
            g.root:remove()
        end
        groups={}
    end
    local function local_view(fn)
        y3.player.with_local(function(viewer)
            if combat.has_left and combat.has_left(viewer:get_id()) then remove();return end
            fn(viewer)
        end)
    end
    function api.prepare()
        local_view(function(viewer)
            if groups.whirl and #groups.whirl.edges==counts.whirl then return end
            local kind=(not groups.tongue or #groups.tongue.edges<counts.tongue) and 'tongue' or 'whirl'
            add(group(kind,viewer))
        end)
    end
    function api.hide(kind)
        local g=groups[kind]
        if g and g.item then
            g.item.hud_lines=nil;g.item=nil
            g.root:set_visible(false)
        end
    end
    function api.clear()
        y3.player.with_local(remove)
    end
    function api.draw(kind,w)
        if not w then api.hide(kind);return end
        local_view(function(viewer)
            local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
            if width<=0 or height<=0 then api.hide(kind);return end
            local scale=height/GameAPI.get_ui_resolution_y()
            local g=group(kind,viewer)
            while #g.edges<counts[kind] do add(g) end
            if g.width~=width or g.height~=height or g.scale~=scale then
                g.root:set_ui_size(width/scale,height/scale)
                g.root:set_absolute_pos(width/2,height/2)
                g.width,g.height,g.scale=width,height,scale
                g.last_lines={}
            end
            if kind=='whirl' then
                local x1,y1=Strip.project(world,w.x+w.radius*circle[1][1],w.y+w.radius*circle[1][2])
                local px,py=x1,y1
                for i=1,counts.whirl do
                    local nx,ny=x1,y1
                    if i<counts.whirl then nx,ny=Strip.project(world,w.x+w.radius*circle[i+1][1],w.y+w.radius*circle[i+1][2]) end
                    Strip.line(g,i,px,py,nx,ny,scale,4)
                    px,py=nx,ny
                end
            else
                local function at(t,offset)
                    return Strip.project(world,w.x+t*w.dx-offset*w.dy,w.y+t*w.dy+offset*w.dx)
                end
                local h=w.radius
                local lx,ly=at(0,h)
                local rx,ry=at(0,-h)
                local ex,ey=at(w.span,h)
                local fx,fy=at(w.span,-h)
                Strip.line(g,1,lx,ly,ex,ey,scale,4)
                Strip.line(g,2,rx,ry,fx,fy,scale,4)
                Strip.line(g,3,ex,ey,fx,fy,scale,4)
                Strip.line(g,4,rx,ry,lx,ly,scale,4)
                local tx,ty=at(w.span,0)
                local bx,by=at(math.max(0,w.span-75),h*.48)
                local cx,cy=at(math.max(0,w.span-75),-h*.48)
                Strip.line(g,5,bx,by,tx,ty,scale,4)
                Strip.line(g,6,cx,cy,tx,ty,scale,4)
            end
            if g.item~=w then
                if g.item then g.item.hud_lines=nil end
                g.item=w;g.root:set_visible(true)
            end
            w.hud_lines=g.last_lines
        end)
    end
    return api
end
return Outline
