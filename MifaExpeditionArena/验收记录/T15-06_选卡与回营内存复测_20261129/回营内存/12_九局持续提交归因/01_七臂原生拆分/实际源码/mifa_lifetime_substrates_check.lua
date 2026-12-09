-- Compare native ordinary-enemy turnover and the production XP ground-drop path in an idle camp.
local Probe = {}
local schedule = {
    {'idle', 'units', 'deaths', 'twice', 'drops', 'both', 'paint'},
    {'paint', 'both', 'drops', 'twice', 'deaths', 'units', 'idle'},
    {'drops', 'idle', 'paint', 'units', 'both', 'twice', 'deaths'},
    {'deaths', 'twice', 'both', 'units', 'paint', 'idle', 'drops'},
}
local function clock()
    return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp()))))
end

function Probe.start(ctx)
    require('mifa_native_scenario').start(ctx, 'LIFETIME', 910, function(wait, await, check)
        await(function() return ctx.training.state(1).can_start end, 240, 'camp account')
        local hero = assert(ctx.hero(1))
        local owner = y3.player.get_by_id(31)
        local base = y3.object.unit[require('mifa_enemy_templates').base]
        local templates = {}
        for _,model in ipairs({203042,101479}) do
            templates[model] = base:new(nil,{model=model,destroy_after_die=false,poolable=false}).key
        end
        local center = hero:get_point()
        local seats = {}
        for i=1,12 do
            local angle = i*math.pi/6
            local x,y = center:get_x()+470*math.cos(angle),center:get_y()+470*math.sin(angle)
            local model = i%6==0 and 101479 or 203042
            seats[i] = {x=x,y=y,point=ctx.point(x,y),model=model,kind=model==101479 and 'EN_005' or 'EN_001'}
        end
        -- Set up the same HUD once before all arms. A drop synchronously cleared in the
        -- listeners fixture never reaches paint_drop. The paint arm explicitly retains it.
        ctx.growth_view.update(ctx.growth.state())
        local function inspect()
            local state
            y3.player.with_local(function() state=ctx.growth_view.inspect() end)
            return assert(state)
        end
        local function window(block,arm,stage)
            assert(ctx.training.phase()=='prepare' and #ctx.growth.orbs()==0 and ctx.growth.state().total==0)
            collectgarbage('collect')
            local label=('block=%d arm=%s stage=%s'):format(block,arm,stage)
            local t=clock()
            ctx.record('LIFETIME_WINDOW',label..' counter_ns='..t)
            ctx.record('LISTENER_REGION_BEGIN',label..' counter_ns='..t)
            repeat wait(1) until clock()-t>=2000000000
            ctx.record('LISTENER_REGION_END',label..' counter_ns='..clock())
            repeat wait(1) until clock()-t>=7000000000
            ctx.record('LIFETIME_WINDOW_END',label..' counter_ns='..clock())
        end
        local function block_run(block,arm,waves,measured)
            local native = arm=='units' or arm=='deaths' or arm=='both' or arm=='twice'
            local kill = arm=='deaths' or arm=='both' or arm=='twice'
            local drop = arm=='drops' or arm=='both' or arm=='paint'
            local bodies,triggers,lives = {},{},{}
            local created,removed,deaths,revived,emitted,cleared,painted,regen_sets = 0,0,0,0,0,0,0,0
            if measured then window(block,arm,'before') end
            local start=clock()
            for wave=1,waves do
                for i,s in ipairs(seats) do
                    local unit=bodies[i]
                    if native then
                        if not unit then
                            unit=assert(y3.unit.create_unit(owner,templates[s.model],s.point,0))
                            bodies[i]=unit
                            unit:add_state('禁止普攻')
                            unit:add_state('禁止施法')
                            unit:set_alert_range(0)
                            unit:set_reward_exp(0)
                            local index=i
                            triggers[i]=unit:event('单位-死亡',function()
                                local life=assert(lives[index])
                                assert(not life.death_recorded,'duplicate native death')
                                life.death_recorded=true
                                deaths=deaths+1
                            end)
                            created=created+1
                        elseif kill then
                            unit:reborn(s.point)
                            revived=revived+1
                        end
                        unit:set_animation_speed(1)
                        if arm=='twice' then
                            unit:set_attr('生命恢复',0)
                            unit:set_attr('百分比生命恢复',0)
                            regen_sets=regen_sets+2
                        end
                        unit:set_attr('最大生命',30)
                        unit:set_attr('生命恢复',0)
                        unit:set_attr('百分比生命恢复',0)
                        regen_sets=regen_sets+2
                        unit:set_hp(30)
                        assert(unit:get_attr('生命恢复')==0 and unit:get_attr('百分比生命恢复')==0 and unit:get_hp()==30)
                        assert(unit:is_exist() and unit:is_alive() and unit:get_model()==s.model)
                    end
                    lives[i]={id=400000+(block+20)*192+(wave-1)*12+i,round=ctx.round(),
                              life=1,unit=unit,kind=s.kind,team='enemy',death_recorded=false}
                end
                wait(3)
                for i,s in ipairs(seats) do
                    if native then
                        if kill then bodies[i]:kill_by(hero) end
                        bodies[i]:set_animation_speed((s.model==203042 and 1.199 or 2)/.95)
                    end
                end
                wait(20)
                if drop then
                    for i,s in ipairs(seats) do
                        local life=lives[i]
                        if kill then
                            assert(life.death_recorded and not bodies[i]:is_alive())
                        else
                            -- Drop-only inputs model the same eligible death IDs and positions,
                            -- with no native unit created or killed in this arm.
                            life.death_recorded=true
                        end
                        local orb=assert(ctx.growth.on_enemy_death(life,s.x,s.y))
                        assert(orb.id==life.xp_orb_id and orb.amount==(s.model==203042 and 4 or 6))
                        local duplicate,why=ctx.growth.on_enemy_death(life,s.x,s.y)
                        assert(not duplicate and why=='already_dropped')
                        emitted=emitted+1
                    end
                end
                local ground=inspect()
                assert(ground.orb_count==(drop and 12 or 0) and ground.visible_orbs==0 and ground.feedback_count==0)
                if arm=='paint' then
                    ctx.growth_view.step(2*wave)
                    local showing=inspect()
                    assert(showing.orb_count==12 and showing.visible_orbs>0)
                    painted=painted+showing.visible_orbs
                end
                if drop and arm~='paint' then cleared=cleared+ctx.growth.clear_drops('substrate_probe') end
                wait(2)
                if arm=='paint' then cleared=cleared+ctx.growth.clear_drops('substrate_probe') end
                local empty=inspect()
                assert(empty.orb_count==0 and empty.visible_orbs==0 and empty.feedback_count==0)
                assert(#ctx.growth.orbs()==0 and ctx.growth.state().total==0)
            end
            for i,unit in ipairs(bodies) do
                triggers[i]:remove()
                unit:remove()
                assert(not unit:is_exist())
                removed=removed+1
            end
            local n=12*waves
            assert(created==(native and 12 or 0) and removed==created)
            assert(deaths==(kill and n or 0) and revived==(kill and n-12 or 0))
            assert(emitted==(drop and n or 0) and cleared==emitted)
            ctx.record('SUBSTRATE_BLOCK',('block=%d arm=%s waves=%d made=%d removed=%d deaths=%d revived=%d drop_receipts=%d cleared=%d visible_readbacks=%d regen_sets=%d xp=%d start_ns=%d end_ns=%d')
                :format(block,arm,waves,created,removed,deaths,revived,emitted,cleared,painted,regen_sets,ctx.growth.state().total,start,clock()))
            bodies,triggers,lives=nil,nil,nil
            if measured then window(block,arm,'after') end
        end
        for n,arm in ipairs(schedule[1]) do block_run(-n,arm,1,false) end
        local block=0
        for _,order in ipairs(schedule) do
            for _,arm in ipairs(order) do
                block=block+1
                block_run(block,arm,8,true)
            end
        end
        local account=ctx.account.snapshot(1).profile
        check('same_camp_without_save',ctx.training.phase()=='prepare' and account.balance==0 and account.revision==0)
        check('all_crossovers_measured',block==28 and #ctx.growth.orbs()==0 and ctx.growth.state().total==0)
    end)
end

return Probe

