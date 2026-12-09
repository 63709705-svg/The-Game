-- Compare ordinary enemy deaths with and without allocating a new native unit
-- for each life. This isolated camp fixture never registers gameplay enemies.
local Probe={}
local function clock()
    return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp()))))
end

function Probe.start(ctx)
    require('mifa_native_scenario').start(ctx,'LIFETIME',1100,function(wait,await,check)
        await(function() return ctx.training.state(1).can_start end,240,'camp account not ready')
        local hero=assert(ctx.hero(1))
        local enemy=y3.player.get_by_id(31)
        local base=y3.object.unit[require('mifa_enemy_templates').base]
        local templates={}
        for _,model in ipairs({203042,101479}) do
            templates[model]=base:new(nil,{model=model,destroy_after_die=false,poolable=false}).key
        end
        local seats={}
        local center=hero:get_point()
        for index=1,12 do
            local a=math.pi*2*index/12
            seats[index]={point=ctx.point(center:get_x()+470*math.cos(a),center:get_y()+470*math.sin(a)),
                model=index%6==0 and 101479 or 203042}
        end
        local function hold(block,arm,stage)
            assert(ctx.training.phase()=='prepare' and ctx.account.snapshot(1).profile.balance==0)
            collectgarbage('collect')
            local id=('block=%d arm=%s stage=%s'):format(block,arm,stage)
            local start=clock()
            ctx.record('LIFETIME_WINDOW',id..' counter_ns='..start)
            repeat wait(1) until clock()-start>=6500000000
            ctx.record('LIFETIME_WINDOW_END',id..' counter_ns='..clock())
        end
        local function run(block,arm,waves)
            local kept,made,revived,removed,deaths={},0,0,0,0
            hold(block,arm,'before')
            for wave=1,waves do
                local live={}
                for index,seat in ipairs(seats) do
                    if arm~='idle' then
                        local unit=kept[index]
                        if unit then
                            unit:reborn(seat.point)
                            revived=revived+1
                        else
                            unit=assert(y3.unit.create_unit(enemy,templates[seat.model],seat.point,0))
                            unit:add_state('禁止普攻')
                            unit:add_state('禁止施法')
                            unit:set_alert_range(0)
                            unit:set_reward_exp(0)
                            made=made+1
                        end
                        unit:set_animation_speed(1)
                        unit:set_attr('最大生命',30)
                        unit:set_hp(30)
                        assert(unit:is_exist() and unit:is_alive() and unit:get_hp()==30 and unit:get_model()==seat.model,
                            'birth did not restore a live ordinary template: '..arm..' wave '..wave)
                        local life={unit=unit,received=0}
                        life.listener=unit:event('单位-死亡',function()
                            life.received=life.received+1
                            deaths=deaths+1
                        end)
                        live[index]=life
                    end
                end
                wait(3)
                for i,life in ipairs(live) do
                    life.unit:kill_by(hero)
                    life.unit:set_animation_speed((seats[i].model==203042 and 1.199 or 2)/.95)
                end
                wait(20)
                local retiring={}
                for i,life in ipairs(live) do
                    assert(life.received==1 and not life.unit:is_alive(),'missing or duplicate death')
                    life.listener:remove()
                    if arm=='reborn' and wave<waves then
                        kept[i]=life.unit
                    else
                        kept[i]=nil
                        life.unit:remove()
                        retiring[#retiring+1]=life.unit
                        removed=removed+1
                    end
                end
                wait(2)
                for _,unit in ipairs(retiring) do assert(not unit:is_exist(),'retired unit still exists') end
            end
            ctx.record('LIFETIME_BLOCK',('block=%d arm=%s waves=%d made=%d revived=%d removed=%d deaths=%d')
                :format(block,arm,waves,made,revived,removed,deaths))
            local expected=arm=='idle' and 0 or waves*#seats
            assert(deaths==expected and made+revived==expected and made==removed and next(kept)==nil)
            hold(block,arm,'after')
        end
        run(0,'fresh',2)
        run(0,'reborn',3)
        local orders={{'fresh','reborn','idle'},{'idle','fresh','reborn'},{'reborn','idle','fresh'},
            {'fresh','idle','reborn'},{'reborn','fresh','idle'},{'idle','reborn','fresh'}}
        for group,order in ipairs(orders) do
            for position,arm in ipairs(order) do run((group-1)*3+position,arm,16) end
        end
        check('ordinary_deaths_in_all_blocks',true,'groups=6 blocks=18 lives_per_treatment=1152')
    end)
end

return Probe
