-- Pair native corpse retention with the nine-expedition median death-to-reuse interval.
local Probe={}
local function clock()
    return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp()))))
end
function Probe.start(ctx)
    require('mifa_native_scenario').start(ctx,'LIFETIME',530,function(wait,await,check)
        await(function() return ctx.training.state(1).can_start end,240,'camp')
        local hero=assert(ctx.hero(1))
        local center=hero:get_point()
        local owner=y3.player.get_by_id(31)
        local viewer=y3.player.get_by_id(1)
        local camp
        y3.player.with_local(function(p)
            local button=assert(y3.ui.get_by_handle(p,ctx.round_view.inspect().meta.buttons.start.handle))
            camp=assert(button:get_parent())
            assert(camp:get_parent().handle==y3.ui.get_ui(p,'GameHUD').handle)
            camp:set_visible(false)
        end)
        local function picture(arm,stage)
            local filename=('cadence_%s_%s_%s'):format(ctx.run,arm,stage)
            y3.player.with_local(function(p)
                if p:get_id()==1 then GameAPI.screenshot_func_for_lua('MifaArenaCaptures',filename,1280,720) end
            end)
            ctx.record('CADENCE_PICTURE',('arm=%s stage=%s file=%s.png'):format(arm,stage,filename))
        end
        local base=y3.object.unit[require('mifa_enemy_templates').base]
        local groups={stock={},trial={}}
        local ids={}
        for n,arm in ipairs({'stock','trial'}) do
            local models={}
            for _,model in ipairs({203042,101479}) do
                local config={destroy_after_die=false,poolable=false,model=model}
                if arm=='trial' then config.keep_dead_body_time=1 end
                local t=base:new(nil,config)
                local d=t.lua_data
                local keep=tonumber(tostring(d.keep_dead_body_time))
                assert(keep==(arm=='stock' and 5 or 1) and tostring(d.die_anim)=='die')
                models[model]=t.key
                ctx.record('CADENCE_TEMPLATE',('arm=%s model=%d key=%d keep=%s clip=die'):format(arm,model,t.key,tostring(keep)))
            end
            for i=1,12 do
                local angle=(i+(n-1)*.5)*math.pi/6
                local x,y=center:get_x()+460*math.cos(angle),center:get_y()+460*math.sin(angle)
                local point=ctx.point(x,y)
                local model=i%6==0 and 101479 or 203042
                local u=assert(y3.unit.create_unit(owner,models[model],point,0))
                u:add_state('禁止普攻')
                u:add_state('禁止施法')
                u:set_alert_range(0)
                u:set_reward_exp(0)
                u:set_attr('最大生命',30)
                u:set_attr('生命恢复',0)
                u:set_attr('百分比生命恢复',0)
                u:set_hp(30)
                local item={unit=u,point=point,x=x,y=y,model=model,kind=model==101479 and 'EN_005' or 'EN_001',
                            id=u:get_id(),key=models[model],deaths=0,credited=0,index=i,serial=0}
                assert(not ids[item.id]);ids[item.id]=true
                item.listener=u:event('单位-死亡',function(_,event)
                    item.deaths=item.deaths+1
                    if event and event.source_unit==hero then item.credited=item.credited+1 end
                    item.life.death_recorded=true
                end)
                groups[arm][i]=item
            end
        end
        -- Read real contents through ItemGroup:pick(); #ItemGroup is the Lua wrapper length.
        for _,spec in ipairs({{203042,groups.stock[1]},{101479,groups.stock[6]}}) do
            local model,normal=spec[1],spec[2].unit
            local light_key=base:new(nil,{model=model,destroy_after_die=false,poolable=false,enable_item_slots=false}).key
            local light=assert(y3.unit.create_unit(owner,light_key,spec[2].point,0))
            for _,entry in ipairs({{'stock',normal},{'light',light}}) do
                local u=entry[2]
                local contents=u:get_all_items():pick()
                ctx.record('CADENCE_INVENTORY',('arm=%s model=%d bag=%s bar=%s items=%d')
                    :format(entry[1],model,tostring(u:get_pkg_cnt()),tostring(u:get_bar_cnt()),#contents))
                assert(#contents==0,'ordinary inventory is populated')
            end
            light:remove()
            assert(not light:is_exist())
        end
        local function window(block,arm,stage)
            assert(ctx.training.phase()=='prepare' and #ctx.growth.orbs()==0 and ctx.growth.state().total==0)
            collectgarbage('collect')
            local label=('block=%d arm=%s stage=%s'):format(block,arm,stage)
            local start=clock()
            ctx.record('LIFETIME_WINDOW',label..' counter_ns='..start)
            ctx.record('LISTENER_REGION_BEGIN',label..' counter_ns='..start)
            repeat wait(1) until clock()-start>=2000000000
            ctx.record('LISTENER_REGION_END',label..' counter_ns='..clock())
            repeat wait(1) until clock()-start>=7000000000
            ctx.record('LIFETIME_WINDOW_END',label..' counter_ns='..clock())
        end
        local next_actor=820000
        local function run(block,arm,waves)
            local measured=block>0
            local deaths,revived,dropped,ready,hidden,restored,at095,age_sum=0,0,0,0,0,0,0,0
            local age_min,age_max=10000000000,0
            if measured then window(block,arm,'before') end
            for wave=1,waves do
                local group=groups[arm]
                local t=clock()
                for _,s in ipairs(group) do
                    local u=s.unit
                    assert(u:is_exist() and u:is_alive() and u:get_id()==s.id and u:get_key()==s.key and u:get_model()==s.model)
                    next_actor=next_actor+1
                    s.serial=s.serial+1
                    s.life={id=next_actor,life=1,round=ctx.round(),kind=s.kind,team='enemy',unit=u,death_recorded=false}
                    u:kill_by(hero)
                    u:set_animation_speed((s.model==203042 and 1.199 or 2)/.95)
                    deaths=deaths+1
                end
                wait(1)
                for _,s in ipairs(group) do
                    assert(not s.unit:is_alive() and s.life.death_recorded and s.deaths==s.serial and s.credited==s.deaths)
                    local orb=assert(ctx.growth.on_enemy_death(s.life,s.x,s.y))
                    assert(orb.id==s.life.xp_orb_id and orb.amount==(s.model==203042 and 4 or 6))
                    local duplicate,why=ctx.growth.on_enemy_death(s.life,s.x,s.y)
                    assert(not duplicate and why=='already_dropped')
                    dropped=dropped+1
                end
                assert(ctx.growth.clear_drops('cadence_probe')==12)
                wait(11)
                if not measured and wave==1 then picture(arm,'death_060') end
                wait(7)
                for _,s in ipairs(group) do
                    if s.unit:is_exist() and not s.unit:is_alive() and not s.unit:has_state('隐藏') then at095=at095+1 end
                end
                if not measured and wave==1 then picture(arm,'death_095') end
                wait(1)
                for _,s in ipairs(group) do
                    assert(s.unit:is_exist() and not s.unit:is_alive())
                    if s.unit:has_state('隐藏') then hidden=hidden+1 else
                        ready=ready+1
                        s.unit:add_state('隐藏')
                    end
                end
                wait(10)
                local age=clock()-t
                age_sum=age_sum+age
                age_min,age_max=math.min(age_min,age),math.max(age_max,age)
                for _,s in ipairs(group) do
                    local u=s.unit
                    u:remove_state('隐藏')
                    u:reborn(s.point)
                    u:set_animation_speed(1)
                    assert(u:is_exist() and u:is_alive() and u:get_id()==s.id and u:get_model()==s.model)
                    if u:get_hp()==30 and not u:has_state('隐藏') then restored=restored+1 end
                    s.life=nil
                    revived=revived+1
                end
                wait(3)
            end
            assert(deaths==12*waves and deaths==dropped and deaths==revived and ready+hidden==deaths)
            ctx.record('CADENCE_BLOCK',('block=%d arm=%s waves=%d deaths=%d credited=%d revived=%d drops=%d retirement_ready=%d prehidden=%d restored=%d available_095=%d age_min_ms=%.2f age_mean_ms=%.2f age_max_ms=%.2f')
                :format(block,arm,waves,deaths,deaths,revived,dropped,ready,hidden,restored,at095,age_min/1e6,age_sum/waves/1e6,age_max/1e6))
            if measured then
                window(block,arm,'after')
                local visible,healthy,selectable=0,0,0
                for _,s in ipairs(groups[arm]) do
                    local u=s.unit
                    local v=GameAPI.get_visibility_of_unit(viewer.handle,u.handle)
                    if v==true or v==1 then visible=visible+1 end
                    if u:is_exist() and u:is_alive() and u:get_hp()==30 and u:get_id()==s.id and not u:has_state('隐藏') then healthy=healthy+1 end
                    if not u:has_state('无法被选中') then selectable=selectable+1 end
                end
                ctx.record('CADENCE_LATE',('block=%d arm=%s visible=%d healthy=%d selectable=%d'):format(block,arm,visible,healthy,selectable))
            end
        end
        run(-1,'stock',2)
        run(-2,'trial',2)
        local order={'stock','trial','trial','stock','trial','stock','stock','trial'}
        for i,arm in ipairs(order) do run(i,arm,12) end
        local removed=0
        for _,arm in ipairs({'stock','trial'}) do
            for _,s in ipairs(groups[arm]) do
                s.listener:remove()
                s.unit:remove()
                assert(not s.unit:is_exist())
                removed=removed+1
            end
        end
        y3.player.with_local(function() camp:set_visible(true) end)
        local profile=ctx.account.snapshot(1).profile
        check('cadence_four_pairs',removed==24 and next_actor==821200 and #ctx.growth.orbs()==0 and ctx.growth.state().total==0)
        check('no_save',profile.revision==0 and profile.balance==0)
    end)
end
return Probe

