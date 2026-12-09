-- Run from this directory with the Lua 5.4 DLL shipped in Y3. Native UI calls are recorded.
function require(name)
    if package.loaded[name] then return package.loaded[name] end
    local value=assert(loadfile('../../../maps/EntryMap/script/'..name:gsub('%.','/')..'.lua'))()
    package.loaded[name]=value
    return value
end
local Build=require 'mifa_spell_build'
local cases={
    {'event','imprint',{'AU_014','AU_007','AU_008'},false,7},
    {'level','level',{'SP_013','SP_001','SP_003'},false,7},
    {'event','imprint',{'AU_007','AU_008'},false,0},
    {'event','generic',{'UG_006','UG_007','UG_008'},false,0},
    {'attune','attune',{'EL_1','EL_4'},false,0},
    {'event','imprint',{},true,0},
    {'level','level',{},true,0},
}
local function run(path,case,seat,width,height)
    local widgets,sends={},{}
    local player={handle='P'..seat,get_id=function() return seat end}
    local function node(kind,parent)
        local w={kind=kind,parent_id=parent and parent.handle or 0,handle=tostring(#widgets+1),calls={}}
        widgets[#widgets+1]=w
        function w:create_child(child) return node(child,self) end
        function w:is_visible() return self.calls.set_visible and self.calls.set_visible[1] end
        function w:get_absolute_x() return self.calls.set_absolute_pos[1] end
        function w:get_absolute_y() return self.calls.set_absolute_pos[2] end
        return setmetatable(w,{__index=function(_,key)
            assert(key:match('^set_') or key=='add_local_event',key)
            return function(self,...) self.calls[key]={...} end
        end})
    end
    local hud=node('HUD')
    y3={player={with_local=function(cb) cb(player) end},ui={get_ui=function() return hud end,
        get_window_width=function() return width end,get_window_height=function() return height end},
        sync={onSync=function() end,send=function(_,data) sends[#sends+1]=data end}}
    GameAPI={get_ui_resolution_y=function() return 1080 end,
        get_ui_comp_path=function(_,handle) return handle end,get_comp_by_absolute_path=function(_,handle) return handle end,
        trigger_ui_touch_event_by_path=function(handle) widgets[tonumber(handle)].calls.add_local_event[2](player) end}
    local state={active=true,round=1,batch_id='r1.test',reward_id='offer',revision=1,level=14,seconds=20,
        kind=case[1],offer_kind=case[2],submitted=case[4],selected='AU_007',spell_id='SP_013',node=7,
        choices={},members={{seat=1},{seat=2},{seat=3},{seat=4}}}
    for _,id in ipairs(case[3]) do
        state.choices[#state.choices+1]={id=id,name=Build.name(id),before=1,after=2,unit='枚'}
    end
    local view=assert(loadfile(path))().new{expanded_spells=true,test=true,snapshot=function() return state end}
    view.step()
    for i,option in ipairs(state.choices) do
        state.reward_id='offer'..i
        state.members[i].submitted=true
        view.step()
        assert(view.test_native_click(i) and #sends==i and sends[i].option==option.id and sends[i].origin=='ui')
    end
    return widgets,view.inspect()
end
local function equal(a,b)
    if type(a)=='function' and type(b)=='function' then return true end
    if type(a)~='table' or type(b)~='table' then return a==b end
    for k,v in pairs(a) do if not equal(v,b[k]) then return false end end
    for k in pairs(b) do if a[k]==nil then return false end end
    return true
end
local function verify_variant(path,variant,changes_per_panel,expected_image,comparison)
    local samples,rects,clicks=0,0,0
    for _,case in ipairs(cases) do
        for seat=1,4 do
            for _,dims in ipairs({{1280,720},{1920,1080},{1902,1033},{800,1080}}) do
                local before,first=run(comparison or 'before.lua',case,seat,table.unpack(dims))
                local after,second=run(path,case,seat,table.unpack(dims))
                assert(#before==#after and equal(first,second))
                local changed=0
                for i,old in ipairs(before) do
                    local new=after[i]
                    local a,b=old.calls,new.calls
                    assert(old.parent_id==new.parent_id and old.handle==new.handle)
                    if old.kind~=new.kind then
                        assert(variant~='labels')
                        assert(old.kind=='TextLabel' and a.set_text[1]=='■' and new.kind=='Image' and b.set_image[1]==expected_image)
                        local w,h=table.unpack(b.set_ui_size)
                        local scale=math.min(dims[2]/1080,dims[1]/940)
                        if variant=='accents' then
                            assert(w==210 and h==4 and math.abs(a.set_widget_relative_scale[1]*11.7-244)<1e-6)
                            assert(math.abs(b.set_absolute_pos[1]-a.set_absolute_pos[1]+14*scale)<1e-6)
                        else
                            assert(math.abs(w-a.set_widget_relative_scale[1]*11.7)<1e-6 and a.set_absolute_pos[1]==b.set_absolute_pos[1])
                        end
                        assert(math.abs(h-a.set_widget_relative_scale[2]*11.7)<1e-6)
                        assert(math.abs(a.set_absolute_pos[2]-b.set_absolute_pos[2]-.3*h*scale)<1e-6)
                        for channel=1,3 do assert(a.set_text_color[channel]==b.set_image_color[channel]) end
                        assert(b.set_image_color[4]==255 and b.set_intercepts_operations[1]==false)
                        for _,key in ipairs({'set_z_order','set_anchor','set_visible'}) do assert(equal(a[key],b[key])) end
                        changed=changed+1
                    elseif variant=='labels' and not equal(a.set_ui_size,b.set_ui_size) then
                        assert(case[5]>0 and old.kind=='TextLabel')
                        local label=a.set_text[1]
                        if label=='选择' then
                            assert(a.set_font_size[1]==19 and a.set_ui_size[1]==123 and b.set_ui_size[1]==72)
                        else
                            assert(label==(case[1]=='event' and '选择刻印' or '选择升级'))
                            assert(a.set_font_size[1]==34 and a.set_ui_size[1]==360 and b.set_ui_size[1]==184)
                        end
                        assert(a.set_ui_size[2]==b.set_ui_size[2])
                        for name,values in pairs(a) do if name~='set_ui_size' then assert(equal(values,b[name]),name) end end
                        for name in pairs(b) do assert(a[name],name) end
                        changed=changed+1
                    else
                        assert(equal(a,b),('setter difference at %s %d'):format(old.kind,i))
                    end
                end
                assert(changed==(case[5]>0 and changes_per_panel or 0))
                samples,rects,clicks=samples+1,rects+changed,clicks+#case[3]
            end
        end
    end
    print(('PASS %s: %d cases, %d modified controls, %d owner-dispatched choices per implementation'):format(path,samples,rects,clicks))
end
verify_variant('mifa_choice_view.lua','backgrounds',7,901142)
verify_variant('accent_only.lua','accents',3,901142)
verify_variant('compact_labels.lua','labels',4)
verify_variant('accent_registered.lua','accents',3,106329,'compact_labels.lua')
