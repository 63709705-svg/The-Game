-- Render the actual growth view without adding synthetic rewards to the real two-player ledger.
local Capture={}
function Capture.run(ctx,wait,x,y)
    local view=ctx.growth_view
    local before=ctx.growth.state().total
    local gem={id='popup_capture_gem',x=x+165,y=y+8,amount=4}
    local seq=0
    local function popup(amount,collector,dx)
        seq=seq+1
        local shard={id='popup_capture_'..seq,x=x+dx,y=y,amount=amount}
        local born=ctx.tick()
        view.drop(shard)
        view.pickup(shard,collector,ctx.growth.state())
        return {amount=amount,x=shard.x,y=shard.y,born=born}
    end
    local function frame(stage,active)
        y3.player.with_local(function(owner)
            local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
            local scale=height/GameAPI.get_ui_resolution_y()
            local parts={}
            for i,p in ipairs(active) do
                local pt=ctx.point(p.x,p.y)
                local screen=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(pt.handle))
                local px,py=screen:get_x(),screen:get_y()
                local side=px<width-150*scale and 1 or -1
                local age=ctx.tick()-p.born
                parts[i]=('amount%d=%d age%d=%d sx%d=%.3f sy%d=%.3f'):format(i,p.amount,i,age,
                    i,px+side*85*scale,i,py+(26+age*1.2)*scale)
            end
            local shown,gx,gy=view.inspect_orb(gem.id)
            ctx.record('SHARDPAIR_POPUP_FRAME',('stage=%s seat=%d count=%d width=%.1f height=%.1f scale=%.5f gem=%d gx=%.3f gy=%.3f total=%d %s')
                :format(stage,owner:get_id(),#active,width,height,scale,shown and 1 or 0,gx,gy,ctx.growth.state().total,table.concat(parts,' ')))
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('shardpair_%s_p%d_popup_%s'):format(ctx.run,owner:get_id(),stage),1280,720)
        end)
    end
    -- Stop from the actual first pickup, let its text expire, then use the same stable camera in both rooms.
    wait(22)
    local function photographed(stage,active)
        y3.game.set_game_speed(.125)
        wait(3)
        frame(stage,active)
        wait(2)
        y3.game.set_game_speed(1)
    end
    local older=popup(17,1,0)
    photographed('single17',{older})
    wait(22)
    view.drop(gem)
    wait(3)
    photographed('gem',{})
    -- Two different collectors allow both labels to be born on the same simulation tick.
    local left,right=popup(17,1,0),popup(88,2,220)
    photographed('separate',{left,right})
    wait(22)
    older=popup(17,1,0)
    local newer=popup(88,2,0)
    photographed('overlap',{older,newer})
    wait(22)
    newer=popup(88,2,0)
    photographed('single88',{newer})
    wait(22)
    view.remove(gem)
    assert(ctx.growth.state().total==before,'popup_capture_must_not_credit_ledger')
    ctx.record('SHARDPAIR_POPUP_END',('labels=%d photos=5 total=%d'):format(seq,before))
end
return Capture
