-- Isolated native listener crossover. Every wave creates and clears real progression drops.
local Probe={}
local function clock() return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp())))) end

function Probe.start(ctx)
    require('mifa_native_scenario').start(ctx,'LIFETIME',680,function(wait,await,check)
        await(function() return ctx.training.state(1).can_start end,240,'camp account not ready')
        local hero=assert(ctx.hero(1))
        local owner=y3.player.get_by_id(31)
        local base=y3.object.unit[require('mifa_enemy_templates').base]
        local keys={}
        for _,model in ipairs({203042,101479}) do
            keys[model]=base:new(nil,{model=model,destroy_after_die=false,poolable=false}).key
        end
        local center=hero:get_point()
        local seats={}
        for index=1,12 do
            local angle=index*math.pi/6
            local model=index%6==0 and 101479 or 203042
            local x,y=center:get_x()+470*math.cos(angle),center:get_y()+470*math.sin(angle)
            seats[index]={point=ctx.point(x,y),x=x,y=y,model=model,kind=model==203042 and 'EN_001' or 'EN_005'}
        end
        local function hold(block,arm,stage)
            assert(ctx.training.phase()=='prepare' and #ctx.growth.orbs()==0 and ctx.growth.state().total==0)
            collectgarbage('collect')
            local id=('block=%d arm=%s stage=%s'):format(block,arm,stage)
            local t=clock()
            ctx.record('LIFETIME_WINDOW',id..' counter_ns='..t)
            repeat wait(1) until clock()-t>=6500000000
            ctx.record('LIFETIME_WINDOW_END',id..' counter_ns='..clock())
        end
        local function regional_guard(block,arm,stage)
            if block<=0 then return end
            local id=('block=%d arm=%s stage=%s'):format(block,arm,stage)
            local begin=clock()
            ctx.record('LISTENER_REGION_BEGIN',id..' counter_ns='..begin)
            repeat wait(1) until clock()-begin>=2000000000
            ctx.record('LISTENER_REGION_END',id..' counter_ns='..clock())
        end
        local function run(block,arm,waves)
            local units,current,fixed={},{},{}
            local weak_lives=setmetatable({},{__mode='k'})
            local weak_hosts=setmetatable({},{__mode='k'})
            local weak_triggers=setmetatable({},{__mode='k'})
            local host_entries,max_host,valid_triggers,removed_triggers=0,0,0,0
            local binds,unbinds,deaths,drops,cleared,revived=0,0,0,0,0,0
            local function death(life)
                assert(not life.death_recorded,'duplicate or stale native listener')
                life.death_recorded=true
                deaths=deaths+1
            end
            hold(block,arm,'before')
            regional_guard(block,arm,'before')
            for wave=1,waves do
                for i,seat in ipairs(seats) do
                    local unit=units[i]
                    if unit then
                        unit:reborn(seat.point)
                        revived=revived+1
                    else
                        unit=assert(y3.unit.create_unit(owner,keys[seat.model],seat.point,0))
                        units[i]=unit
                        weak_hosts[unit]=true
                        unit:add_state('禁止普攻')
                        unit:add_state('禁止施法')
                        unit:set_alert_range(0)
                        unit:set_reward_exp(0)
                    end
                    unit:set_animation_speed(1)
                    unit:set_attr('最大生命',30)
                    unit:set_hp(30)
                    assert(unit:is_exist() and unit:is_alive() and unit:get_model()==seat.model)
                    -- Offsets are multiples of 192 to preserve the progression system's
                    -- modulo-16 and modulo-3 shard scatter while giving every life a distinct ID.
                    local life={id=100000+(block+3)*192+(wave-1)*12+i,round=ctx.round(),life=1,
                        kind=seat.kind,team='enemy',unit=unit}
                    weak_lives[life]=true
                    current[i]=life
                    if arm=='rebind' then
                        life.listener=unit:event('单位-死亡',function() death(life) end)
                        weak_triggers[life.listener]=true
                        binds=binds+1
                    elseif not fixed[i] then
                        local slot=i
                        fixed[i]=unit:event('单位-死亡',function() death(assert(current[slot])) end)
                        weak_triggers[fixed[i]]=true
                        binds=binds+1
                    end
                end
                if wave==waves then
                    local unique={}
                    for _,unit in ipairs(units) do
                        local host=assert(rawget(unit,'_gccontainer'),'unit had no SDK GC host')
                        local objects=assert(rawget(host,'objects'),'unit GC host had no objects')
                        host_entries=host_entries+#objects
                        max_host=math.max(max_host,#objects)
                        for _,entry in ipairs(objects) do unique[entry]=true end
                    end
                    for entry in pairs(unique) do
                        if IsValid(entry) then valid_triggers=valid_triggers+1 else removed_triggers=removed_triggers+1 end
                    end
                end
                wait(3)
                for i,unit in ipairs(units) do
                    unit:kill_by(hero)
                    unit:set_animation_speed((seats[i].model==203042 and 1.199 or 2)/.95)
                end
                wait(20)
                for i,life in ipairs(current) do
                    assert(life.death_recorded and not life.unit:is_alive())
                    local seat=seats[i]
                    local orb=assert(ctx.growth.on_enemy_death(life,seat.x,seat.y))
                    assert(orb.id==life.xp_orb_id and orb.amount==(seat.kind=='EN_001' and 4 or 6))
                    local dupe,why=ctx.growth.on_enemy_death(life,seat.x,seat.y)
                    assert(not dupe and why=='already_dropped')
                    drops=drops+1
                    if life.listener then life.listener:remove();unbinds=unbinds+1 end
                end
                current={}
                assert(#ctx.growth.orbs()==12 and ctx.growth.clear_drops('listener_probe')==12)
                cleared=cleared+12
                if wave==waves then
                    for i,unit in ipairs(units) do
                        if fixed[i] then fixed[i]:remove();unbinds=unbinds+1 end
                        unit:remove()
                    end
                end
                wait(2)
            end
            for _,unit in ipairs(units) do assert(not unit:is_exist()) end
            units,current,fixed={},{},{}
            collectgarbage('collect')
            local function weak_count(references)
                local n=0
                for _ in pairs(references) do n=n+1 end
                return n
            end
            local after_gc,hosts_after_gc,triggers_after_gc=weak_count(weak_lives),weak_count(weak_hosts),weak_count(weak_triggers)
            local n=waves*12
            assert(deaths==n and drops==n and cleared==n and revived==n-12 and binds==unbinds and
                binds==(arm=='rebind' and n or 12))
            ctx.record('LISTENER_BLOCK',('block=%d arm=%s made=12 removed=12 revived=%d deaths=%d drops=%d cleared=%d binds=%d unbinds=%d host_entries=%d max_host=%d unique_valid=%d unique_removed=%d weak_lives_after_gc=%d weak_hosts_after_gc=%d weak_triggers_after_gc=%d')
                :format(block,arm,revived,deaths,drops,cleared,binds,unbinds,host_entries,max_host,valid_triggers,removed_triggers,after_gc,hosts_after_gc,triggers_after_gc))
            hold(block,arm,'after')
            regional_guard(block,arm,'after')
        end
        run(-2,'rebind',2)
        run(-1,'stable',2)
        -- Four adjacent pairs balance the order, two pairs in each direction.
        for i,arm in ipairs({'rebind','stable','stable','rebind','stable','rebind','rebind','stable'}) do
            run(i,arm,16)
        end
        check('same_native_deaths_and_real_drops',true,'blocks=8 lives_per_arm=768')
    end)
end
return Probe
