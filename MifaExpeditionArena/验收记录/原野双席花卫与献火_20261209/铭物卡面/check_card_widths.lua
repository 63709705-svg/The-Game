-- Exercise the production relic renderer and record its real game-UI calls.
package.path='maps/EntryMap/script/?.lua;'..package.path
arg=arg or {}
local Widgets, widgets = {}, {}
local noop=function() end
function Widgets:create_child(kind)
    local w=setmetatable({parent=self,kind=kind,visible=true},{__index=Widgets})
    widgets[#widgets+1]=w
    return w
end
function Widgets:set_ui_size(w,h) self.width,self.height=w,h end
function Widgets:set_font_size(s) self.font=s end
function Widgets:set_text(t) self.text=t end
function Widgets:set_visible(v) self.visible=v end
function Widgets:is_visible() return self.visible end
function Widgets:set_absolute_pos(x,y) self.x,self.y=x,y end
for _,name in ipairs({'set_z_order','set_anchor','set_text_alignment','set_text_color','set_intercepts_operations',
    'set_widget_relative_scale','set_button_enable','add_local_event','set_image','remove'}) do Widgets[name]=noop end
local seat={get_id=function()return 1 end}
local width,height=1280,720
y3={sync={onSync=noop},player={with_local=function(f)f(seat)end},
    ui={get_ui=function()return Widgets end,get_window_width=function()return width end,get_window_height=function()return height end}}
GameAPI={get_ui_resolution_y=function()return 1080 end}
local Relics=require 'mifa_relics'
local ids={'RL_004','RL_010','RL_015'}
local s={active=true,round=1,batch_id='r1.chest.a',reward_id='r1.p1.q1',level=1,revision=1,
    kind='relic',offer_kind='relic',chest_source='natural',choices={},members={{seat=1}},seconds=20}
for i,id in ipairs(ids) do s.choices[i]=assert(Relics.preview({},id,1)) end
local baseline=os.getenv('MIFA_RELIC_REFERENCE')
if baseline then package.loaded.mifa_choice_view=assert(loadfile(baseline))() end
local view=require('mifa_choice_view').new{snapshot=function()return s end}
view.step()
local function widget_for(text)
    for _,w in ipairs(widgets) do if w.visible and w.text==text then return w end end
    error('Visible full label missing: '..text)
end
local function em_width(text)
    local width=0
    for _,c in utf8.codes(text) do
        if c==32 then width=width+.4 elseif c<128 then width=width+.66 else width=width+1 end
    end
    return width
end
local function verify_viewport()
view.step()
local previous
for i,id in ipairs(ids) do
    local note=widget_for(Relics.cards[id].note)
    local value=widget_for(s.choices[i].display_value)
    local card=note.parent
    assert(card.kind=='Button' and value.parent==card and card.visible)
    local half=card.width*height/(2*1080)
    local left,right=card.x-half,card.x+half
    assert(left>=0 and right<=width and (not previous or left>previous))
    print(('BOUNDS viewport=%dx%d card=%s left=%.1f right=%.1f'):format(width,height,id,left,right))
    previous=right
    for _,w in ipairs({note,value}) do
        local ink=em_width(w.text)*w.font
        local side=(card.width-ink)/2
        local label_half=w.width*height/(2*1080)
        assert(w.x-label_half>=left and w.x+label_half<=right)
        print(('WIDTH card=%s font=%d text_width=%d ink_estimate=%.1f side_inset=%.1f text=%s')
            :format(id,w.font,w.width,ink,side,w.text))
        assert(w.font>=20 and ink+10<=w.width and side>=26,
            'Card text would be cropped or enter the bright button edge: '..w.text)
    end
end
end
verify_viewport()
width,height=1024,768
verify_viewport()
print('PASS all six complete labels, readable font, side insets and three separate buttons at 1280x720 and 1024x768')
