-- Run from the game project with the Y3 Lua 5.4 runtime. Only the SDK controls are simulated.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression,Choice=require 'mifa_progression',require 'mifa_choice_view'
local Build=require 'mifa_spell_build'
local f=fixture(false)
local c,w=f.c,f.world
local h={f:hero(1),f:hero(2,1400,0)}
for seat,hero in ipairs(h) do hero.player.get_id=function() return seat end end
h[1].build.reroll_allowance=2
h[2].build.reroll_allowance=1
local g=Progression.new(w,c,{pace='tuned',card_roll=function() return 0 end})
local active_seat=1
local widgets,views={},{}
local Widget={}
local function noop() end
for _,method in ipairs({'set_z_order','set_anchor','set_font_size','set_text_alignment','set_text_color',
    'set_intercepts_operations','set_widget_relative_scale','set_image','set_button_enable','add_local_event'}) do Widget[method]=noop end
function Widget:create_child(kind)
    local child=setmetatable({seat=active_seat,parent=self,visible=true,kind=kind},{__index=Widget})
    widgets[#widgets+1]=child
    return child
end
function Widget:set_text(v) self.text=v end
function Widget:set_ui_size(width,height) self.width,self.height=width,height end
function Widget:set_visible(v) self.visible=v end
function Widget:is_visible() return self.visible end
function Widget:set_absolute_pos(x,y) self.x,self.y=x,y end
function Widget:get_absolute_x() return self.x end
function Widget:get_absolute_y() return self.y end
y3.ui={get_ui=function() return Widget end,get_window_width=function() return 1600 end,get_window_height=function() return 900 end}
y3.player.with_local=function(cb) cb(h[active_seat].player) end
y3.sync={onSync=noop}
GameAPI={get_ui_resolution_y=function() return 900 end}
for i=1,2 do views[i]=Choice.new{snapshot=g.choice_state} end
local n=0
local function inspect(seat,stage,expected,r)
    active_seat=seat
    local view=views[seat]
    view.step()
    local s,p=g.choice_state(seat),view.inspect()
    local labels,titles,timers,redraws={},{},{},{}
    for _,widget in ipairs(widgets) do
        if widget.seat==seat and widget.text and widget.visible and widget.parent.visible~=false then
            local txt=widget.text
            labels[txt]=(labels[txt] or 0)+1
            if txt=='选择本次刻印' or txt=='选择成长方向' or txt=='为术式调律' then titles[#titles+1]=txt end
            if txt:match('^选择剩余') then timers[#timers+1]=txt end
            if txt:match('^重抽') then redraws[#redraws+1]=txt end
            assert(not txt:find('{',1,true) and not txt:find('%d',1,true))
        end
    end
    if expected then
        assert(p.visible and labels[expected]==1 and p.title==expected,stage..' heading '..tostring(p.title))
        assert(#titles==(s.submitted and 0 or 1),stage..' leaked heading')
        assert(#timers==1 and timers[1]==('选择剩余 %d 秒'):format(math.ceil(s.remaining_ticks/Build.hz)),stage..' deadline')
    else
        assert(not p.visible and #titles==0 and #timers==0,stage..' hidden')
    end
    assert(#redraws==(r and 1 or 0) and (not r or redraws[1]==r),stage..' redraw')
    n=n+1
    print(('PASS %02d %-21s P%d batch=%s kind=%s offer=%s tick_left=%d seconds=%d own_rerolls=%s text=%s / %s / %s')
        :format(n,stage,seat,s.batch_id or '-',s.kind or '-',s.offer_kind or '-',s.remaining_ticks,s.seconds,
            tostring(s.rerolls),p.title or '-',timers[1] or '-',redraws[1] or '-'))
end
local function reopen(seat,stage,title,remaining)
    active_seat=seat
    views[seat].reset()
    assert(not views[seat].inspect().visible)
    inspect(seat,stage,title,remaining)
end
local function choose(seat,option)
    local s=g.choice_state(seat)
    assert(g.submit(seat,s.round,s.batch_id,s.reward_id,option or s.choices[1].id,'ui',s.revision))
end
local function finish()
    for seat=1,2 do
        local s=g.choice_state(seat)
        if s.reward_id and not s.submitted then choose(seat) end
    end
    g.control_step()
end
inspect(1,'camp',nil)
local serial=0
while g.state().level<2 do
    serial=serial+1
    local drop=assert(g.on_enemy_death({id=30+serial,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},0,0))
    f.t=f.t+1
    assert(g.try_pickup(drop.id,1))
    for _=1,8 do f.t=f.t+1;g.step() end
end
inspect(1,'normal_open','选择成长方向','重抽 2 次')
inspect(2,'other_allowance','选择成长方向','重抽 1 次')
reopen(1,'reopen_normal','选择成长方向','重抽 2 次')
local first=g.choice_state(1)
for _=1,21 do g.control_step() end
assert(g.choice_state(1).remaining_ticks==first.remaining_ticks-21)
inspect(1,'21_ticks_elapsed','选择成长方向','重抽 2 次')
choose(1)
inspect(1,'waiting','已确认升级')
inspect(2,'other_still_choosing','选择成长方向','重抽 1 次')
finish()
inspect(1,'off_after_level',nil)
-- With all ordinary orb imprints already at cap, P2 is separately eligible only for the generic fallback.
for _,id in ipairs({'AU_007','AU_008'}) do while c.apply_upgrade(h[2],id) do end end
assert(g.on_seal_success{round=f.r,tick=f.t,event='EV_002'})
g.activate_pending()
assert(g.choice_state(1).offer_kind=='imprint' and g.choice_state(2).offer_kind=='generic')
inspect(1,'target_eligible','选择本次刻印')
inspect(2,'target_fallback','选择成长方向')
reopen(1,'reopen_reward','选择本次刻印')
choose(1)
inspect(1,'target_claimed','已领取刻印')
finish()
inspect(1,'off_after_claim',nil)
assert(not g.on_seal_success{round=f.r,tick=f.t,event='EV_002'})
g.activate_pending()
inspect(1,'duplicate_target',nil)
for _,node in ipairs({7,14}) do
    local before=Build.spell_level(h[1].build,'SP_003')
    while Build.spell_level(h[1].build,'SP_003')<node do assert(c.apply_upgrade(h[1],'SP_003')) end
    assert(g.on_spell_level(1,'SP_003',before,node))
    g.activate_pending()
    assert(g.choice_state(1).node==node and g.choice_state(1).spell_id=='SP_003')
    inspect(1,'attune_'..node,'为术式调律')
    inspect(2,'other_not_eligible',nil)
    reopen(1,'reopen_attune_'..node,'为术式调律')
    choose(1)
    g.control_step()
    inspect(1,'off_after_attune',nil)
end
while g.state().level<4 do
    if g.paused() then
        finish()
    else
        serial=serial+1
        local orb=assert(g.on_enemy_death({id=30+serial,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},0,0))
        f.t=f.t+1
        assert(g.try_pickup(orb.id,1))
        for _=1,8 do f.t=f.t+1;g.step() end
    end
end
for _,left in ipairs({1,0}) do
    local s=g.choice_state(1)
    assert(g.reroll(1,s.round,s.batch_id,s.reward_id,s.revision))
    local message=left==1 and '重抽 1 次' or '重抽次数不足'
    inspect(1,'reroll_'..left,'选择成长方向',message)
    reopen(1,'reopen_balance_'..left,'选择成长方向',message)
    inspect(2,'other_after_reroll','选择成长方向','重抽 1 次')
end
local exhausted=g.choice_state(1)
local ok,why=g.reroll(1,exhausted.round,exhausted.batch_id,exhausted.reward_id,exhausted.revision)
assert(not ok and why=='insufficient')
inspect(1,'reroll_rejected','选择成长方向','重抽次数不足')
print(('PASS %d display samples; actual texts read from visible production-rendered controls'):format(n))

