local viewer={get_id=function()return 1 end,handle='P1'}
local function trial(path,kind,count,submitted,seat,wid,hei)
    viewer.get_id=function() return seat or 1 end
    local list,widgets,sends={},{},{}
    local function widget(kind,parent)
        local w={kind=kind,parent=parent,handle=tostring(#list+1)}
        list[#list+1]=w;widgets[w.handle]=w
        function w:create_child(k)return widget(k,self) end
        function w:is_visible()return self.set_visible and self.values.set_visible[1] end
        function w:get_absolute_x()return self.values.set_absolute_pos[1] end
        function w:get_absolute_y()return self.values.set_absolute_pos[2] end
        w.values={}
        return setmetatable(w,{__index=function(_,k)
            return function(self,...)self.values[k]={...} end
        end})
    end
    local hud=widget('HUD')
    GameAPI={get_ui_resolution_y=function()return 1080 end,
        get_ui_comp_path=function(_,h)return h end,get_comp_by_absolute_path=function(_,h)return h end,
        trigger_ui_touch_event_by_path=function(h)widgets[h].values.add_local_event[2](viewer)end}
    y3={player={with_local=function(cb)cb(viewer)end},ui={get_ui=function()return hud end,
        get_window_width=function()return wid or 1280 end,get_window_height=function()return hei or 720 end},
        sync={onSync=function()end,send=function(_,data)sends[#sends+1]=data end}}
    local s={active=true,round=1,batch_id='one',reward_id='one',revision=1,level=2,seconds=20,
        kind=kind or 'level',submitted=submitted,selected='UG_006',spell_id='SP_003',node=7,
        members={{seat=1},{seat=2}},choices={}}
    for i,id in ipairs({'UG_006','UG_007','UG_008'})do
        if i>(count or 3) then break end
        s.choices[#s.choices+1]={id=id,name=id,before=1,after=2,unit='x'}
    end
    local v=assert(loadfile(path))().new{test=true,snapshot=function()return s end}
    v.step();local one=v.inspect()
    if not submitted then
        for i,option in ipairs(s.choices) do
            if i>1 then s.reward_id='open'..i;v.step() end
            assert(v.test_native_click(i) and #sends==i and sends[i].option==option.id)
        end
    end
    return list,one
end
local oldpath,newpath='../production_choice_view.lua','maps/EntryMap/script/mifa_choice_view.lua'
local old,a=trial(oldpath)
local new,b=trial(newpath)
assert(#old==#new and a.button_count==3 and b.visible_button_count==3)
local function same(x,y)if not x or not y then return x==y end;if #x~=#y then return false end
    for i=1,#x do if x[i]~=y[i] then return false end end;return true end
local changed=0
for i,base in ipairs(old) do
    local now=new[i]
    local oldparent,newparent=rawget(base,'parent'),rawget(now,'parent')
    assert((oldparent and oldparent.handle)==(newparent and newparent.handle))
    if base.kind=='TextLabel' and base.values.set_text[1]=='■' then
        local x,y=table.unpack(base.values.set_widget_relative_scale)
        local w,h=table.unpack(now.values.set_ui_size)
        assert(now.kind=='Image' and now.values.set_image[1]==901142 and math.abs(x*11.7-w)<.00001 and math.abs(y*11.7-h)<.00001)
        assert(now.values.set_intercepts_operations[1]==false and now.values.set_image_color[4]==255 and base.values.set_font_size[1]==24)
        for j=1,3 do assert(now.values.set_image_color[j]==base.values.set_text_color[j]) end
        local p,q=base.values.set_absolute_pos,now.values.set_absolute_pos
        assert(p[1]==q[1] and math.abs(p[2]-q[2]-.3*h*2/3)<1e-6)
        changed=changed+1
    else
        assert(now.kind==base.kind and same(now.values.set_ui_size,base.values.set_ui_size))
        assert(same(now.values.set_absolute_pos,base.values.set_absolute_pos) and same(now.values.set_text,base.values.set_text))
    end
end
assert(changed==7)
for i,btn in ipairs(a.buttons)do assert(btn.handle==b.buttons[i].handle and btn.x==b.buttons[i].x and btn.y==b.buttons[i].y) end
print(('PASS: %d unchanged node positions/handlers outside seven centered drawables and %d replaced rectangles; owner click verified.'):format(#old-changed,changed))
for _,variant in ipairs({{'level',2,false},{'level',3,true},{'event',1,false},{'event',3,false},{'attune',2,false}}) do
    local from=trial(oldpath,table.unpack(variant))
    local to=trial(newpath,table.unpack(variant))
    assert(#from==#to)
    for i,prior in ipairs(from) do
        local next=to[i]
        assert(prior.kind==next.kind)
        for k,args in pairs(prior.values) do
            if k=='add_local_event' then assert(next.values[k][1]==args[1])
            else assert(same(args,next.values[k])) end
        end
        for k in pairs(next.values) do assert(prior.values[k]) end
    end
end
for _,dims in ipairs({{1280,720},{1920,1080},{1902,1033}}) do
    for seat=1,2 do
        local _,p=trial(oldpath,'level',3,false,seat,table.unpack(dims))
        local _,q=trial(newpath,'level',3,false,seat,table.unpack(dims))
        for i,button in ipairs(p.buttons) do
            assert(button.id==q.buttons[i].id and button.handle==q.buttons[i].handle and button.x==q.buttons[i].x and button.y==q.buttons[i].y)
        end
    end
end
print('PASS: five unaffected reward modes preserve every native setter; both seats at three resolutions preserve each of the three targets.')
