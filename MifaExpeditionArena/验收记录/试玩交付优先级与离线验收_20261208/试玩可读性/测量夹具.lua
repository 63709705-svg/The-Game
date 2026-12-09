-- Run in the project directory. The directly loaded candidate is separate from production.
local old_source=os.getenv('BOSS_WARNING_BASELINE')
local candidate=os.getenv('BOSS_WARNING_CANDIDATE')
assert(not (old_source and candidate))
local baseline=not candidate
local View=assert(loadfile(old_source or candidate or 'maps/EntryMap/script/mifa_boss_attacks_view.lua'))()
local output=baseline and 'before' or 'after'
local handles,particles,writes={},0,0
local width,height,pan=1280,720,0
local function noop() end
local function point(x,y)
    local p={get_x=function() return x end,get_y=function() return y end}
    p.handle=p
    return p
end
local function widget(parent)
    local w={parent=parent,order=#handles+1}
    function w:create_child() return widget(self) end
    function w:set_text_color(r,g,b) self.rgb=('%d,%d,%d'):format(r,g,b) end
    function w:set_text(v) self.text=v end
    function w:set_visible(v) self.visible=v end
    function w:set_z_order(v) self.depth=v end
    function w:is_visible() return self.visible end
    function w:set_intercepts_operations(v) assert(v==false) end
    function w:set_absolute_pos(x,y) self.x,self.y=x,y;writes=writes+1 end
    function w:set_widget_relative_scale(x,y) self.sx,self.sy=x,y;writes=writes+1 end
    function w:set_widget_relative_rotation(v) self.rotation=v;writes=writes+1 end
    function w:remove() assert(not self.removed);self.removed=true end
    w.set_anchor,w.set_ui_size,w.set_font_size,w.set_text_alignment=noop,noop,noop,noop
    handles[#handles+1]=w
    return w
end
local hud=widget()
local viewer={}
y3={player={with_local=function(f) f(viewer) end},point={get_by_handle=function(p) return p end},
    ui={get_ui=function() return hud end,get_window_width=function() return width end,get_window_height=function() return height end},
    particle={create=function()
        particles=particles+1
        return {remove=function() particles=particles-1 end}
    end}}
local function project(x,y)
    local k=height/720
    return width/2+(y-1300)*.4*k+pan,height*.64+(x-3110)*.34*k
end
GameAPI={get_ui_resolution_y=function() return 1080 end,api_world_pos_to_camera_pos_2d=function(p)
    return point(project(p:get_x(),p:get_y()))
end}
arg={}
local view=View.new{point=point}
local orange,purple,ink='255,158,44','237,117,240','42,29,38'
local function close(a,b) return math.abs(a-b)<.00001 end
local function prepare(n)
    for _=1,n do
        local count=#handles
        view.prepare()
        assert(#handles-count<=3,'prewarm widget creation per step')
    end
end
local function warning(kind,degrees)
    local angle=math.rad(degrees)
    local s={kind=kind,x=3110,y=1300,dx=-math.cos(angle),dy=math.sin(angle),radius=kind=='barrage' and 47 or 51,
        span=kind=='barrage' and 1830 or 171,target={unit={get_point=function() return point(2745,1256) end}}}
    view.warning(s)
    assert(s.hud_created==0 and s.group_ui.root:is_visible(),'warning must be ready before display')
    for _,edge in ipairs(s.edges) do assert(edge.x and edge.y,'first frame needs all eleven original strokes') end
    for _,dark in ipairs(s.group_ui.backing or {}) do assert(dark.visible==false,'first frame reserves native writes for colour') end
    view.draw(s)
    return s
end
local function check_lane(s,n)
    assert(#s.edges==11)
    local dark={}
    for _,w in ipairs(handles) do
        if w.parent==s.group_ui.root and w.rgb==ink then dark[#dark+1]=w end
    end
    local count=s.kind=='barrage' and not baseline and 3 or 0
    assert(#dark==count)
    for i,edge in ipairs(s.edges) do
        assert(edge.rgb==(s.kind=='barrage' and orange or purple))
        if i<=3 then
            local side=({0,1,-1})[i]
            local nx,ny=-s.dy*s.radius*side,s.dx*s.radius*side
            local ax,ay=project(s.x+nx,s.y+ny)
            local bx,by=project(s.x+s.dx*s.span+nx,s.y+s.dy*s.span+ny)
            local lx,ly=bx-ax,by-ay
            assert(close(edge.x,(ax+bx)/2) and close(edge.y,(ay+by)/2))
            assert(close(edge.sx*11.7*height/1080,math.sqrt(lx*lx+ly*ly)) and close(edge.rotation,-math.deg(math.atan(ly,lx))))
            assert(close(edge.sy*11.7,i==1 and 2 or 4))
            local back=dark[i]
            if back then
                assert(back.depth<edge.depth,'the orange stroke must render in front of its outline')
                assert(back.visible,'the next projected update shows the contrast stroke')
                local dist=math.sqrt((back.x-edge.x)^2+(back.y-edge.y)^2)
                assert(close(dist,(edge.sy*11.7/2+2)*height/1080),'independent adjacent stroke')
                assert(close(lx*(back.x-edge.x)+ly*(back.y-edge.y),0),'perpendicular offset')
                assert(back.sx==edge.sx and back.rotation==edge.rotation and close(back.sy*11.7,3))
            end
        else
            assert(close(edge.sy*11.7,3),'rounded end thickness')
        end
    end
    if s.kind=='tracking' then assert(s.reticle.text=='◎' and s.lock_label.text=='追踪锁定') end
    if n then
        local e=s.edges[1]
        print(('WARNING_LANE version=%s size=%dx%d pan=%d kind=%s lane=%d center=(%.3f,%.3f) angle=%.3f radius=%d span=%d edges=%d outlines=%d dark_stroke=%.3fpx created_at_warning=%d')
            :format(output,width,height,pan,s.kind,n,e.x,e.y,e.rotation,s.radius,s.span,#s.edges,count,count>0 and 3*height/1080 or 0,s.hud_created))
    end
end
prepare(16)
local first={}
for i,a in ipairs({-24,0,24}) do first[i]=warning('barrage',a);check_lane(first[i],i) end
local before=writes
for _,s in ipairs(first) do view.draw(s) end
assert(writes==before,'identical geometry must cause no new writes')
width,height,pan=1920,1080,24
for i,s in ipairs(first) do view.draw(s);check_lane(s,i) end
for _,s in ipairs(first) do local root=s.group_ui.root;view.release_warning(s);assert(not root.visible and not s.edges) end
prepare(80)
local warmed=#handles
local full={}
for i,a in ipairs({-38,-18,0,18,38}) do full[i]=warning('barrage',a);check_lane(full[i],i) end
for _=1,2 do full[#full+1]=warning('tracking',0);check_lane(full[#full],#full) end
assert(#handles==warmed,'the full volley reused its prewarmed controls')
for _,s in ipairs(full) do view.release_warning(s) end
view.clear_warning_pool()
for i=2,#handles do assert(handles[i].removed,'leaked projected widget') end
assert(particles==0,'leaked arrow')
print(('BOSS_WARNING_CONTRAST PASS version=%s groups=7 pooled_widgets=%d live=0'):format(output,warmed-1))
