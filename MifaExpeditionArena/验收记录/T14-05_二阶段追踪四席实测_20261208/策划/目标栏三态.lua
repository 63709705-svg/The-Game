-- Read TextLabel content from production objective snapshots made by three archived gameplay fixtures.
local labels={}
local Widget={}
local function noop() end
for _,name in ipairs({'set_anchor','set_ui_size','set_font_size','set_text_alignment','set_text_color',
    'set_intercepts_operations','set_absolute_pos','set_widget_relative_scale'}) do Widget[name]=noop end
function Widget:create_child()
    local obj=setmetatable({visible=true},{__index=Widget})
    labels[#labels+1]=obj
    return obj
end
function Widget:set_text(value) self.text=value end
function Widget:remove() self.visible=false end
function Widget:set_visible(value) self.visible=value end
function Widget:is_visible() return self.visible end
local layer=require 'mifa_seal_view'
local observed={}
local dense=0
local function paint(event,s,condition,prior)
    local player={get_id=function() return 1 end}
    local old_ui,old_local,old_api=y3.ui,y3.player.with_local,GameAPI
    y3.ui={get_ui=function() return Widget end,get_window_width=function() return 1600 end,get_window_height=function() return 900 end}
    y3.player.with_local=function(f) f(player) end
    GameAPI={get_ui_resolution_y=function() return 900 end}
    labels={}
    local v=layer.new{hero=function() return nil end}
    local function read()
        v.update(s)
        local hud=v.inspect()
        local visible={}
        for _,label in ipairs(labels) do if label.visible and label.text and #label.text>0 then visible[label.text]=true end end
        assert(not visible['本次远征结束'] and not visible['此地灯路已恢复'])
        assert(hud.visible==(condition~=nil))
        if condition then
            assert(hud.title==condition and visible[condition],s.phase..' '..tostring(hud.title))
            if s.phase=='active' then
                local counter=s.event and ('%d / %d'):format(s.collected,s.total) or ('余 %d / 3 座'):format(s.remaining)
                assert(hud.clock_text:find(counter,1,true) and visible[hud.clock_text])
            else assert(hud.clock_text==nil and hud.markers==0) end
        end
    end
    if prior then
        v.update(prior)
        local old=v.inspect().clock_text
        read()
        assert(old~=v.inspect().clock_text and math.ceil((prior.deadline-prior.tick)/20)==math.ceil((s.deadline-s.tick)/20))
        print(('LIVE %s %s -> %s same second'):format(event,old,v.inspect().clock_text))
    end
    read();v.reset();read();v.reset()
    assert(not v.inspect().visible)
    y3.ui,y3.player.with_local,GameAPI=old_ui,old_local,old_api
    if not prior then dense=dense+1 end
    print(('TEXT %s phase=%s tick=%d %s'):format(event,s.phase,s.tick,condition or '已隐藏'))
end
local names={EV_001='拾集夜孢',EV_002='破除封像',EV_004='献火镇域'}
local short={EV_001='夜孢',EV_002='封像',EV_004='献火'}
local live,prior={},{}
local function observe(id,s)
    if s.phase=='active' and not live[id] then
        local old=prior[id]
        if old and (old.remaining~=s.remaining or old.collected~=s.collected)
            and math.ceil((old.deadline-old.tick)/20)==math.ceil((s.deadline-s.tick)/20) then
            live[id]=true
            paint(id,s,'当前目标 · '..names[id],old)
        end
        prior[id]=s
    end
    local key=id..':'..s.phase
    if observed[key] then return end
    observed[key]=true
    local text
    if s.phase=='active' then text='当前目标 · '..names[id]
    elseif s.phase=='success' then text='目标完成 · '..names[id]
    elseif s.phase=='timeout' then text='目标未完成 · '..short[id]..'超时'
    elseif s.ended then text=names[id]..'已结束' end
    paint(id,s,text)
    if s.ended then
        local q={}
        for k,v in pairs(s) do q[k]=v end
        q.tick=s.ended+60;paint(id,q,text)
        q.tick=s.ended+61;paint(id,q,nil)
    end
end
local constructors={{'mifa_seal','EV_002'},{'mifa_nightspores','EV_001'},{'mifa_fire_rite','EV_004'}}
local temporary={}
local originals={}
for _,entry in ipairs(constructors) do
    local module,id=require(entry[1]),entry[2]
    local factory=module.new
    originals[id]=factory
    module.new=function(ctx,c,...)
        temporary[id]={ctx=ctx,combat=c}
        local system=factory(ctx,c,...)
        for _,method in ipairs({'before_combat','after_combat','on_death','clear','reset'}) do
            local original=system[method]
            if original then
                system[method]=function(...)
                    local result=table.pack(original(...))
                    observe(id,system.state())
                    return table.unpack(result,1,result.n)
                end
            end
        end
        return system
    end
end
local suites={{'test_seal_release_offline','EV_002'},{'test_field_event_rewards_offline','EV_001'},{'test_fire_rite_offline','EV_004'}}
for _,entry in ipairs(suites) do
    local suite,id=entry[1],entry[2]
    dofile('playtest_assets/'..suite..'.lua')
    local ctx,c=temporary[id].ctx,temporary[id].combat
    -- The archived spore fixture advances its round after release; re-enter with the existing living units.
    for seat=1,4 do
        local hero=c.hero(seat)
        if hero then hero.round=ctx.round() end
    end
    local timer,paused=ctx.tick,ctx.choice_paused
    ctx.choice_paused=function() return false end
    local now=id=='EV_002' and 601 or id=='EV_001' and ctx.expedition.spores_start or ctx.expedition.rite_start
    ctx.tick=function()return now end
    for _,outcome in ipairs({'timeout','cancelled'}) do
        local sys=originals[id](ctx,c,id=='EV_002' and true or nil)
        if id=='EV_002' then sys.test_window(now,now+4) else sys.start_round(2) end
        observe(id,sys.state())
        sys.before_combat()
        assert(sys.state().phase=='active',id..' open '..sys.state().phase)
        observe(id,sys.state())
        if outcome=='cancelled' then sys.clear('cancelled')
        else now=sys.state().deadline+1;sys.after_combat() end
        local state=sys.state()
        assert(state.phase==outcome or outcome=='cancelled' and state.phase=='cleared',id..' '..outcome..' '..state.phase)
        observe(id,state)
        sys.reset('reset')
        observe(id,sys.state())
        now=id=='EV_002' and 601 or id=='EV_001' and ctx.expedition.spores_start or ctx.expedition.rite_start
    end
    ctx.tick,ctx.choice_paused=timer,paused
    assert(observed[id..':success'] and observed[id..':timeout'] and observed[id..':active'])
end
assert(live.EV_001 or live.EV_004,'no live counter change within one second')
print(('PASS three actual objective systems, %d snapshot stages tested both initially and on reopen.'):format(dense))

