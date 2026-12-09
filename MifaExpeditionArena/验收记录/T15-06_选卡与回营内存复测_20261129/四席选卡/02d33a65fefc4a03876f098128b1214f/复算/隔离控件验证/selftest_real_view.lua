-- Isolated integration test of the optional hook with the unchanged view's real Lua control flow.
package.path='staged/maps/EntryMap/script/?.lua;'..package.path
package.preload.mifa_spell_build=function() return {name=function(v)return v end} end
package.preload.mifa_spell_icons=function() return {SP_007=111,SP_013=222,SP_003=333} end
local elapsed,sequence=1000000000,0
python={debug_ns_timestamp=function() return elapsed end}
local entities={}
local methods={}
function methods:create_child(kind)
    sequence=sequence+1
    local child=setmetatable({handle=sequence,shown=true,kind=kind},{__index=methods})
    entities[sequence]=child
    return child
end
function methods:set_visible(shown) self.shown=shown end
function methods:is_visible() return self.shown end
function methods:add_local_event(_,callback) self.on_click=callback end
function methods:set_absolute_pos(x,y) self.x,self.y=x,y end
function methods:get_absolute_x() return self.x end
function methods:get_absolute_y() return self.y end
function methods:remove() self.shown=false end
local ignore=function()end
for _,setter in ipairs({'set_anchor','set_z_order','set_ui_size','set_font_size','set_text_alignment','set_text_color',
    'set_text','set_intercepts_operations','set_widget_relative_scale','set_button_enable','set_image'}) do methods[setter]=ignore end
local hud=setmetatable({},{__index=methods})
local local_seat=1
local viewer={get_id=function()return local_seat end,handle=0}
local data,receipts,inputs,cues
y3={sync={onSync=ignore,send=function(channel,m) assert(channel=='mifa_choice' and m.origin=='ui'); inputs[#inputs+1]=m end},
    ui={get_ui=function()return hud end,get_window_width=function()return 1920 end,get_window_height=function()return 1080 end},
    player={with_local=function(callback) callback(viewer) end}}
GameAPI={get_ui_resolution_y=function()return 1080 end,
    get_ui_comp_path=function(_,id) return 'choice/'..id end,
    get_comp_by_absolute_path=function(_,path) return tonumber(path:match('(%d+)$')) end,
    trigger_ui_touch_event_by_path=function(path,button)
        assert(button==0)
        local w=entities[tonumber(path:match('(%d+)$'))];assert(w.shown and w.on_click); w.on_click(viewer)
    end}
local choices={{id='SP_007',name='A',category='spell_level',before=2,after=3},
               {id='SP_013',name='B',category='spell_level',before=2,after=3},
               {id='SP_003',name='C',category='spell_level',before=2,after=3}}
local function run(seat,enabled)
    local_seat=seat
    arg={lua_mifa_natural_party='yes',lua_mifa_choice_display=enabled and 'yes' or nil}
    data={active=false}; receipts={}; inputs={}; cues={}
    local_view=require('mifa_choice_view').new{test=true,snapshot=function()return data end,
        feedback={cue=function(kind,point,id,token)
            assert(kind=='choice_open' and id==seat);cues[#cues+1]=token
        end},
        record=function(marker,detail) if marker=='NATURAL_CHOICE_DISPLAY' then receipts[#receipts+1]=detail end end}
    for i=1,300 do local_view.prepare_step() end
    assert(local_view.cached_counts()==4)
    for n=1,4 do
        if n==1 or n>=3 then data={active=false}; local_view.step() end
        local key='1/batch'..n..'/award'..n
        local pause=n<=2 and 1 or n-1
        local reward=n==2 and 2 or 1
        local delayed=enabled and (seat+pause+reward-1)%2==0
        data={active=true,seat=seat,round=1,batch_id='batch'..n,reward_id='award'..n,level=n,
              kind='level',offer_kind='level',choices=choices,revision=1,seconds=20,members={{seat=seat}}}
        local began=elapsed;local_view.step()
        assert(cues[#cues]==key and #cues==n)
        assert(local_view.inspect().visible~=delayed,'unexpected physical initial control state')
        if delayed then
            assert(not local_view.test_native_click(1))
            elapsed=began+349999999;local_view.step();assert(not local_view.inspect().visible)
            elapsed=began+350000000;local_view.step()
        end
        local state=local_view.inspect()
        assert(state.visible and state.visible_button_count==3 and state.hidden_panel_visible_buttons==0)
        assert(state.token==key and state.buttons[1].id=='SP_007' and state.buttons[1].image_visible)
        if enabled then
            elapsed=began+1399999999;assert(not local_view.test_display_input(data))
            elapsed=began+1400000000;assert(local_view.test_display_input(data))
        else assert(local_view.test_display_input==nil) end
        assert(local_view.test_native_click(1))
        assert(#inputs==n and inputs[n].reward_id=='award'..n and inputs[n].option=='SP_007')
        elapsed=elapsed+1000000000
    end
    assert(#cues==4 and #inputs==4)
    assert(#receipts==(enabled and 20 or 0))
end
for s=1,4 do run(s,false);run(s,true) end
