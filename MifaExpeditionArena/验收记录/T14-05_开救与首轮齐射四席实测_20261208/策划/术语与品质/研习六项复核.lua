-- Read six successive study pages from the zero-balance camp account in the four-player purchase fixture.
local Menu=require 'mifa_meta_view'
local Account=require 'mifa_account'
local original=Menu.new
local visits=0
function Menu.new(ctx)
    local view=original(ctx)
    local show=view.show
    local occupied=false
    function view.show(player,state)
        local v=show(player,state)
        if visits==0 and not occupied and v and player:get_id()==1 then
            local page=view.inspect()
            if page.visible and page.tab=='research' and page.heading=='锋研' and page.status=='ready' then
                occupied=true
                local ids={'RS_001','RS_002','RS_004','RS_014','RS_018','RS_019'}
                for _,id in ipairs(ids) do
                    page=view.inspect()
                    local study=Account.studies[id]
                    local price=id=='RS_001' and page.next_cost or study.prices[1]
                    local name=id=='RS_001' and '锋研' or study.name
                    assert(page.heading==name and page.balance==0 and not page.buttons.buy.enabled)
                    assert(page.feedback:find(('还差 %d 枚'):format(price),1,true),page.feedback)
                    assert(page.second:find('+',1,true),page.second)
                    print(('研习 %s %s price=%d actual=%s | %s | %s'):format(id,name,price,page.second,page.third,page.feedback))
                    page.buttons.change_study.handle.click(player)
                    visits=visits+1
                end
                assert(view.inspect().heading=='锋研')
                occupied=false
            end
        end
        return v
    end
    return view
end
dofile('playtest_assets/test_health_research_offline.lua')
assert(visits==6)
Menu.new=original
dofile('验收记录/T14-05_06_首领预警时序与提示音_20261208/策划与归档/营地与结算/五键流程复核.lua')
