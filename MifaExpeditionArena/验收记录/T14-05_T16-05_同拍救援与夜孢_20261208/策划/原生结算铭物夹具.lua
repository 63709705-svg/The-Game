-- Isolated verification fixture for the existing -CheckRefinePair route.
-- Install only in the staged copy. The three product modules come from the final build.
local Check={}
function Check.start(ctx)
    local c,g=ctx.combat,ctx.growth
    local suite=arg.lua_mifa_chest_check
    require('mifa_native_scenario').start(ctx,suite:upper(),300,function(wait,await,check,owners)
        local room=require('mifa_native_relic_expedition')(ctx,wait,await,owners,'BOOK_TEST',{})
        room.start(1)
        local take={{'RL_004','RL_005'},{'RL_005','RL_008'},{'RL_008','RL_014'},{'RL_015','RL_004'}}
        for i,ids in ipairs(take) do room.open('chest'..i,ids) end
        room.park()
        local foe=room.spawn()
        room.place(foe,0,-80)
        for id=1,ctx.expected_players do
            local h=c.hero(id);room.place(h,0,0)
            for _=1,30 do if not c.alive(h) then break end;c.melee(foe,h,2000,220) end
            assert(not c.alive(h))
        end
        await(function()return ctx.training.phase()=='result' and ctx.training.state(1).can_return end,230,'normal result')
        wait(10)
        local function button(seat,x,y)
            local viewer=y3.player(seat)
            local root=y3.ui.get_ui(viewer,'GameHUD')
            local w,h=y3.ui.get_window_width(),y3.ui.get_window_height()
            local scale=h/GameAPI.get_ui_resolution_y()
            local px,py=w/2+x*scale,h/2+y*scale
            local candidates={}
            for _,n in ipairs(root:get_childs()) do
                if n:is_visible() and math.abs(n:get_absolute_x()-px)<2 and math.abs(n:get_absolute_y()-py)<2 and #n:get_childs()==2 then
                    candidates[#candidates+1]=n
                end
            end
            if #candidates~=1 then ctx.record('BOOK_PROBE_MISSING',('seat=%d x=%.1f y=%.1f count=%d'):format(seat,px,py,#candidates));return false end
            local b=candidates[1]
            local path=GameAPI.get_ui_comp_path(viewer.handle,b.handle)
            if not path or GameAPI.get_comp_by_absolute_path(viewer.handle,path)~=b.handle then return false end
            GameAPI.trigger_ui_touch_event_by_path(path,0)
            ctx.record('BOOK_PROBE',('seat=%d control=%d,%d path=%s'):format(seat,x,y,path));return true
        end
        local function touch(tag,wanted,x,y)
            owners(tag,function(id)return not wanted(id) or button(id,x,y) end)
            wait(8);room.capture(tag)
        end
        for id=1,ctx.expected_players do
            local s=ctx.training.state(id)
            check('snap_p'..id,#s.result_relics.ids==4,'ids='..table.concat(s.result_relics.ids,','))
        end
        room.capture('closed')
        touch('open_p1',function(id)return id==1 end,-222,-119)
        touch('open_p2',function(id)return id==2 end,-222,-119)
        touch('next_p1',function(id)return id==1 end,151,-368)
        touch('next_p2',function(id)return id==2 end,151,-368)
        touch('back_p1',function(id)return id==1 end,-151,-368)
        touch('collapse_p1',function(id)return id==1 end,-222,-119)
        owners('return',function(id)return id~=1 or ctx.round_view.test_native_click('return') end)
        await(function()return ctx.training.phase()=='prepare' end,90,'ordinary return')
        for id=1,ctx.expected_players do check('cleared_p'..id,ctx.training.state(id).result_relics==nil) end
        room.capture('camp')
    end)
    return function()end
end
return Check
