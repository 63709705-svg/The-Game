-- Keep the same native bodies and listeners through all measured deaths and revives.
local Transitions = {}
local count, repetitions = 48, 6
local function clock()
    return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp()))))
end

function Transitions.start(ctx)
    require('mifa_native_scenario').start(ctx, 'LIFETIME', 860, function(wait, await, check)
        await(function() return ctx.training.state(1).can_start end,240,'camp')
        local hero=assert(ctx.hero(1))
        local center=hero:get_point()
        local owner=y3.player.get_by_id(31)
        local base=y3.object.unit[require('mifa_enemy_templates').base]
        local groups={stock={},trial={}}
        local keys={}
        local known={}
        local function create_body(point,model,key)
            local unit=assert(y3.unit.create_unit(owner,key,point,0))
            unit:add_state('禁止普攻')
            unit:add_state('禁止施法')
            unit:set_reward_exp(0)
            unit:set_alert_range(0)
            unit:set_attr('最大生命',30)
            unit:set_attr('生命恢复',0)
            unit:set_attr('百分比生命恢复',0)
            unit:set_hp(30)
            local item={unit=unit,point=point,model=model,key=key,id=unit:get_id(),
                        dead=0,killer=0,alive=true,radius=unit:get_collision_radius()}
            assert(not known[item.id] and unit:get_key()==item.key,'conflicting identity')
            known[item.id]=true
            item.listener=unit:event('单位-死亡',function(_,event)
                item.dead=item.dead+1
                if event and event.source_unit==hero then item.killer=item.killer+1 end
            end)
            return item
        end
        for g,arm in ipairs({'stock','trial'}) do
            local templates={}
            for _,model in ipairs({203042,101479}) do
                local fields={model=model,destroy_after_die=false,poolable=false}
                if arm=='trial' then fields.keep_dead_body_time=1 end
                local template=base:new(nil,fields)
                local data=template.lua_data
                local keep=tonumber(tostring(data.keep_dead_body_time))
                local clip=tostring(data.die_anim)
                ctx.record('TRANSITION_TEMPLATE',('arm=%s model=%d key=%d keep=%s clip=%s'):format(arm,model,template.key,tostring(keep),clip))
                assert(keep==(arm=='stock' and 5 or 1) and clip=='die','corpse template readback')
                assert(not keys[template.key],'duplicate key')
                keys[template.key]=true
                templates[model]=template.key
            end
            for i=1,count do
                local layer=(i-1)//12
                local angle=((i-1)%12+(g-1)*.5+layer*.25)*math.pi/6
                local radius=295+104*layer
                local point=ctx.point(center:get_x()+radius*math.cos(angle),center:get_y()+radius*math.sin(angle))
                local model=i%6==0 and 101479 or 203042
                groups[arm][i]=create_body(point,model,templates[model])
            end
        end
        local function inspect()
            local alive,deaths,credited,restore_matches=0,0,0,0
            for _,arm in ipairs({'stock','trial'}) do
                for _,s in ipairs(groups[arm]) do
                    local u=s.unit
                    assert(u:is_exist() and u:get_id()==s.id and u:get_key()==s.key and u:get_model()==s.model,'native identity')
                    assert(u:is_alive()==s.alive,'native life state')
                    -- Perform the same queries on live and dead bodies in every stage.
                    local hp,max_hp=u:get_hp(),u:get_attr('最大生命')
                    local regen,ratio=u:get_attr('生命恢复'),u:get_attr('百分比生命恢复')
                    local reward=tonumber(tostring(u:get_exp_reward()))
                    local radius=u:get_collision_radius()
                    local attack,cast=u:has_state('禁止普攻'),u:has_state('禁止施法')
                    if s.alive then
                        assert(hp>0 and radius==s.radius,'restored hp/collision')
                        assert(attack and cast,'native fixed attack locks')
                        alive=alive+1
                        if hp==30 and max_hp==30 and regen==0 and ratio==0 and reward==0 then
                            restore_matches=restore_matches+1
                        end
                    end
                    deaths=deaths+s.dead
                    credited=credited+s.killer
                end
            end
            assert(ctx.training.phase()=='prepare' and #ctx.growth.orbs()==0 and ctx.growth.state().total==0)
            return alive,deaths,credited,restore_matches
        end
        local function stage(verb,arm)
            if verb=='idle' then return end
            for _,s in ipairs(groups[arm]) do
                if verb=='kill' then
                    assert(s.alive)
                    s.alive=false
                    s.unit:kill_by(hero)
                    s.unit:set_animation_speed((s.model==203042 and 1.199 or 2)/.95)
                else
                    assert(not s.alive)
                    s.unit:reborn(s.point)
                    s.unit:set_animation_speed(1)
                    -- The encounter restores these two locks if a native revive drops them.
                    if not s.unit:has_state('禁止普攻') then s.unit:add_state('禁止普攻') end
                    if not s.unit:has_state('禁止施法') then s.unit:add_state('禁止施法') end
                    s.alive=true
                end
            end
        end
        -- Give the inherited five-second timer time to expire before the region scan.
        -- Checks on both cohorts occur after exactly the same delays, including idle.
        local function settle()
            wait(21)
            inspect()
            wait(89)
            return inspect()
        end
        stage('kill','stock')
        stage('kill','trial')
        local function warm_picture(label)
            local name=('transitions_%s_%s'):format(ctx.run,label)
            y3.player.with_local(function(p)
                if p:get_id()==1 then GameAPI.screenshot_func_for_lua('MifaArenaCaptures',name,1280,720) end
            end)
            ctx.record('TRANSITION_WARM_PICTURE','stage='..label..' file='..name..'.png')
        end
        wait(12)
        warm_picture('death_060')
        wait(11)
        warm_picture('death_115')
        wait(87)
        local _,warm,credited=inspect()
        ctx.record('TRANSITION_WARM',('deaths=%d credited=%d'):format(warm,credited))
        assert(warm==2*count and credited==warm,'native warmup death/killer receipts')
        stage('revive','trial')
        stage('revive','stock')
        settle()
        local function window(block,arm)
            collectgarbage('collect')
            local label=('block=%d arm=%s stage=after'):format(block,arm)
            local start=clock()
            ctx.record('LIFETIME_WINDOW',label..' counter_ns='..start)
            ctx.record('LISTENER_REGION_BEGIN',label..' counter_ns='..start)
            repeat wait(1) until clock()-start>=2000000000
            ctx.record('LISTENER_REGION_END',label..' counter_ns='..clock())
            repeat wait(1) until clock()-start>=7000000000
            ctx.record('LIFETIME_WINDOW_END',label..' counter_ns='..clock())
        end
        local block=0
        window(0,'baseline')
        local last_dead=warm
        for rep=1,repetitions do
            local first=rep%2==1 and 'stock' or 'trial'
            local second=first=='stock' and 'trial' or 'stock'
            for _,op in ipairs({{'idle','alive'},{'kill',first},{'kill',second},
                                {'idle','dead'},{'revive',second},{'revive',first}}) do
                local verb,arm=op[1],op[2]
                local start=clock()
                stage(verb,arm)
                local live,dead,killer,matches=settle()
                assert(dead-last_dead==(verb=='kill' and count or 0) and killer==dead,'native death/killer receipts')
                block=block+1
                local label=verb..'_'..arm
                ctx.record('TRANSITION_STAGE',('block=%d rep=%d arm=%s used=%d alive=%d dead=%d credited=%d vitals_match=%d start_ns=%d end_ns=%d')
                    :format(block,rep,label,verb=='idle' and 0 or count,live,dead,killer,matches,start,clock()))
                window(block,label)
                last_dead=dead
            end
        end
        local layout={}
        for i,s in ipairs(groups.stock) do layout[i]={point=s.point,model=s.model,key=s.key} end
        local removed=0
        for _,arm in ipairs({'stock','trial'}) do
            for _,s in ipairs(groups[arm]) do
                s.listener:remove()
                s.unit:remove()
                assert(not s.unit:is_exist())
                removed=removed+1
            end
        end
        groups={stock={},trial={}}
        local fresh_keys={stock={},light={}}
        for _,model in ipairs({203042,101479}) do
            for _,s in ipairs(layout) do
                if s.model==model then fresh_keys.stock[model]=s.key;break end
            end
            local simplified=base:new(nil,{model=model,destroy_after_die=false,poolable=false,enable_item_slots=false})
            fresh_keys.light[model]=simplified.key
            for _,arm in ipairs({'stock','light'}) do
                local key=fresh_keys[arm][model]
                local data=y3.object.unit[key].lua_data
                local flag=tostring(data.enable_item_slots):lower()
                local enabled=(flag=='true' or flag=='1' or flag=='1.0')
                local disabled=(flag=='false' or flag=='0' or flag=='0.0')
                assert((arm=='stock' and enabled) or (arm=='light' and disabled),'inventory switch readback '..flag)
                local item=create_body(layout[1].point,model,key)
                local u=item.unit
                local bag,bar=u:get_pkg_cnt(),u:get_bar_cnt()
                local items=#u:get_all_items():pick()
                ctx.record('INVENTORY_TEMPLATE',('arm=%s model=%d key=%d enabled=%d configured_bag=%s configured_bar=%s native_bag=%s native_bar=%s items=%d readback=pick')
                    :format(arm,model,key,enabled and 1 or 0,tostring(data.pkg_slot_size),tostring(data.bar_slot_size),tostring(bag),tostring(bar),items))
                assert(items==0,'ordinary enemy carried an inventory item')
                item.listener:remove()
                u:remove()
                assert(not u:is_exist())
            end
        end
        wait(110)
        window(37,'fresh_baseline')
        local lots={stock={},light={}}
        local created,released=0,0
        local fresh_block=37
        for rep=1,4 do
            local first=(rep==1 or rep==4) and 'stock' or 'light'
            local second=first=='stock' and 'light' or 'stock'
            for _,action in ipairs({{'idle','empty'},{'make',first},{'make',second},
                                    {'idle','live'},{'remove',second},{'remove',first}}) do
                local verb,arm=action[1],action[2]
                local start=clock()
                if verb=='make' then
                    assert(#lots[arm]==0)
                    for i,s in ipairs(layout) do
                        lots[arm][i]=create_body(s.point,s.model,fresh_keys[arm][s.model])
                        created=created+1
                    end
                elseif verb=='remove' then
                    assert(#lots[arm]==count)
                    for _,s in ipairs(lots[arm]) do
                        s.listener:remove()
                        s.unit:remove()
                        assert(not s.unit:is_exist())
                        released=released+1
                    end
                    lots[arm]={}
                end
                wait(110)
                local alive=0
                for _,lot in ipairs({lots.stock,lots.light}) do
                    for _,s in ipairs(lot) do
                        assert(s.unit:is_exist() and s.unit:is_alive() and s.unit:get_id()==s.id
                            and s.unit:get_model()==s.model and s.unit:get_hp()==30 and s.dead==0)
                        alive=alive+1
                    end
                end
                assert(alive==created-released and ctx.training.phase()=='prepare' and #ctx.growth.orbs()==0 and ctx.growth.state().total==0)
                fresh_block=fresh_block+1
                local op=verb..'_'..arm
                ctx.record('CREATION_STAGE',('block=%d rep=%d arm=%s alive=%d created=%d removed=%d start_ns=%d end_ns=%d')
                    :format(fresh_block,rep,op,alive,created,released,start,clock()))
                window(fresh_block,op)
            end
        end
        local profile=ctx.account.snapshot(1).profile
        check('all_transitions',block==6*repetitions and last_dead==2*count*(1+repetitions))
        check('original_handles_removed',removed==2*count)
        check('create_remove_matched',fresh_block==61 and created==384 and released==384 and #lots.stock+#lots.light==0)
        check('no_account_change',profile.revision==0 and profile.balance==0)
    end)
end

return Transitions

