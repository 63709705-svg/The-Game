local out={}
local function eq(a,b,key) assert(a==b,key..' '..tostring(a)..' / '..tostring(b)) end
local function point(x,y)
    local p={x=x,y=y}
    p.handle=p
    function p:get_x() return self.x end
    function p:get_y() return self.y end
    return p
end
local function rig(name,seat)
    local r={widgets={},serial=0,fx={},sounds={},round=1,tick=0,display='all',receipts={},created=0,removed=0,text_writes=0,spans={},clock_reads=0}
    local parent={}
    function parent:create_child()
        r.serial=r.serial+1
        local id=r.serial
        local w={handle=id,visible=true}
        r.widgets[id]=w
        function w:set_ui_size(x,y)
            self.width,self.height=x,y
            if x==170 and y==46 then self.popup=true;r.created=r.created+1 end
        end
        function w:set_text(s)
            self.text=s
            if rawget(self,'popup') then r.text_writes=r.text_writes+1 end
        end
        function w:set_visible(v) self.visible=v end
        function w:is_visible() return self.visible end
        function w:set_absolute_pos(x,y) self.x,self.y=x,y end
        function w:set_widget_relative_scale(x) self.scale=x end
        function w:get_relative_scale_x() return self.scale or 1 end
        function w:remove() assert(r.widgets[id]);r.widgets[id]=nil;if self.popup then r.removed=r.removed+1 end end
        return setmetatable(w,{__index=function(_,m)
            if m=='popup' or m=='x' or m=='text' then return nil end
            assert(m:match('^set_'),m);return function() end
        end})
    end
    function r:bind()
        local function project(p)
            if self.display=='all' then return point(960+p.x*.04,540+p.y*.04) end
            if self.display=='stacked' then return point(500,500) end
            if self.display=='none' then return point(-1000,0) end
            return point(960+p.x*.34+1450*math.sin(self.tick/23),540+p.y*.25+self.tick%120)
        end
        y3={helper={unpack_list=function(rows)return rows end},ui={get_ui=function() return parent end,get_window_width=function() return 1920 end,get_window_height=function() return 1080 end},
            player={with_local=function(f) f({handle=seat or 1,get_id=function() return seat or 1 end}) end},
            point={get_by_handle=function(p) return p end},
            particle={create=function(s)
                local e={alive=true}
                self.fx[#self.fx+1]=('new %.4f %.4f %.4f %.4f %d'):format(s.target.x,s.target.y,s.time,s.scale,s.type)
                function e:remove() assert(self.alive);self.alive=false;r.fx[#r.fx+1]='remove';return true,true end
                return e
            end}}
        GameAPI={api_world_pos_to_camera_pos_2d=project,get_ui_resolution_y=function() return 1080 end,
            set_ui_comp_swallow=function() end,get_ui_comp_children=function()
                local names={}
                for id=1,self.serial do if self.widgets[id] then names[#names+1]=id end end
                return names
            end}
        python={debug_ns_timestamp=function() self.clock_reads=self.clock_reads+1;return self.clock_reads end}
    end
    r:bind()
    r.view=require(name).new{tick=function()return r.tick end,point=point,round=function()return r.round end,
        feedback={cue=function(kind,p,who,token)
            r.sounds[#r.sounds+1]=('%s %.4f %.4f %d %s'):format(kind,p.x,p.y,who,token)
        end},record=function(event,body)
            if event=='PICKUP_LABEL_NATIVE_SPAN' then
                local d={}
                for k,v in body:gmatch('(%w[%w_]*)=([^%s]+)') do d[k]=tonumber(v) or v end
                r.spans[#r.spans+1]=d
            end
            if event~='PICKUP_LABEL_CACHE' then return end
            local t={};for k,v in body:gmatch('(%w[%w_]*)=(%d+)') do t[k]=tonumber(v) end
            r.receipts[#r.receipts+1]=t
        end}
    function r:visible()
        local ids={}
        for id,w in pairs(self.widgets) do if rawget(w,'popup') and w.visible then ids[#ids+1]=id end end
        table.sort(ids)
        local out={}
        for _,i in ipairs(ids) do
            local w=self.widgets[i]
            out[#out+1]=('%s %.6f %.6f'):format(w.text,w.x,w.y)
        end
        return table.concat(out,'|')
    end
    return r
end
local a,b=rig('baseline'),rig('candidate')
local function both(tag,fn)
    for _,r in ipairs({a,b}) do r:bind();fn(r) end
    eq(a:visible(),b:visible(),tag..' visible in creation order')
    eq(table.concat(a.fx,'|'),table.concat(b.fx,'|'),tag..' particle')
    eq(table.concat(a.sounds,'|'),table.concat(b.sounds,'|'),tag..' sounds')
    a.fx,b.fx,a.sounds,b.sounds={},{},{},{}
end
local function init(n,display)
    both('initial',function(r)
        r.round,r.tick,r.display=n,0,display
        r.view.update{round=n,level=1,xp=0,threshold=22}
    end)
end
local function pickup(e)
    both('pickup '..e.id,function(r)
        r.tick=e.t
        local item={id=e.id,x=e.x,y=e.y,amount=e.amount}
        r.view.drop(item)
        r.view.pickup(item,e.who,{round=r.round,level=e.level,xp=e.xp,threshold=e.threshold})
    end)
end
local function frame(t)
    both('tick '..t,function(r)r.tick=t;r.view.step(t) end)
end
local function reset(label,n)
    both(label,function(r) r.view.reset() end)
    assert(next(a.widgets)==nil and next(b.widgets)==nil)
    local c=b.receipts[#b.receipts]
    eq(c.cycle,n,'reset cycle');eq(c.acquired,a.created,'baseline acquisition')
    eq(c.created,b.created,'candidate creation');eq(c.removed,b.removed,'candidate removal')
    eq(c.rebind_same+c.rebind_changed,c.reused,'amount checks');eq(a.text_writes-b.text_writes,c.rebind_same,'native text writes avoided')
    assert(c.acquired==c.created+c.reused and c.returned==c.acquired and c.created==c.removed)
    assert(c.peak_idle<=16 and c.remaining==0)
    out[#out+1]=('%s %d %d %d %d %d %d %d %d %d %d %d'):format(label,n,c.acquired,c.created,c.reused,c.peak_idle,c.peak_bound,c.removed,c.rebind_same,c.rebind_changed,a.text_writes,b.text_writes)
    a.created,b.created,a.removed,b.removed,a.text_writes,b.text_writes=0,0,0,0,0,0
end
local rounds={}
for l in input:gmatch('[^\n]+') do
    local d={};for s in l:gmatch('%S+') do d[#d+1]=tonumber(s) or s end
    local n,t=d[1],d[2];rounds[n]=rounds[n] or {last=0}
    local round=rounds[n];round[t]=round[t] or {};round.last=math.max(round.last,t)
    round[t][#round[t]+1]={t=t,id=d[3],who=d[4],amount=d[5],x=d[6],y=d[7],level=d[8],xp=d[9],threshold=d[10]}
end
for _,mode in ipairs({'all','moving','none'}) do
    for n,events in ipairs(rounds) do
        init(n,mode)
        for t=0,events.last+24 do
            if events[t] then for _,e in ipairs(events[t]) do pickup(e) end end
            if t%2==0 then frame(t) end
        end
        reset(mode,n)
    end
end
-- Paused/offscreen older bindings must keep their earlier draw order after revealing.
init(9,'stacked')
local function sample(t,i)
    pickup{t=t,id='case'..i,amount=i,who=i%4+1,x=i,y=i,level=1,xp=i,threshold=99}
end
sample(0,1);frame(0);sample(0,5) -- merge after a control was already painted
both('pause',function(r)r.view.set_paused(true)end);frame(0)
both('resume',function(r)r.view.set_paused(false)end);frame(0)
for t=1,54 do
    sample(t,t+10)
    if t==14 or t==26 then both('hide',function(r)r.display='none'end) end
    if t==18 or t==32 then both('show',function(r)r.display='stacked'end) end
    if t%2==0 then frame(t) end
end
frame(76)
for t=77,111 do sample(t,t+11);if t%2==0 then frame(t) end end
-- Reset while multiple visible bindings and cached both exist.
reset('synthetic',9)
-- Returning a label after a same-tick merge must cache the merged amount. Reusing the
-- initial amount must repaint; reusing the already displayed amount must leave it alone.
init(10,'stacked')
local function amount(t,id,v)
    pickup{t=t,id=id,amount=v,who=1,x=0,y=0,level=1,xp=v,threshold=99}
end
amount(0,'a',2);frame(0);amount(0,'b',3);frame(20)
amount(22,'c',2);frame(22);frame(42)
amount(44,'d',2);frame(44);frame(64)
reset('synthetic_merge',10)
local merged=b.receipts[#b.receipts]
assert(merged.rebind_same==1 and merged.rebind_changed==1 and merged.created==1)
for _,case in ipairs({{1,'yes','yes',2,true},{1,'yes','yes',1,false},{2,'yes','yes',2,false},
                       {1,'yes',nil,2,false},{1,nil,'yes',2,false}}) do
    arg.lua_mifa_party_soak,arg.lua_mifa_party_warm_sources=case[2],case[3]
    local r=rig('candidate',case[1])
    r.round=case[4]
    for _,item in ipairs({{0,4},{22,8},{44,8}}) do
        r.tick=item[1]
        local shard={id='q'..r.tick,x=50,y=50,amount=item[2]}
        r.view.drop(shard)
        r.view.pickup(shard,1,{round=r.round,level=1,xp=item[2],threshold=99})
        r.view.step(r.tick)
        r.tick=r.tick+20
        r.view.step(r.tick)
    end
    r.view.reset()
    eq(r.clock_reads,case[5] and 4 or 0,'gated QPC reads')
    eq(#r.spans,case[5] and 2 or 0,'gated spans')
    if case[5] then
        for i,d in ipairs(r.spans) do
            eq(d.action,i==1 and 'create' or 'set_text','span covers actual call')
            eq(d.amount,i==1 and 4 or 8,'span payload')
            eq(d.cycle,r.round,'span round');eq(d.effect_tick,i==1 and 0 or 22,'span tick')
            eq(d.start_ns,i*2-1,'span start');eq(d.end_ns,i*2,'span end')
        end
    end
end
return table.concat(out,'\n')
