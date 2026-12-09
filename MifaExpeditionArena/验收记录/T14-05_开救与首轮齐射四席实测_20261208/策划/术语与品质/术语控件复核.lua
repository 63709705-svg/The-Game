-- Reuse actual two-player growth and role eligibility. Inspect the controls after the production panel paints.
local Choice=require 'mifa_choice_view'
local original=Choice.new
local actionable,ordinary,reward,waiting=0,0,0,0
local pending={}
function Choice.new(ctx)
    local widgets={}
    local view=original(ctx)
    local step=view.step
    function view.step()
        local player
        y3.player.with_local(function(p) player=p end)
        local root=y3.ui.get_ui(player,'GameHUD')
        local make=root.create_child
        function root:create_child(kind)
            local item=make(self,kind)
            widgets[#widgets+1]=item
            return item
        end
        local ok,reason=pcall(step)
        root.create_child=make
        assert(ok,reason)
        local state=ctx.snapshot(player:get_id())
        local text={}
        for _,item in ipairs(widgets) do
            local node=item
            while node and node.visible~=false do node=node.parent end
            if not node and item.text then text[item.text]=(text[item.text] or 0)+1 end
        end
        local panel=view.inspect()
        if panel.visible and state.kind=='attune' and not state.submitted then
            assert(text['进行调律']==#state.choices and text['为术式调律']==1 and not text['确认调律'])
            assert(panel.subtitle:find('术式 '..state.node..' 级',1,true))
            actionable=actionable+1;pending[state.node]=true
            print(('术语 调律 P%d node=%d buttons=%d title=%s description=%s'):format(player:get_id(),state.node,#state.choices,panel.title,panel.subtitle))
        else assert(not text['进行调律']) end
        if panel.visible and panel.kind=='event' and state.offer_kind=='imprint' then
            assert(panel.title==(state.submitted and '已领取刻印' or '选择本次刻印'));reward=reward+1
        elseif panel.visible and state.offer_kind=='generic' then
            assert(panel.title=='选择成长方向');ordinary=ordinary+1
        end
        if panel.visible and state.submitted then assert(panel.subtitle:find('巡灯者',1,true));waiting=waiting+1 end
    end
    return view
end
dofile('验收记录/T14-05_06_整扇与端帽_20261208/选卡文案/选卡状态复核.lua')
assert(actionable==4 and pending[7] and pending[14] and reward>=2 and ordinary>=1 and waiting>=2)
print(('PASS two seats, 7/14 attune=%d, imprint=%d, non-imprint event=%d, waiting=%d'):format(actionable,reward,ordinary,waiting))

