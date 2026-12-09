-- Exercise the production settlement view, retaining the text, visibility and bindings of its widgets.
local widgets={}
local widget={}
function widget:create_child()
    local child=setmetatable({visible=true},{__index=widget})
    widgets[#widgets+1]=child
    return child
end
function widget:set_text(text) self.text=text end
function widget:set_visible(visible) self.visible=visible end
function widget:is_visible() return self.visible end
function widget:set_absolute_pos(x,y) self.x,self.y=x,y end
function widget:get_absolute_x() return self.x end
function widget:get_absolute_y() return self.y end
local function noop() end
for _,name in ipairs({'set_anchor','set_ui_size','set_font_size','set_text_alignment','set_text_color',
    'set_intercepts_operations','set_widget_relative_scale','add_local_event','set_button_enable'}) do
    widget[name]=noop
end
local root=widget:create_child()
local viewer={get_id=function() return 1 end}
y3={player={with_local=function(fn) fn(viewer) end},sync={onSync=noop},
    ui={get_ui=function() return root end,get_window_width=function() return 1280 end,
        get_window_height=function() return 695 end}}
GameAPI={get_ui_resolution_y=function() return 1080 end}
local match='account.r1'
local state={round=1,match_id=match,limit=9600,ticks=6,expedition=true,host=1,
    result={outcome='loss',reason='all_down',ticks=6,personal_kills=0,level=1,
            account_base=40,account_bonus=0,account_total=40}}
local profile={balance=40,receipt={match_id='other',total=900},last={match_id=match,total=40}}
local view=require('mifa_training_view').new{snapshot=function() return state end,
    meta_snapshot=function() return {profile=profile} end,record=noop}
local function visible_reward_text()
    local visible={}
    for _,w in ipairs(widgets) do
        if w.visible and w.text and w.text:match('^收益') then visible[#visible+1]=w.text end
    end
    return table.concat(visible,' | ')
end
local function check(phase,status,expected)
    state.phase,state.save_status=phase,status
    state.can_retry=status=='failed'
    view.step()
    assert(visible_reward_text()==expected,phase..'/'..status..': '..visible_reward_text())
    view.reset()
    assert(visible_reward_text()=='','hidden view retained a visible reward')
    view.step()
    assert(visible_reward_text()==expected,'reopening changed '..status)
    print(('PASS phase=%s status=%s reopen=1 visible=%s'):format(phase,status,expected))
end
check('confirm','pending','')
check('saving','pending','收益保存中　40 铸辉币待入账')
check('saving','saving','收益保存中　40 铸辉币待入账')
check('result','failed','收益保存未完成，请重试。　40 铸辉币待入账')
check('saving','pending','收益保存中　40 铸辉币待入账')
check('result','saved','收益已保存　+40 铸辉币　余额 40')
profile.last.match_id='another'
check('result','saved','收益已保存　当前余额 40 铸辉币')
check('result','left','')
check('battle','none','')
