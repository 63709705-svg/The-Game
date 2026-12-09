local Build=require 'mifa_spell_build'
local function equal(actual,expected)
    assert(math.abs(actual-expected)<1e-8*math.max(1,math.abs(expected)),('%.9f expected %.9f'):format(actual,expected))
end
local seen={}
for _,spell in ipairs(Build.spells) do
    local state=Build.new(0,true)
    assert(not seen[spell]); seen[spell]=true
    if spell~='SP_003' then assert(Build.apply(state,spell)) end
    local base=Build.stats(state,spell)
    assert(base.damage>0 and base.radius>0 and base.frequency>0)
    for level=1,14 do
        local stats=Build.stats(state,spell)
        equal(stats.damage,base.damage*(1+.1*(level-1)))
        assert(stats.spell_level==level)
        if level==7 then
            assert(Build.preview_attune(state,spell,7,'EL_4') and Build.attune(state,spell,7,'EL_1'))
        elseif level==14 then
            assert(not Build.preview(state,spell) and not Build.apply(state,spell))
            assert(not Build.preview_attune(state,spell,14,'EL_1') and Build.attune(state,spell,14,'EL_4'))
            assert(Build.stats(state,spell).reaction=='RX_04')
        end
        if level<14 then
            local before=assert(Build.preview(state,spell))
            assert(before.before==level and before.after==level+1 and Build.apply(state,spell))
        end
    end
    for rank=1,2 do
        for _,option in ipairs(Build.order) do assert(Build.apply(state,option)) end
        local stats=Build.stats(state,spell)
        equal(stats.damage,base.damage*2.3*(1+.1*rank))
        equal(stats.radius,base.radius*(1+.12*rank))
        equal(stats.frequency,base.frequency*(1+.09*rank))
    end
