arg={}
local scripts='../../../../maps/EntryMap/script/'
function require(name)
    if package.loaded[name] then return package.loaded[name] end
    local path=(name=='mifa_choice_camp_preview' and '' or scripts)..name:gsub('%.','/')..'.lua'
    local lib=assert(loadfile(path))();package.loaded[name]=lib;return lib
end
local Build=require 'mifa_spell_build'
local Progression=assert(loadfile('mifa_progression.lua'))()
local function encode(t)
    if type(t)~='table' then return tostring(t) end
    local keys,values={},{}
    for k in pairs(t) do keys[#keys+1]=k end
    table.sort(keys)
    for _,k in ipairs(keys) do values[#values+1]=k..'='..encode(t[k]) end
    return '{'..table.concat(values,'|')..'}'
end
local function run(file,seat,arm,dimensions,leave,resize,profile)
    local player={get_id=function() return seat end,handle=seat}
    local nodes,stages,sends,shots={}, {}, {}, {}
    local width,height=table.unpack(dimensions)
    local role=seat%2==1 and 'CH_001' or 'CH_002'
    local hero={id=seat,build=Build.new(seat%3,true,role)}
    local growth=Progression.new({round=function() return 1 end,record=function() end},
        {hero=function(id) if id==seat then return hero end end,
         preview_upgrade=function(actor,id) return Build.preview(actor.build,id) end},{pace='tuned',pace_players=4})
    local snapshot={active=false}
    local function widget(kind,parent)
        local w={kind=kind,parent=parent,handle=#nodes+1,visible=true,props={}}
        nodes[w.handle]=w
        function w:is_visible() return self.visible and (not self.parent or self.parent:is_visible()) end
        function w:get_absolute_x() return self.props.set_absolute_pos[1] end
        function w:get_absolute_y() return self.props.set_absolute_pos[2] end
        function w:create_child(child) return widget(child,self) end
        function w:add_local_event(_,callback) self.click=callback end
        return setmetatable(w,{__index=function(_,k)
            if k=='parent' or k=='click' then return nil end
            assert(k:match('^set_'),k)
            return function(self,...)
                local args={...}
                if k=='set_visible' then self.visible=args[1] end
                self.props[k]=args
            end
        end})
    end
    local hud=widget('HUD')
    y3={player={with_local=function(f) f(player) end},ui={get_ui=function() return hud end,
        get_window_width=function() return width end,get_window_height=function() return height end},
        sync={onSync=function() end,send=function(_,d) sends[#sends+1]=d end}}
    arg={lua_mifa_run='offline',lua_mifa_natural_party='yes',lua_mifa_camp_card_preview=arm,lua_mifa_camp_card_preview_capture='yes'}
    if profile then
        arg.lua_mifa_camp_card_tracy='yes'
        enable_lua_profile=profile.callable
        y3.ltimer={wait=function(t,fn) assert(t==8 and not profile.stop);profile.stop=fn end}
    end
    python={debug_ns_timestamp=function() return 1 end}
    GameAPI={get_ui_resolution_y=function() return 1080 end,get_ui_comp_path=function(_,h)return tostring(h) end,
        get_comp_by_absolute_path=function(_,n)return tonumber(n) end,
        trigger_ui_touch_event_by_path=function(n) assert(nodes[tonumber(n)]:is_visible());nodes[tonumber(n)].click(player) end,
        screenshot_func_for_lua=function(folder,name,w,h) shots[#shots+1]=name;assert(w==width and h==height) end}
    local function record(e,line)
        if e=='CAMP_CARD_PREVIEW' then stages[#stages+1]=line end
        if e=='CAMP_TRACY' then profile.marks[#profile.marks+1]=line end
    end
    local view=assert(loadfile(file))().new{test=true,expanded_spells=true,snapshot=function(id,query)
        if query then return growth.choice_state(id,query) end
        return snapshot end,record=record}
    local start_build=encode(hero.build)
    for i=1,leave do
        if resize and i==resize then width,height=1024,768 end
        view.prepare_step()
        assert(not view.test_native_click(1))
        for _,w in ipairs(nodes) do
            if w.kind=='Button' and w:is_visible() then
                assert(w.props.set_intercepts_operations[1]==false)
                assert(w:get_absolute_x()+126*height/1080+16*height/1080<width/2-550*height/1080)
                w.click(player)
            end
        end
        assert(#sends==0 and not growth.paused() and #growth.queue(seat)==0)
    end
    assert(encode(hero.build)==start_build)
    view.step()
    for _,w in ipairs(nodes) do if w~=hud then assert(not w:is_visible(),'Preview left on departure') end end
    local next_offer=assert(growth.choice_state(seat,'camp_card_preview'))
    snapshot={active=true,round=1,batch_id='r1.level'..next_offer.level,reward_id='r1.p'..seat..'.q1',kind='level',
        level=next_offer.level,revision=1,offer_kind=next_offer.offer_kind,choices=next_offer.choices,submitted=false,
        seconds=20,members={{seat=1},{seat=2},{seat=3},{seat=4}}}
    view.step()
    local result=view.inspect()
    if profile and profile.stop then profile.stop() end
    assert(result.visible_button_count==3 and result.hidden_panel_visible_buttons==0)
    local visible={}
    for _,w in ipairs(nodes) do
        if w:is_visible() then visible[#visible+1]=encode({w.kind,w.props}) end
    end
    assert(view.test_native_click(2) and #sends==1 and sends[1].option==snapshot.choices[2].id)
    snapshot.active=false;view.step()
    return table.concat(visible,'/'),result,stages,shots
end
local tests=0
for _,dims in ipairs({{1920,1080},{1600,900},{1280,720},{1024,768}}) do
    for _,leave in ipairs({1,36,120}) do
        for seat=1,4 do
            local original=run('base_for_replay.lua',seat,nil,dims,leave)
            for _,arm in ipairs({'odd','even'}) do
                local actual,info,stages,shots=run('mifa_choice_view.lua',seat,arm,dims,leave)
                assert(actual==original,('First actual card state differs: P%d %dx%d leave=%d'):format(seat,dims[1],dims[2],leave))
                if leave==120 and dims[1]>=1280 then
                    local count=0
                    for _,line in ipairs(stages) do if line:find('stage=ready ',1,true) then count=count+1 end end
                    assert(count==3 and #shots==3)
                elseif dims[1]==1024 or leave==1 then assert(#shots==0) end
                tests=tests+1
            end
        end
    end
end
for seat=1,4 do
    local baseline=run('base_for_replay.lua',seat,nil,{1920,1080},120,38)
    local actual,_,stages=run('mifa_choice_view.lua',seat,'odd',{1920,1080},120,38)
    assert(actual==baseline and table.concat(stages,' '):find('no_space',1,true))
    tests=tests+1
end
print(('%d presentations matched after normal/early departure, seat cross-over, read-only preview and resize; zero preview submissions.'):format(tests))
local bridge=assert(io.open('base_for_replay.lua','rb'))
local original=debug.getmetatable(bridge)
local toggles={}
debug.setmetatable(bridge,{__call=function(_,enabled) toggles[#toggles+1]=enabled end})
local fixture={callable=bridge,marks={}}
run('mifa_choice_view.lua',1,'odd',{1920,1080},120,nil,fixture)
assert(type(bridge)=='userdata' and #toggles==2 and toggles[1]==true and toggles[2]==false)
assert(#fixture.marks==4 and fixture.marks[1]:find('binding_type=userdata',1,true) and fixture.marks[4]:find('pcall_ok=1',1,true))
for _,k in ipairs({{2,120},{1,1}}) do
    local none={callable=bridge,marks={}}
    run('mifa_choice_view.lua',k[1],'odd',{1920,1080},k[2],nil,none)
    assert(not none.stop and #none.marks==0 and #toggles==2)
end
debug.setmetatable(bridge,original);bridge:close()
print('Real Lua userdata with __call toggled once on P1 only, after the third screenshot. Explicit stop succeeded.')
