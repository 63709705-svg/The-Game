local out={}
local Build=require 'mifa_spell_build'
local viewer={}
local function same(x,y,key)
    if type(x)~='table' or type(y)~='table' then assert(x==y,key..' '..tostring(x)..' / '..tostring(y));return end
    for k,v in pairs(x) do same(v,y[k],key..'.'..k) end
    for k in pairs(y) do assert(x[k]~=nil,key..'.'..k) end
end
local function window(seat,before,kind)
    local w={widgets={},calls={},shown=true,width=1920,height=1080,design=1080,next=0}
    local parent={}
    function parent:create_child(kind)
        w.next=w.next+1
        local id=w.next
        local real={type=kind,set_visible={true}}
        w.widgets[id]=real
        local obj={handle=id}
        function obj:remove() assert(w.widgets[id]);w.widgets[id]=nil end
        function obj:is_visible() return real.set_visible[1] end
        function obj:get_relative_scale_x() return (real.set_widget_relative_scale or {1})[1] end
        return setmetatable(obj,{__index=function(_,method)
            assert(method:match('^set_'),method)
            return function(self,...)
                assert(w.widgets[id],method..' on deleted widget')
                real[method]={...}
                w.calls[method]=(w.calls[method] or 0)+1
            end
        end})
    end
    function w:bind()
        viewer={handle=seat,get_id=function() return seat end}
        y3={ui={get_ui=function() return parent end,get_window_width=function() return self.width end,
            get_window_height=function() return self.height end},player={with_local=function(f) f(viewer) end}}
        GameAPI={get_ui_resolution_y=function() return self.design end,set_ui_comp_swallow=function() end}
    end
    w:bind()
    local source=(before and 'old' or 'new')..kind
    local world={record=function() end,meta_damage=true,hero_build=function(id)
        assert(id==seat)
        if w.no_build then return end
        return Build.stats(w.build)
    end}
    w.view=require(source).new(world)
    return w
end
local function verify(a,b,where)
    same(a.widgets,b.widgets,where)
    a:bind();local old=a.view.inspect()
    b:bind();same(old,b.view.inspect(),where..'.inspect')
end
local function act(a,b,key,f)
    for _,w in ipairs({a,b}) do w:bind();f(w) end
    verify(a,b,key)
end
local function count(a,b,kind,seat,round)
    for _,m in ipairs({'set_absolute_pos','set_ui_size','set_widget_relative_scale','set_text_color','set_text','set_visible'}) do
        local before,after=a.calls[m] or 0,b.calls[m] or 0
        assert(after<=before,m)
        out[#out+1]=('%s\t%d\t%d\t%s\t%d\t%d'):format(kind,seat,round,m,before,after)
    end
    a.calls,b.calls={},{}
end
for seat=1,4 do
    local xa,xb=window(seat,true,'xp'),window(seat,false,'xp')
    local ba,bb=window(seat,true,'boss'),window(seat,false,'boss')
    local previous
    for line in input:gmatch('[^\n]+') do
        local e={}
        for v in line:gmatch('%S+') do e[#e+1]=tonumber(v) or v end
        local round,op=e[1],e[2]
        if round~=previous then
            if previous then count(xa,xb,'xp',seat,previous);count(ba,bb,'boss',seat,previous) end
            act(xa,xb,'camp reset',function(w) w.view.reset();w.next=0;w.build=Build.new(0,true) end)
            act(ba,bb,'boss reset',function(w) w.view.clear();w.next=0 end)
            assert(next(xa.widgets)==nil and next(ba.widgets)==nil)
            act(xa,xb,'initial XP',function(w) w.view.update{round=round,level=1,xp=0,threshold=22} end)
            previous=round
        end
        if op=='xp' then
            act(xa,xb,line,function(w) w.view.update{round=round,level=e[3],xp=e[4],threshold=e[5]} end)
        elseif op=='choice' then
            act(xa,xb,line,function(w)
                if e[3]==seat then
                    if e[5] then assert(Build.attune(w.build,e[5],e[6],e[4])) else assert(Build.apply(w.build,e[4])) end
                end
                w.view.build_changed(e[3])
            end)
        else
            assert(op=='boss')
            act(ba,bb,line,function(w) w.view.update(e[3],e[4],e[5],e[6]==1,e[7]==1,e[8]==1) end)
        end
    end
    count(xa,xb,'xp',seat,previous);count(ba,bb,'boss',seat,previous)
    -- Separate edge cases from the four real rounds above.
    for _,d in ipairs({{1280,720},{800,1080},{0,0},{1902,1033},{1920,1080}}) do
        act(xa,xb,'XP resize',function(w) w.width,w.height=d[1],d[2];w.view.step(2) end)
        act(ba,bb,'boss resize',function(w) w.width,w.height=d[1],d[2];w.view.update(2,50.2,99,false,false,false) end)
    end
    for _,d in ipairs({{1,0,100,false,false,false},{1,0,100,true,false,false},{2,50.11,100,true,false,false},{2,50.15,100,true,false,false},{3,10,100,false,false,true},{3,0,100,false,true,false}}) do
        act(ba,bb,'boss edge',function(w) w.view.update(table.unpack(d)) end)
    end
    act(xa,xb,'recreate without build',function(w) w.view.reset();w.next=0;w.no_build=true;w.view.update{round=5,level=1,xp=0,threshold=22} end)
    act(xa,xb,'build late',function(w) w.no_build=false;w.view.build_changed(seat) end)
    act(xa,xb,'hidden fill resize',function(w) w.width,w.height=800,600;w.view.step(2) end)
    act(xa,xb,'reveal fill',function(w) w.view.update{round=5,level=1,xp=11,threshold=22} end)
    act(xa,xb,'clear',function(w) w.view.reset() end)
    act(ba,bb,'clear',function(w) w.view.clear() end)
    assert(next(xa.widgets)==nil and next(ba.widgets)==nil)
end
return table.concat(out,'\n')