end
assert(#Build.spells==25 and #Build.order==3)
print('PASS 25 spell builds at all 14 ranks, two attunement nodes, 3 generic cards at ranks 1 and 2 for every spell')

local imprints={
    {'AU_007','SP_003',1},{'AU_008','SP_003',6},{'AU_009','SP_003',1},
    {'AU_002','SP_001',6},{'AU_003','SP_001',1},{'AU_062','SP_001',1},
    {'AU_013','SP_006',6},{'AU_014','SP_006',1},{'AU_020','SP_008',6},{'AU_021','SP_008',1},{'AU_022','SP_010',6},{'AU_072','SP_005',1},{'AU_076','SP_009',1},
    {'AU_077','SP_009',1},{'AU_067','SP_014',6},{'AU_044','SP_018',1},
    {'AU_005','SP_002',4},{'AU_011','SP_004',3}}
for _,test in ipairs(imprints) do
    local id,spell,cap=table.unpack(test)
    local state=Build.new(0,true,spell=='SP_018' and 'CH_001' or 'CH_002')
    assert(not Build.preview(state,id) and Build.apply(state,spell))
    for rank=1,cap do
        local c=assert(Build.preview(state,id))
        assert(c.category=='imprint' and c.spell_id==spell and c.after_rank==rank and c.after>c.before)
        equal(c.before,Build.stats(state,spell)[c.stat])
        assert(Build.apply(state,id))
        equal(c.after,Build.stats(state,spell)[c.stat])
    end
    assert(not Build.apply(state,id))
end
print(('PASS all %d implemented imprints require their parent, change the previewed property, and stop at their cap'):format(#imprints))

-- Run the production card renderer against local UI controls retaining the actual set_text calls.
local noop=function() end
local widgets={}
local Widget={}
function Widget:create_child()
    local child=setmetatable({visible=true},{__index=Widget})
    widgets[#widgets+1]=child
    return child
end
function Widget:set_text(value) self.text=value end
function Widget:set_visible(value) self.visible=value end
function Widget:is_visible() return self.visible end
function Widget:remove() self.visible=false end
for _,method in ipairs({'set_z_order','set_anchor','set_ui_size','set_font_size','set_text_alignment','set_text_color',
    'set_intercepts_operations','set_widget_relative_scale','set_button_enable','add_local_event','set_image'}) do
    Widget[method]=noop
end
local roles={'CH_001','CH_002'}
local expected={{'队伍 2 级 · 通用卡数值以逐影珠为例','10 → 11 点','50 → 54.8 厘米','1 → 1.09 发/秒'},
    {'队伍 2 级 · 通用卡数值以炽灯域为例','51 → 56.1 点','296.59 → 323.35 厘米','1.8 → 1.96 发/秒'}}
local seat=1
local viewer={get_id=function() return seat end}
y3={sync={onSync=noop},player={with_local=function(cb) cb(viewer) end},
    ui={get_ui=function() return Widget end,get_window_width=function() return 0 end,get_window_height=function() return 0 end}}
local snapshot={}
local view=require('mifa_choice_view').new{snapshot=function() return snapshot end}
for i,role in ipairs(roles) do
    seat=i
    local build=Build.new(0,true,role)
    snapshot={active=true,round=i,batch_id='level2',reward_id='p'..i,level=2,revision=1,submitted=false,choices={}}
    for _,id in ipairs(Build.order) do snapshot.choices[#snapshot.choices+1]=Build.preview(build,id) end
    view.step()
    for _,label in ipairs(expected[i]) do
        local matches=0
        for _,widget in ipairs(widgets) do
            if widget.visible and widget.text==label then matches=matches+1 end
        end
        assert(matches==1,'wrong card label: '..label)
    end
    print('PASS '..role..' / '..table.concat(expected[i],' / '))
end

local function seal_card(build,id,round,labels,event)
    snapshot={active=true,round=round,batch_id='reward',reward_id='p2-event',event=event or 'EV_002',level=2,kind='event',offer_kind='imprint',
        revision=1,submitted=false,choices={assert(Build.preview(build,id))}}
    view.step()
    for _,label in ipairs(labels) do
        local found=false
        for _,widget in ipairs(widgets) do
            if widget.visible and widget.text==label then found=true;break end
        end
        assert(found,'missing '..id..' label: '..label)
    end
    print((event=='EV_001' and 'PASS spore card / ' or 'PASS seal card / ')..table.concat(labels,' / '))
end
seal_card(Build.new(0,false,'CH_002'),'AU_044',3,{'灯障','炽灯域内有敌时增加护甲','0 → 20 点'})
local orb=Build.new(0,false,'CH_001')
seal_card(orb,'AU_009',4,{'珠猎','优先当前最高血量 · 伤害+35%','10 → 13.5 点'})
local blades=Build.new(0,true,'CH_001')
assert(Build.apply(blades,'SP_002'))
seal_card(blades,'AU_005',5,{'驻锋','站定时巡刃环每层增伤25%','128 → 160 点'})
for rank=1,3 do assert(Build.apply(blades,'AU_005')) end
seal_card(blades,'AU_005',6,{'驻锋','站定时巡刃环每层增伤25%','224 → 256 点'})
assert(Build.apply(orb,'UG_006'))
seal_card(orb,'AU_009',7,{'珠猎','优先当前最高血量 · 伤害+35%','11 → 14.5 点'})
local wings=Build.new(0,true,'CH_001')
assert(Build.apply(wings,'SP_004'))
seal_card(wings,'AU_011',8,{'续翎','每层多追击一个不同敌人','3 → 4 个'})
local first_wing=assert(Build.preview(wings,'AU_011'))
assert(Build.apply(wings,'AU_011') and Build.apply(wings,'AU_011'))
seal_card(wings,'AU_011',9,{'续翎','每层多追击一个不同敌人','5 → 6 个'})
local cardinal=Build.new(0,true,'CH_001')
assert(Build.apply(cardinal,'SP_006'))
seal_card(cardinal,'AU_013',10,{'增契','每层每轮多射一枚契石','4 → 5 枚'})
for rank=1,5 do assert(Build.apply(cardinal,'AU_013')) end
seal_card(cardinal,'AU_013',11,{'增契','每层每轮多射一枚契石','9 → 10 枚'})
local familiar=Build.new(0,true,'CH_001')
assert(Build.apply(familiar,'SP_010'))
seal_card(familiar,'AU_022',12,{'已击破全部封像','添偶','每层每次多召唤一只巡火偶','1 → 2 只'})
for rank=1,5 do assert(Build.apply(familiar,'AU_022')) end
seal_card(familiar,'AU_022',13,{'已拾集全部夜孢','添偶','每层每次多召唤一只巡火偶','6 → 7 只'},'EV_001')
local star=Build.new(0,true,'CH_001')
assert(Build.apply(star,'SP_008'))
seal_card(star,'AU_021',14,{'已击破全部封像','猎辉','优先当前最高血量 · 伤害+35%','201 → 271.35 点'})
assert(Build.apply(star,'UG_006'))
seal_card(star,'AU_021',15,{'已拾集全部夜孢','猎辉','优先当前最高血量 · 伤害+35%','221.1 → 291.45 点'},'EV_001')
local multi_star=Build.new(0,true,'CH_001')
assert(Build.apply(multi_star,'SP_008'))
seal_card(multi_star,'AU_020',16,{'已击破全部封像','群辉','总伤害每层+10%并均分','1 → 2 颗'})
for rank=1,5 do assert(Build.apply(multi_star,'AU_020')) end
seal_card(multi_star,'AU_020',17,{'已拾集全部夜孢','群辉','总伤害每层+10%并均分','6 → 7 颗'},'EV_001')
view.on_award(seat,'AU_009',assert(Build.preview(orb,'AU_009')))
assert(widgets[#widgets].text=='珠猎 · 逐影珠伤害+35%，优先当前最高血量')
view.on_award(seat,'AU_011',first_wing)
assert(widgets[#widgets].text=='已选续翎 · 追击目标上限 4 个')
view.on_award(seat,'AU_013',assert(Build.preview(cardinal,'AU_013')))
assert(widgets[#widgets].text=='已选增契 · 每轮契石数量 10 枚')
view.on_award(seat,'AU_022',assert(Build.preview(familiar,'AU_022')))
assert(widgets[#widgets].text=='已选添偶 · 每次召唤数量 7 只')
view.on_award(seat,'AU_021',assert(Build.preview(star,'AU_021')))
assert(widgets[#widgets].text=='已选猎辉 · 坠辉伤害 291.45 点')
view.on_award(seat,'AU_020',assert(Build.preview(multi_star,'AU_020')))
assert(widgets[#widgets].text=='已选群辉 · 每次落星数量 7 颗')

-- Render the learner's second offer from the real model, then drive the native
-- button callback through the same sender-owned sync message used in a room.
view.reset()
local synced,submitted
y3.sync.onSync=function(_,callback) synced=callback end
y3.sync.send=function(_,payload) synced(payload,viewer) end
function Widget:add_local_event(_,callback) self.click=callback end
local mark=Build.new()
assert(Build.apply(mark,'SP_007'))
snapshot={active=true,round=20,batch_id='r20.level3',reward_id='r20.p2.q2.special',level=3,
    kind='spell_upgrade',offer_kind='spell_upgrade',spell_id='SP_007',revision=2,choices=Build.spell_upgrade_options(mark,'SP_007')}
view=require('mifa_choice_view').new{snapshot=function() return snapshot end,
    submit=function(id,round,batch,reward,option,origin) submitted={id,round,batch,reward,option,origin};return true,'applied' end}
view.step()
local function visible_text(label)
    for _,w in ipairs(widgets) do if w.visible and w.text==label then return true end end
end
for _,label in ipairs({'新术式专属强化','选择一项属性，只强化你刚学会的伏燃印','伤害','施法频率','作用半径',
    '素品 · 基础值 +10%','精制 · 基础值 +17%','20 → 22 点','0.6 → 0.66 次/秒','170 → 198.9 厘米'}) do
    assert(visible_text(label),'missing special card text '..label)
end
for _,w in ipairs(widgets) do if w.visible and w.click then w.click(viewer);break end end
assert(submitted and submitted[1]==seat and submitted[4]==snapshot.reward_id and submitted[5]=='SP_007_DAMAGE' and submitted[6]=='ui')
snapshot.submitted,snapshot.selected=true,submitted[5]
view.step()
assert(visible_text('伏燃印的伤害已提升，等待其他巡灯者。') and not visible_text('选择一项属性，只强化你刚学会的伏燃印'))
view.on_award(seat,submitted[5],snapshot.choices[1])
assert(widgets[#widgets].text=='伏燃印 · 伤害 22 点')
print('PASS personal spell card names, grades, units, before/after values, local native callback to sync, waiting and confirmation text')
