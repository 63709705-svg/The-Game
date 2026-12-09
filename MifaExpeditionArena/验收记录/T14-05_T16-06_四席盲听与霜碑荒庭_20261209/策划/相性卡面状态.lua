-- Wrap the actual production choice view. The fixture obtains upgrades, opens each modal and submits through Growth.
local Choice=require 'mifa_choice_view'
local create=Choice.new
local visits,other={},0
function Choice.new(ctx)
    local view=create(ctx)
    local step=view.step
    function view.step()
        step()
        local viewer
        y3.player.with_local(function(p)viewer=p:get_id()end)
        local state=ctx.snapshot(viewer)
        local panel=view.inspect()
        if panel.visible and state.kind=='attune' and not state.submitted then
            local expected=state.node==7 and '首次调律，选择相性' or '第二次调律，选择相性'
            assert(panel.subtitle:find(expected,1,true))
            visits[state.node]=(visits[state.node] or 0)+1
            print(('PASS P%d node=%d %s'):format(viewer,state.node,panel.subtitle))
        elseif panel.visible then
            assert(not panel.subtitle:find('选择相性',1,true))
            other=other+1
        end
    end
    return view
end
dofile('验收记录/T14-05_06_整扇与端帽_20261208/选卡文案/选卡状态复核.lua')
assert(visits[7]==2 and visits[14]==2 and other>=12)
print(('PASS %d other open panels, no misplaced attunement label'):format(other))
