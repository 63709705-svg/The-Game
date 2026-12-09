"""Exercise the isolated F view, bound native-control identities and diagnostic scene in the Y3 Lua runtime."""
from pathlib import Path
import runpy,sys
HERE=Path(__file__).resolve().parent
source=HERE.parents[2]/"maps/EntryMap/script"
run=runpy.run_path(str(HERE.parent/"回营/用真实四局回放HUD.py"))["lua"]
parts=["arg={};local mods={};function require(k) if not mods[k] then mods[k]=assert(package.preload[k],k)() end;return mods[k] end"]
candidate=Path(sys.argv[2]) if len(sys.argv)>2 else HERE/"mifa_growth_view.lua"
for name,file in [("mifa_spell_build",source/"mifa_spell_build.lua"),("mifa_growth_view",candidate),("mifa_shard_popup_layers",source/"mifa_shard_popup_layers.lua")]:
    parts.append(f"package.preload['{name}']=assert(load([=====[{file.read_text(encoding='utf-8-sig')}]=====],'@{name}'))")
parts.append(r"""
local function execute(seat)
    local serial,registry=0,{}
    local function widget(parent)
        serial=serial+1
        local w={handle='ui_'..serial,children={},visible=true,alive=true}
        registry[w.handle]=w
        if parent then parent.children[#parent.children+1]=w end
        function w:create_child() return widget(self) end
        function w:get_parent() return parent end
        function w:set_ui_comp_parent(uid)
            for i,c in ipairs(parent.children) do if c==self then table.remove(parent.children,i);break end end
            parent=assert(registry[uid]);parent.children[#parent.children+1]=self
        end
        function w:get_childs()
            local z={}
            for _,c in ipairs(self.children) do if c.alive then z[#z+1]=c end end
            return z
        end
        function w:set_absolute_pos(x,y) self.px,self.py=x,y end
        function w:get_absolute_x() return self.px or 0 end
        function w:get_absolute_y() return self.py or 0 end
        function w:set_visible(s) self.visible=s end
        function w:is_visible() return self.visible end
        function w:remove() assert(self.alive);self.alive=false end
        function w:set_widget_relative_scale(x,y) self.sx,self.sy=x,y end
        function w:get_relative_scale_x() return self.sx or 1 end
        return setmetatable(w,{__index=function(_,k)
            if k:match('^set_') then return function() end end
        end})
    end
    local function pt(x,y)
        local p={};p.handle=p
        function p:get_x() return x end;function p:get_y() return y end
        return p
    end
    local root=widget();local owner={handle=seat,get_id=function()return seat end}
    local files={};local frames,caches,ended,markers=0,0,0,0
    y3={helper={unpack_list=function(a)return a end},player={with_local=function(fn)fn(owner) end},ui={get_ui=function()return root end,get_window_width=function()return 1920 end,get_window_height=function()return 1080 end},
        point={get_by_handle=function(p)return p end},particle={create=function()return {remove=function()return true,true end} end}}
    GameAPI={set_ui_comp_swallow=function()end,get_ui_resolution_y=function()return 1080 end,
        get_ui_comp_children=function(_,id)local z={};for _,w in ipairs(registry[id]:get_childs()) do z[#z+1]=w.handle end;return z end,
        api_world_pos_to_camera_pos_2d=function()return pt(960,540) end,
        screenshot_func_for_lua=function(_,name,w,h) assert(w==1280 and h==720 and not files[name]);files[name]=true end}
    require('mifa_shard_popup_layers').run({point=pt,round=function()return 1 end,run='mock',growth={state=function()return {round=1,level=1,xp=4,threshold=10,total=4} end},
        record=function(event,msg)
            if event=='PICKUP_LAYERS_FRAME' then frames=frames+1;assert(msg:find('visible1=1') and msg:find('visible2=1') and msg:find('seat='..seat))
            elseif event=='PICKUP_LAYERS_MARKER' then markers=markers+1;assert(msg:find('visible=1'))
            elseif event=='PICKUP_LAYERS_CACHE' then caches=caches+1;assert(msg:find('remaining=0'))
            elseif event=='PICKUP_LAYERS_REPARENT' then assert(msg:find('ok=1'))
            elseif event=='PICKUP_LAYERS_END' then ended=ended+1;assert(msg:find('groups=7 photos='..(frames+markers)..' total=4')) end
        end},function(n)assert(n>0)end,100,100)
    assert(frames==60 and markers==18 and caches==22 and ended==1 and #root:get_childs()==0)
    return frames+markers
end
local a,b=execute(1),execute(2);return ('2 seats, %d screenshot requests, actual native handles and call accounting checked'):format(a+b)
""")
print(run(Path(sys.argv[1]),"\n".join(parts).encode()))
