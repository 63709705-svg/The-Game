-- Real Build and growth HUD, with recorded per-widget native operations and final strings.
arg={}
function require(name)
    if package.loaded[name] then return package.loaded[name] end
    local value=assert(loadfile('../../../maps/EntryMap/script/'..name:gsub('%.','/')..'.lua'))()
    package.loaded[name]=value
    return value
end
local Build=require 'mifa_spell_build'
local columns={[4]='level',[5]='xp',[7]='build',[9]='damage',[10]='parts'}
local order={'level','xp','build','damage','parts'}
local function client(file,seat,audit)
    local c={width=1920,height=1080,new_id=0,writes={},states={},layout={},build=nil,receipts={}}
    local parent={}
    function parent:create_child(kind)
        c.new_id=c.new_id+1
        local id=c.new_id
        local w={handle=tostring(id),visible=true,scale_x=1}
        function w:set_text(value)
            self.displayed=value
            local key=columns[id]
            if key then c.writes[key]=(c.writes[key] or 0)+1; c.states[key]=value end
        end
        function w:is_visible() return self.visible end
        function w:get_relative_scale_x() return self.scale_x end
        return setmetatable(w,{__index=function(_,name)
            assert(name:match('^set_') or name=='remove',name)
            return function(self,...)
                local args={...}
                if name=='set_visible' then self.visible=args[1] end
                if name=='set_widget_relative_scale' then self.scale_x=args[1] end
                local entry=id..' '..name
                for _,v in ipairs(args) do entry=entry..' '..tostring(v) end
                c.layout[#c.layout+1]=entry
            end
        end})
    end
    function c:bind()
        y3={ui={get_ui=function() return parent end,get_window_width=function() return self.width end,
            get_window_height=function() return self.height end},player={with_local=function(cb)
                cb({handle=seat,get_id=function() return seat end}) end}}
        GameAPI={get_ui_resolution_y=function() return 1080 end,set_ui_comp_swallow=function() end}
    end
    c:bind()
    arg.lua_mifa_party_soak=audit and 'yes' or nil
    python={debug_ns_timestamp=function() return 123456789 end}
    c.view=assert(loadfile(file))().new{meta_damage=true,hero_build=function(id)
        assert(id==seat)
        return Build.stats(c.build)
    end,record=function(event,detail)
        if event=='PARTY_SOAK_HUD_TEXT' then c.receipts[#c.receipts+1]=detail end
    end}
    function c:start(round)
        self:bind()
        self.view.reset()
        self.new_id=0
        self.states={}
        self.build=Build.new(0,true)
        self.view.update{round=round,level=1,xp=0,threshold=22}
    end
    function c:action(round,data)
        self:bind()
        if data[3]=='xp' then
            self.view.update{round=round,level=tonumber(data[4]),xp=tonumber(data[5]),threshold=tonumber(data[6])}
        else
            local owner=tonumber(data[4])
            if seat==owner then
                local id=data[5]
                if data[6] then assert(Build.attune(self.build,data[6],tonumber(data[7]),id))
                else assert(Build.apply(self.build,id),'unavailable ledger option '..id) end
            end
            self.view.build_changed(owner)
        end
    end
    return c
end
local function compare(before,after)
    assert(#before.layout==#after.layout,'native geometry call count')
    for i,v in ipairs(before.layout) do assert(v==after.layout[i],v) end
    before.layout,after.layout={},{}
    before:bind()
    local first=before.view.inspect()
    after:bind()
    local second=after.view.inspect()
    for key,value in pairs(first) do assert(value==second[key],key) end
    for _,key in ipairs(order) do assert(before.states[key]==after.states[key],key) end
end
local events={}
for line in io.lines('events.tsv') do
    local row={}
    for v in line:gmatch('%S+') do row[#row+1]=v end
    events[#events+1]=row
end
for seat=1,4 do
    local a,b=client('before.lua',seat,false),client('mifa_growth_view.lua',seat,true)
    local previous={}
    local names={level='level_text',xp='xp_text',build='build_text',damage='damage_title',parts='damage_parts_text'}
    local function verify_report(cycle)
        b:bind();b.view.report_soak_text(cycle)
        local got={}
        for key,value in b.receipts[#b.receipts]:gmatch('(%w[%w_]*)=(%d+)') do got[key]=tonumber(value) end
        assert(got.cycle==cycle and #b.receipts==cycle)
        local sum_new,sum_skips=0,0
        for key,field in pairs(names) do
            local last=previous[key] or {0,0}
            local old,new=a.writes[key]-last[1],b.writes[key]-last[2]
            assert(got[field..'_init']==1)
            assert(got[field..'_writes']+got[field..'_init']==new)
            assert(got[field..'_skips']==old-new)
            sum_new,sum_skips=sum_new+new,sum_skips+old-new
            previous[key]={a.writes[key],b.writes[key]}
        end
        assert(got.native_writes==sum_new and got.duplicate_skips==sum_skips)
    end
    local round=0
    for _,event in ipairs(events) do
        local next_round=tonumber(event[1])
        if next_round~=round then
            if round>0 then
                for _,c in ipairs({a,b}) do c:bind();c.view.reset() end
                compare(a,b)
                verify_report(round)
            end
            round=next_round
            a:start(round);b:start(round);compare(a,b)
        end
        a:action(round,event);b:action(round,event);compare(a,b)
    end
    verify_report(round)
    local total_before,total_after=0,0
    for _,key in ipairs(order) do
        local old,new=a.writes[key],b.writes[key]
        total_before,total_after=total_before+old,total_after+new
        print(('seat=%d label=%s old=%d new=%d saved=%d'):format(seat,key,old,new,old-new))
    end
    print(('seat=%d total_old=%d total_new=%d saved=%d events=%d'):format(seat,total_before,total_after,total_before-total_after,#events))
    -- Test-only operations below are deliberately excluded from the actual-room counts above.
    local old_writes={}
    for _,key in ipairs(order) do old_writes[key]=b.writes[key] end
    for _,dims in ipairs({{1280,720},{800,1080},{1902,1033},{0,0},{1920,1080}}) do
        for _,c in ipairs({a,b}) do c.width,c.height=dims[1],dims[2];c:bind();c.view.step(2) end
        compare(a,b)
    end
    for _,key in ipairs(order) do assert(b.writes[key]==old_writes[key],'resize rewrote '..key) end
    for _,c in ipairs({a,b}) do c.build.permanent_rank=5;c:bind();c.view.build_changed(seat) end
    compare(a,b)
    assert(b.writes.damage>old_writes.damage and b.writes.parts>old_writes.parts)
    for _,key in ipairs({'level','xp','build'}) do assert(b.writes[key]==old_writes[key],key) end
end
print('PASS: visible text and every observed non-text native call agree at every recorded change, round restart, resize and permanent-damage update.')
assert(not client('mifa_growth_view.lua',1,false).view.report_soak_text)
print('PASS: 16 camp aggregates agree with independently observed field-level native writes and reference duplicate calls, including initial blank fills; ordinary mode has no collector.')
