-- Compare reapplying ordinary-enemy nameplate and tint settings against applying them at first birth.
-- Every wave keeps the same native deaths, event bindings, real shard drops and cleanup.
local Probe={}
local function clock() return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp())))) end

function Probe.start(ctx)
    require('mifa_native_scenario').start(ctx,'LIFETIME',880,function(wait,await,check)
        await(function() return ctx.training.state(1).can_start end,240,'camp account not ready')
        local hero=assert(ctx.hero(1))
        local owner=y3.player.get_by_id(31)
        local base=y3.object.unit[require('mifa_enemy_templates').base]
        local keys={}
        for _,model in ipairs({203042,101479}) do
            local template=base:new(nil,{model=model,destroy_after_die=false,poolable=false})
            keys[model]=template.key
            local data=template.lua_data
            ctx.record('APPEARANCE_TEMPLATE',('model=%d key=%s blood_bar=%s name_show=%s')
                :format(model,tostring(template.key),tostring(data.blood_bar),tostring(data.bar_show_name)))
        end
        local center=hero:get_point()
        local viewer=y3.player.get_by_id(1)
        local encoded={}
        local function name_hex(text)
            text=tostring(text)
            if not encoded[text] then
                encoded[text]=text=='' and '-' or text:gsub('.',function(c) return ('%02x'):format(c:byte()) end)
            end
            return encoded[text]
        end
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
            ctx.record('APPEARANCE_LUA',id..(' heap_KiB=%.3f'):format(collectgarbage('count')))
        end
        local function run(block,arm,waves)
            local units,current,instance_ids={},{},{}
            local binds,unbinds,deaths,drops,cleared,revived=0,0,0,0,0,0
            local writes,name_reads,tint_writes=0,0,0
            local function death(life)
                assert(not life.death_recorded,'duplicate or stale native listener')
                life.death_recorded=true
                deaths=deaths+1
            end
            hold(block,arm,'before')
            for wave=1,waves do
                local wave_receipts={}
                for i,seat in ipairs(seats) do
                    local unit=units[i]
                    if unit then
                        unit:reborn(seat.point)
                        revived=revived+1
                    else
                        unit=assert(y3.unit.create_unit(owner,keys[seat.model],seat.point,0))
                        units[i]=unit
                        unit:add_state('禁止普攻')
                        unit:add_state('禁止施法')
                        unit:set_alert_range(0)
                        unit:set_reward_exp(0)
                    end
                    unit:set_animation_speed(1)
                    unit:set_attr('最大生命',30)
                    unit:set_hp(30)
                    assert(unit:is_exist() and unit:is_alive() and unit:get_model()==seat.model)
                    local name=seat.kind=='EN_001' and '灰壳爬兽' or '蚀液喷兽'
                    local id=unit.handle:api_get_id()
                    assert(id==unit:get_id() and unit:get_key()==keys[seat.model]
                        and (not instance_ids[i] or instance_ids[i]==id),'unit identity changed across rebirth')
                    instance_ids[i]=id
                    local before=name_hex(unit:get_name())
                    if wave==1 or arm=='repeat' then
                        if seat.kind=='EN_001' then
                            y3.game.set_object_color(unit,102,118,138,44)
                            tint_writes=tint_writes+1
                        end
                        unit:set_name(name)
                        unit:set_blood_bar_type(65537)
                        unit:set_name_show_type('单位名')
                        writes=writes+1
                    end
                    local after=name_hex(unit:get_name())
                    local visible=GameAPI.get_visibility_of_unit(viewer.handle,unit.handle)
                    local seen=visible==true or visible==1
                    assert(seen or visible==false or visible==0,'unexpected native player visibility receipt')
                    wave_receipts[i]=('%s:%s:%s:%s:%s:%d'):format(tostring(id),tostring(unit:get_key()),
                        tostring(unit:get_model()),before,after,seen and 1 or 0)
                    name_reads=name_reads+1
                    -- Offsets are multiples of 192 to preserve the progression system's
                    -- modulo-16 and modulo-3 shard scatter while giving every life a distinct ID.
                    local life={id=100000+(block+3)*192+(wave-1)*12+i,round=ctx.round(),life=1,
                        kind=seat.kind,team='enemy',unit=unit}
                    current[i]=life
                    life.listener=unit:event('单位-死亡',function() death(life) end)
                    binds=binds+1
                end
                ctx.record('APPEARANCE_WAVE',('block=%d arm=%s wave=%d snapshots=%s')
                    :format(block,arm,wave,table.concat(wave_receipts,',')))
                wait(3)
                if block<0 then
                    local filename=('appearance_%s_%s_wave%d'):format(ctx.run,arm,wave)
                    y3.player.with_local(function(p)
                        if p:get_id()==1 then
                            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',filename,1280,720)
                        end
                    end)
                    ctx.record('APPEARANCE_SNAPSHOT',('block=%d arm=%s wave=%d file=%s.png')
                        :format(block,arm,wave,filename))
                    wait(5)
                end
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
                        unit:remove()
                    end
                end
                wait(2)
            end
            for _,unit in ipairs(units) do assert(not unit:is_exist()) end
            local n=waves*12
            assert(deaths==n and drops==n and cleared==n and revived==n-12 and binds==unbinds and
                binds==n and name_reads==n and writes==(arm=='repeat' and n or 12) and
                tint_writes==(arm=='repeat' and 10*waves or 10))
            ctx.record('APPEARANCE_BLOCK',('block=%d arm=%s made=12 removed=12 revived=%d deaths=%d drops=%d cleared=%d binds=%d unbinds=%d writes=%d name_reads=%d tint_writes=%d')
                :format(block,arm,revived,deaths,drops,cleared,binds,unbinds,writes,name_reads,tint_writes))
            hold(block,arm,'after')
        end
        run(-2,'repeat',2)
        run(-1,'birth',2)
        -- Six adjacent pairs counterbalance order and keep the same template mix.
        for i,arm in ipairs({'repeat','birth','birth','repeat','repeat','birth',
                'birth','repeat','birth','repeat','repeat','birth'}) do
            run(i,arm,16)
        end
        check('same_deaths_drops_with_native_identity_receipts',true,'blocks=12 lives_per_arm=1152')
    end)
end
return Probe
