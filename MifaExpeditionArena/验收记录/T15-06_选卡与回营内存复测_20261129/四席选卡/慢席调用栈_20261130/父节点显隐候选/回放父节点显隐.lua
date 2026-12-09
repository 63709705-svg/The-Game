local modules={}
function require(name)
    if not modules[name] then modules[name]=assert(package.preload[name])() end
    return modules[name]
end
local widgets,sent={},{}
local win_w,win_h,seat=1920,1080,1
local shown_writes,position_writes=0,0
local methods={}
local function blank() end
for _,k in ipairs({'set_anchor','set_z_order','set_ui_size','set_font_size','set_text_alignment',
    'set_text_color','set_text','set_widget_relative_scale','set_image'}) do methods[k]=blank end
function methods:create_child(kind)
    local w=setmetatable({handle=#widgets+1,parent=self,kind=kind,shown=true,enabled=true},{__index=methods})
    widgets[#widgets+1]=w
    return w
end
function methods:set_visible(b) self.shown=b;shown_writes=shown_writes+1 end
function methods:is_visible() return self.shown end
function methods:is_real_visible() return self.shown and (self.parent==nil or self.parent:is_real_visible()) end
function methods:set_absolute_pos(x,y) self.x,self.y=x,y;position_writes=position_writes+1 end
function methods:get_absolute_x() return self.x end
function methods:get_absolute_y() return self.y end
function methods:set_button_enable(b) self.enabled=b end
function methods:set_intercepts_operations(b) self.intercepts=b end
function methods:add_local_event(_,fn) self.click=fn end
function methods:remove() self.shown=false end
local hud=setmetatable({shown=true},{__index=methods})
local viewer={get_id=function() return seat end,handle=0}
local function hit(w)
    if w and w:is_real_visible() and w.enabled and w.intercepts and w.click then w.click(viewer);return true end
    return false
end
y3={sync={onSync=blank,send=function(_,data) sent[#sent+1]=data end},
    player={with_local=function(f) f(viewer) end},
    ui={get_ui=function()return hud end,get_window_width=function()return win_w end,get_window_height=function()return win_h end}}
GameAPI={get_ui_resolution_y=function() return 1080 end,get_ui_comp_path=function(_,id) return tostring(id) end,
    get_comp_by_absolute_path=function(_,path)return tonumber(path) end,
    trigger_ui_touch_event_by_path=function(path,side) assert(side==0 and hit(widgets[tonumber(path)])) end}
local spell={}
local generic={}
for i,id in ipairs({'SP_007','SP_013','SP_003'}) do
    spell[i]={id=id,name=id,category='spell_level',before=2,after=3}
end
for i,id in ipairs({'UG_006','UG_007','UG_008'}) do
    generic[i]={id=id,name=id,category='generic',before=1,after=2}
end
local out={}
for n=1,4 do
    seat=n;widgets={};sent={};arg={}
    local data={active=false}
    local view=require('mifa_choice_view').new{test=true,snapshot=function()return data end}
    for _=1,300 do view.prepare_step() end
    assert(view.cached_counts()==4)
    for i,choices in ipairs({spell,spell,generic,generic,spell}) do
        local old_shows,old_positions=shown_writes,position_writes
        if i==4 then win_w,win_h=1280,720 elseif i==1 then win_w,win_h=1920,1080 end
        data={active=true,round=1,seat=seat,batch_id='b'..i,reward_id='r'..i,level=i,
            kind='level',offer_kind='level',choices=choices,revision=1,seconds=20,members={{seat=seat}}}
        view.step()
        local v=view.inspect()
        assert(v.visible_button_count==3 and v.hidden_panel_visible_buttons==0)
        local handles={}
        for j,b in ipairs(v.buttons) do
            assert(b.id==choices[j].id and b.image_visible==(choices==spell) and b.glyph_visible==(choices==generic))
            assert(math.abs(b.x-(win_w/2+(j-2)*278*(win_h/1080)))<.01)
            assert(math.abs(b.y-(win_h/2-15*(win_h/1080)))<.01)
            handles[j]=b.handle
        end
        local index=1+(i-1)%3
        assert(view.test_native_click(index) and #sent==i and sent[i].option==choices[index].id)
        local open_writes=shown_writes-old_shows
        local open_positions=position_writes-old_positions
        local before_close=shown_writes
        data={active=false};view.step()
        for _,id in ipairs(handles) do
            local w=widgets[id];assert(not hit(w) and not w:is_real_visible())
            if candidate then assert(not w.enabled and w.shown) end
        end
        assert(not view.test_native_click(1) and #sent==i)
        local close_writes=shown_writes-before_close
        if candidate then assert(close_writes==1) end
        out[#out+1]=table.concat({seat,i,open_writes,close_writes,open_positions,win_w,win_h,index},',')
    end
end
return table.concat(out,'\n')
