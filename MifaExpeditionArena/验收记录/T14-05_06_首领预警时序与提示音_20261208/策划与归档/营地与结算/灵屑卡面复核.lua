-- Read the labels and card preview values written by the production choice view.
local Build=require 'mifa_spell_build'
local Choice=require 'mifa_choice_view'
local widgets,observations={},{}
local Widget={}
local function noop() end
for _,k in ipairs({'set_anchor','set_z_order','set_ui_size','set_font_size','set_text_alignment','set_text_color',
    'set_intercepts_operations','set_widget_relative_scale','set_image','add_local_event','set_button_enable'}) do Widget[k]=noop end
function Widget:create_child()
    local w=setmetatable({visible=true,parent=self},{__index=Widget})
    widgets[#widgets+1]=w
    return w
end
function Widget:set_text(v) self.text=v end
function Widget:set_visible(v) self.visible=v end
function Widget:is_visible()return self.visible end
local player={get_id=function()return 1 end}
y3={player={with_local=function(cb)cb(player)end},ui={get_ui=function() return Widget end,get_window_width=function()return 0 end,get_window_height=function()return 0 end},sync={onSync=noop}}
local state={}
local view=Choice.new{snapshot=function()return state end}
for _,rarity in ipairs({1,4}) do
    local b=Build.new()
    local cards={assert(Build.preview(b,'UG_011',rarity)),assert(Build.preview(b,'UG_012',rarity))}
    -- Parentheses around individual previews above force the ordinary one-return card shape.
    state={active=true,round=rarity,batch_id='level4',reward_id='q'..rarity,kind='level',level=4,revision=1,choices=cards}
    view.step()
    local found={}
    for _,w in ipairs(widgets) do if w.visible and w.text then
        assert(not w.text:find('灵石',1,true) and not w.text:find('金币',1,true) and not w.text:find('铸辉币',1,true))
        found[w.text]=true
    end end
    assert(found['提高灵屑吸取距离'] and found['提高所收灵屑的共享经验'])
    local expected_a,expected_b=rarity==1 and 8 or 24,rarity==1 and 7 or 21
    assert(cards[1].after==expected_a and cards[2].after==expected_b)
    local a=('0 → %d %%'):format(expected_a)
    local x=('0 → %d %%'):format(expected_b)
    assert(found[a] and found[x])
    print(('PASS tier=%d texts=提高灵屑吸取距离 | 提高所收灵屑的共享经验 values=%s | %s'):format(rarity,a,x))
    view.reset()
end
