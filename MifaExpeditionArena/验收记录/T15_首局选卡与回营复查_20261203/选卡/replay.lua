-- Native-call model, running the unmodified and candidate view against the same first-round choices.
local scripts='../../../maps/EntryMap/script/'
function require(name)
    if package.loaded[name] then return package.loaded[name] end
    local value=assert(loadfile(scripts..name..'.lua'))()
    package.loaded[name]=value
    return value
end
local Build=require 'mifa_spell_build'
local function copy(t)
    local u={}
    for k,v in pairs(t) do u[k]=v end
    return u
end
local function serial(t)
    if type(t)~='table' then return tostring(t) end
    local keys,parts={},{}
    for k in pairs(t) do keys[#keys+1]=k end
    table.sort(keys)
    for _,k in ipairs(keys) do parts[#parts+1]=tostring(k)..'='..serial(t[k]) end
    return '{'..table.concat(parts,'|')..'}'
end
local function run(file,seat,glyph_dump)
    local nodes,outputs,counters,send={}, {}, {}, {}
    local width,height,resolution=1920,1080,1080
    local state={active=false}
    local timestamp,visible_marks=0,0
    local function ui(kind,parent)
        local w={handle=#nodes+1,kind=kind,parent=parent,values={},visible=true}
        nodes[w.handle]=w
        function w:is_visible() return self.visible and (not self.parent or self.parent:is_visible()) end
        function w:create_child(child) return ui(child,self) end
        function w:get_absolute_x() return self.values.set_absolute_pos[1] end
        function w:get_absolute_y() return self.values.set_absolute_pos[2] end
        function w:add_local_event(_,cb) self.click=cb end
        return setmetatable(w,{__index=function(_,method)
            if method=='click' or method=='parent' then return nil end
            assert(method:match('^set_'),method)
            return function(self,...)
                local args={...}
                counters[method]=(counters[method] or 0)+1
                if method=='set_visible' then self.visible=args[1] end
                self.values[method]=args
            end
        end})
    end
    local hud=ui('HUD')
    local player={get_id=function() return seat end,handle='P'..seat}
    y3={ui={get_ui=function() return hud end,get_window_width=function() return width end,get_window_height=function() return height end},
        player={with_local=function(cb) cb(player) end},
        sync={onSync=function() end,send=function(_,data) send[#send+1]=copy(data) end}}
    GameAPI={get_ui_resolution_y=function() return resolution end,get_ui_comp_path=function(_,id) return tostring(id) end,
        get_comp_by_absolute_path=function(_,name) return tonumber(name) end,
        trigger_ui_touch_event_by_path=function(name) local w=nodes[tonumber(name)];assert(w:is_visible());w.click(player) end}
    arg={lua_mifa_natural_party='yes'}
    python={debug_ns_timestamp=function() timestamp=timestamp+1;return timestamp end}
    local view=assert(loadfile(file))().new{expanded_spells=true,test=true,snapshot=function() return state end,
        record=function(event,detail)
            if event=='NATURAL_CARD_TRACE' and detail:find('action=cards_visible ',1,true) then visible_marks=visible_marks+1 end
        end}
    local function capture(tag)
        local values={}
        for i,w in ipairs(nodes) do values[i]={w.kind,w.parent and w.parent.handle or 0,w:is_visible(),w.values} end
        outputs[#outputs+1]={tag=tag,state=serial(values),screen=serial(view.inspect()),sends=serial(send),visible_marks=visible_marks}
    end
    for _=1,120 do view.prepare_step() end
    local hero=Build.new(0,true,'CH_001')
    local actual,waiting=0,0
    for line in io.lines('offers.tsv') do
        local s,batch,tick,reward,mode,ids,picked=line:match('^(%d+)\t([^\t]+)\t(%d+)\t([^\t]+)\t([^\t]+)\t([^\t]+)\t(%S+)$')
        if tonumber(s)==seat then
            local kind,offer=mode:match('^(%a+)/(%a+)/')
            local choices,index={},nil
            for id in ids:gmatch('[^,]+') do
                choices[#choices+1]=assert(Build.preview(hero,id),id)
                if id==picked then index=#choices end
            end
            state={active=true,round=1,batch_id=batch,reward_id=reward,revision=1,level=tonumber(batch:match('level(%d+)')) or 11,
                   kind=kind,offer_kind=offer,choices=choices,submitted=false,seconds=20,members={{seat=1},{seat=2},{seat=3},{seat=4}}}
            view.step();capture('show '..batch)
            if glyph_dump then
                for _,w in ipairs(nodes) do
                    local props=w.values
                    if w.kind=='TextLabel' and w:is_visible() and props.set_text and props.set_text[1]~='' then
                        local v=props.set_text[1]
                        if not v:match('^P1') and not v:match('^剩余') then
                            glyph_dump:write(table.concat({seat,batch,w.handle,props.set_font_size[1],
                                table.concat(props.set_text_color,','),v},'\t'),'\n')
                        end
                    end
                end
            end
            state.seconds=19
            state.members[seat%4+1].submitted=true
            view.step();capture('still open '..batch)
            if not glyph_dump and batch=='r1.level5' then
                width,height=1280,720
                view.step();capture('resize visible')
            elseif not glyph_dump and batch=='r1.level7' then
                state.revision=2
                view.step();capture('same instance revised')
            end
            assert(view.test_native_click(index) and send[#send].option==picked and send[#send].origin=='ui')
            assert(not view.test_repeat() or send[#send].option==picked)
            state.submitted,state.selected,state.members[seat].submitted=true,picked,true
            view.step();capture('waiting '..batch)
            assert(not view.test_native_click(index))
            waiting=waiting+1
            state={active=false};view.step();capture('closed '..batch)
            assert(not view.test_native_click(index))
            if not glyph_dump then
                if batch=='r1.level8' then width,height=1600,900 end
                if batch=='r1.level9' then resolution=1440 end
                if batch=='r1.level10' then width,height=1000,1000 end
            end
            assert(Build.apply(hero,picked))
            actual=actual+1
        end
    end
    assert(actual==12 and waiting==12)
    return outputs,counters,#nodes
end
local sums={}
for seat=1,4 do
    local a,ca,old_nodes=run('before.lua',seat)
    local b,cb,new_nodes=run('mifa_choice_view.lua',seat)
    assert(#a==#b and old_nodes==new_nodes)
    for i in ipairs(a) do
        for _,field in ipairs({'tag','state','screen','sends','visible_marks'}) do
            assert(a[i][field]==b[i][field],seat..'/'..a[i].tag..'/'..field)
        end
    end
    for k,v in pairs(ca) do
        if k=='set_absolute_pos' then assert(cb[k]<v)
        else assert(cb[k]==v,k) end
        if not sums[k] then sums[k]={0,0} end
        sums[k][1]=sums[k][1]+v;sums[k][2]=sums[k][2]+cb[k]
    end
    print(('P%d: %d visual/input snapshots equal; nodes=%d; 12 actual offers, 12 submitted panels; position calls=%d => %d'):format(
        seat,#a,old_nodes,ca.set_absolute_pos,cb.set_absolute_pos))
end
for _,k in ipairs({'set_absolute_pos','set_visible','set_ui_size','set_text','set_text_color','set_image'}) do
    print(k,sums[k][1],sums[k][2])
end
local glyph_dump=assert(io.open('native_order_visible.tsv','wb'))
for seat=1,4 do run('before.lua',seat,glyph_dump) end
glyph_dump:close()
