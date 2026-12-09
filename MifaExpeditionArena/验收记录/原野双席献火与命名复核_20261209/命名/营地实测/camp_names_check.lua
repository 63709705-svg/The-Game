-- Exercise the ordinary native camp buttons. The fixture supplies one already completed task.
local Check={}
function Check.start(ctx)
    local function menu() return ctx.round_view.inspect().meta or {} end
    local function snap(mark)
        y3.player.with_local(function(p)
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('campnames_%s_%s'):format(ctx.run,mark),1280,720)
        end)
    end
    require('mifa_native_scenario').start(ctx,'CAMPNAMES',90,function(wait,await,check,owners)
        y3.player.with_local(function(p) y3.ui.set_screen_resolution(p,1280,720) end)
        await(function()return menu().visible and menu().quest_progress==1 end,400,'native_profile')
        if menu().tab=='roles' then
            owners('choose_role',function()return ctx.round_view.test_native_click('CH_001') end)
        end
        await(function()return menu().tab=='prepare' end,120,'first_camp')
        wait(12)
        local start=menu()
        check('loaded_existing',start.hunt_unlocked and start.quest_progress==1 and start.balance==40,
            ('progress=%d unlocked=1 balance=%d revision=%d'):format(start.quest_progress,start.balance,start.revision))
        snap('prepare')
        wait(8)
        owners('open_tasks',function()return ctx.round_view.test_native_click('tasks') end)
        await(function()return menu().tab=='tasks' end,80,'task_page')
        wait(12)
        local task=menu()
        check('task_state',task.heading=='破除封像' and task.first=='委托进度　1 / 1' and
            task.hunt_unlocked and task.quest_progress==1 and task.revision==start.revision and task.balance==40,
            ('heading=%s first=%s progress=%d balance=%d revision=%d'):format(task.heading,task.first,task.quest_progress,task.balance,task.revision))
        snap('tasks')
        wait(8)
        owners('back_to_camp',function()return ctx.round_view.test_native_click('prepare') end)
        await(function()return menu().tab=='prepare' end,80,'back')
        wait(12)
        local done=menu()
        check('back_state',done.quest_progress==1 and done.hunt_unlocked and done.balance==40 and done.revision==start.revision,
            ('tab=%s progress=%d unlocked=1 balance=%d revision=%d'):format(done.tab,done.quest_progress,done.balance,done.revision))
        snap('back')
        wait(8)
    end)
end
return Check
