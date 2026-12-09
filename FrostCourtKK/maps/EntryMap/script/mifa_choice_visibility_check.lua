-- Same frozen world and same real choices. Two of four seats see the cards in each period.
-- Every seat restores the ordinary native controls before its actual button click.
local Check={}
function Check.start(ctx)
    local menus,token,last_stage=0,nil,nil
    require('mifa_native_scenario').start(ctx,'CHOICE_VIS',230,function(wait,await,check,owners)
        owners('prepare',function(id)
            local s=ctx.account.snapshot(id)
            return s and s.status=='ready' and ctx.round_view.inspect().visible and #ctx.roster()==4
                and (id~=1 or ctx.training.state(id).can_start)
        end)
        wait(120)
        owners('start',function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function() return ctx.training.phase()=='battle' end,100,'ordinary expedition did not start')
        local function gate(s,id,elapsed)
            if token~=s.reward_id then token,last_stage=s.reward_id,nil;menus=menus+1 end
            local stage=elapsed//30+1
            if stage<=8 then
                local shown=(id+s.level+stage-1)%2==0
                assert(ctx.choice_view.test_visibility(y3.player.get_by_id(id),stage,shown))
                last_stage=stage
                return false
            end
            assert(last_stage==8,'missed a display period')
            assert(ctx.choice_view.test_visibility(y3.player.get_by_id(id),0,true))
            return elapsed>=241
        end
        local function observed_wait(n)
            for _=1,n do
                ctx.frame_profile.phase(ctx.growth.paused() and 'choice_display_study' or nil)
                wait(1)
            end
        end
        require('mifa_expedition_check').survey(ctx,observed_wait,check,true,{speed=1,choice_gate=gate,
            done=function() return menus==4 and not ctx.growth.paused() end})
        ctx.frame_profile.phase(nil)
        ctx.frame_profile.flush()
        check('four_real_rewards',menus==4 and not ctx.growth.paused())
    end)
    return function(kind,detail)
        if kind=='CHOICE_WORLD' then
            ctx.record('NATURAL_MARK',('counter_ns=%s source_event=CHOICE_WORLD %s')
                :format(tostring(python.debug_ns_timestamp()),detail))
        end
    end
end
return Check
