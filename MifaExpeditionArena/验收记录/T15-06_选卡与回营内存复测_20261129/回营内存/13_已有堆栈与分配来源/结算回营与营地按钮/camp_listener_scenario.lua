local Scenario={}
local probe=require 'camp_listener_native'
function Scenario.start(ctx)
    probe.record=ctx.record
    require('mifa_native_scenario').start(ctx,'RESOURCE',110,function(wait,await,check,owners)
        local function state() return ctx.training.state(1) end
        local function profile() return ctx.account.snapshot(1).profile end
        local function visible_camp()
            local meta=ctx.round_view.inspect().meta
            return state().can_start and meta and meta.visible
        end
        local function report(stage)
            local live,ids=probe.live()
            local qpc=assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp()))))
            ctx.record('CAMP_BINDINGS',('stage=%s counter_ns=%d bound=%d live=%d deliveries=%d ids=%s lua_kib=%.3f')
                :format(stage,qpc,probe.bindings,live,probe.deliveries,ids,collectgarbage('count')))
        end
        local function click(action)
            owners('click_'..action,function() return ctx.round_view.test_native_click(action) end)
        end
        await(visible_camp,190,'initial camp')
        wait(14)
        report('initial')
        check('initial_bindings',probe.bindings==7 and profile().balance==0)
        click('research')
        check('initial_research',ctx.round_view.inspect().meta.tab=='research')
        click('prepare')
        click('start')
        await(function() return state().phase=='battle' and ctx.tick()>=14 end,160,'natural combat clock')
        local hero=assert(ctx.combat.hero(1))
        local pos=hero.unit:get_point()
        local mob
        for _,xy in ipairs({{pos:get_x()+80,pos:get_y()},{720,0},{500,-380},{-440,190},{100,-600}}) do
            mob=ctx.enemies.spawn(xy[1],xy[2],{kind='EN_001',fixture=true,stationary=true,hp=100})
            if mob then break end
        end
        assert(mob,'missing navigable fixture point')
        mob.unit:set_point(ctx.point(pos:get_x()+80,pos:get_y()),false)
        assert(ctx.combat.melee(mob,hero,200,260),'production melee rejected')
        await(function() return state().phase=='result' and state().save_status=='saved' end,200,'saved defeat')
        check('native_settlement',state().result.outcome=='loss' and profile().balance==40 and profile().revision==1)
        report('heap_begin')
        wait(100)
        report('result_snapshot')
        wait(25)
        report('before_return')
        click('return')
        await(visible_camp,180,'actual return')
        wait(14)
        report('returned')
        wait(200)
        report('stable')
        wait(170)
        local before=probe.deliveries
        click('research')
        check('returned_research',ctx.round_view.inspect().meta.tab=='research','invocations='..(probe.deliveries-before))
        click('prepare')
        -- These are repeated local panel activations; there is no new expedition or archive transaction.
        for i=1,8 do
            ctx.round_view.reset()
            await(visible_camp,30,'show retained camp UI')
        end
        report('eight_more_opens')
        before=probe.deliveries
        click('research')
        check('reopened_research',ctx.round_view.inspect().meta.tab=='research','invocations='..(probe.deliveries-before))
        check('unchanged_archive',ctx.round()==2 and profile().balance==40 and profile().revision==1)
        report('finished')
    end)
end
return Scenario
