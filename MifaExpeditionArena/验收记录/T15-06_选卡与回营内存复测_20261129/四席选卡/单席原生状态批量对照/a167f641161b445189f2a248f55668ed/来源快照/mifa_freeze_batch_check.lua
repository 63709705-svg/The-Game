-- Isolated native fixture. Both arms revisit the same units in the same positions.
local Check = {}
local flags = {'禁止移动', '无法控制', '动画定帧'}
local function clock()
    return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp()))))
end

function Check.start(ctx)
    require('mifa_native_scenario').start(ctx, 'LIFETIME', 170, function(wait, await, check)
        await(function() return ctx.training.state(1).can_start end,240,'camp not ready')
        local hero=assert(ctx.hero(1))
        local point=hero:get_point()
        local owners={hero:get_owner(),y3.player.get_by_id(31)}
        local defs=y3.const.UnitEnumState
        local mask=defs[flags[1]]|defs[flags[2]]|defs[flags[3]]
        assert(mask==16424)
        local hero_type=hero:get_key()
        local base=y3.object.unit[require('mifa_enemy_templates').base]
        local enemy_type=base:new(nil,{model=203042,destroy_after_die=false,poolable=false}).key
        local function create(index,total)
            local a=math.pi*2*index/total
            local radius=index<=4 and 220 or 550
            local pos=ctx.point(point:get_x()+radius*math.cos(a),point:get_y()+radius*math.sin(a))
            local unit=assert(y3.unit.create_unit(owners[index<=4 and 1 or 2], index<=4 and hero_type or enemy_type,pos,0))
            unit:add_state('禁止普攻')
            unit:set_alert_range(0)
            return unit
        end
        local function state(unit)
            local bits=0
            for i,flag in ipairs(flags) do if unit:has_state(flag) then bits=bits|(1<<(i-1)) end end
            return bits
        end
        local function operate(unit, arm, add)
            if add then
                unit:stop()
                if arm=='multi' then unit:add_multi_state(mask)
                else for _,flag in ipairs(flags) do unit:add_state(flag) end end
            elseif arm=='multi' then unit:remove_multi_state(mask)
            else for _,flag in ipairs(flags) do unit:remove_state(flag) end end
        end
        local function repeated_and_removed(arm)
            local u=create(5,5)
            assert(state(u)==0)
            for _,flag in ipairs(flags) do u:add_state(flag) end
            operate(u,arm,true)
            u:add_state('动画定帧') -- acquired independently after this hold
            operate(u,arm,false)
            local after=state(u)
            for _,flag in ipairs(flags) do u:remove_state(flag) end
            local last=state(u)
            u:remove_state('动画定帧')
            local clean=state(u)
            u:remove()
            local v=create(5,5); operate(v,arm,true); v:kill_by(hero)
            wait(2)
            local alive_after_death=v:is_alive()
            if v:is_exist() then operate(v,arm,false) end
            local death_balanced=not v:is_exist() or state(v)==0
            if v:is_exist() then v:remove() end
            local w=create(5,5)
            operate(w,arm,true)
            w:remove()
            wait(2)
            local removed=not w:is_exist()
            if w:is_exist() then operate(w,arm,false) end
            ctx.record('FREEZE_EDGE',('arm=%s after_remove=%d remaining_external=%d clean=%d dead=%d death_balanced=%d removed=%d')
                :format(arm,after,last,clean,alive_after_death and 0 or 1,death_balanced and 1 or 0,removed and 1 or 0))
            return after==7 and last==4 and clean==0 and not alive_after_death and death_balanced and removed
        end
        wait(150)
        local function masks_with_foreign_release(arm)
            local successes=0
            for pre=0,7 do
                local unit=create(5,5)
                assert(state(unit)==0)
                for j,flag in ipairs(flags) do if pre & (1<<(j-1))~=0 then unit:add_state(flag) end end
                operate(unit,arm,true)
                local foreign=pre%3+1
                unit:add_state(flags[foreign])
                local during=state(unit)
                operate(unit,arm,false)
                local before_foreign=state(unit)
                unit:remove_state(flags[foreign])
                local restored=state(unit)
                for j,flag in ipairs(flags) do if pre & (1<<(j-1))~=0 then unit:remove_state(flag) end end
                local final=state(unit)
                local ok=during==7 and before_foreign==(pre|(1<<(foreign-1))) and restored==pre and final==0
                if ok then successes=successes+1 end
                ctx.record('FREEZE_MASK',('arm=%s prior=%d external=%d during=%d before_external_release=%d restored=%d final=%d pass=%d')
                    :format(arm,pre,foreign,during,before_foreign,restored,final,ok and 1 or 0))
                unit:remove()
            end
            return successes==8
        end
        local ordinary_ok=repeated_and_removed('single')
        local batch_ok=repeated_and_removed('multi')
        ordinary_ok=masks_with_foreign_release('single') and ordinary_ok
        batch_ok=masks_with_foreign_release('multi') and batch_ok
        check('reference_state_stack',ordinary_ok)
        ctx.record('FREEZE_STACK_RESULT',('single=%d multi=%d'):format(ordinary_ok and 1 or 0,batch_ok and 1 or 0))
        local seq=0
        for _,total in ipairs({22,31,45}) do
            local units, masks, original, models={}, {}, {}, {}
            local ids={}
            for index=1,total do
                local u=create(index,total);units[index]=u;ids[index]=u:get_id()
                models[index]=u:get_model()
                u:play_animation(index%3==0 and 'walk' or 'idle1',1,0,-1,true,true)
                original[index]=state(u)
                local expected=batch_ok and (index-1)%8 or 0;masks[index]=expected
                for j,flag in ipairs(flags) do
                    if expected & (1<<(j-1))~=0 then u:add_state(flag) end
                end
                assert(state(u)==(expected|original[index]))
            end
            ctx.record('FREEZE_NATIVE_UNITS',('subjects=%d clones=4 enemies=%d requested_walk=%d requested_idle=%d ids=%s')
                :format(total,total-4,total//3,total-total//3,table.concat(ids,',')))
            wait(15)
            for trial=1,16 do
                seq=seq+1
                local i=(trial-1)%4
                local arm=(i==1 or i==2) and 'multi' or 'single'
                local before={}
                for j,u in ipairs(units) do
                    local pt=u:get_point();before[j]={pt:get_x(),pt:get_y()}
                end
                local first=clock()
                for _,u in ipairs(units) do if u:is_exist() then operate(u,arm,true) end end
                local added=clock()
                local held,unchanged=0,0
                for _,u in ipairs(units) do
                    if state(u)==7 then held=held+1 end
                    if u:has_state('禁止普攻') then unchanged=unchanged+1 end
                end
                wait(4)
                local drift=0
                for j,u in ipairs(units) do
                    local pt=u:get_point();local dx=pt:get_x()-before[j][1];local dy=pt:get_y()-before[j][2]
                    drift=math.max(drift,math.sqrt(dx*dx+dy*dy))
                end
                local releasing=clock()
                for _,u in ipairs(units) do if u:is_exist() then operate(u,arm,false) end end
                local released=clock()
                local balanced=0
                for index,u in ipairs(units) do
                    if state(u)==(masks[index]|original[index]) and u:has_state('禁止普攻') and u:get_model()==models[index] then balanced=balanced+1 end
                end
                ctx.record('FREEZE_PAIR',('seq=%d scale=%d trial=%d arm=%s begin_ns=%d added_ns=%d release_ns=%d finished_ns=%d held=%d guard=%d balanced=%d max_drift=%.6f')
                    :format(seq,total,trial,arm,first,added,releasing,released,held,unchanged,balanced,drift))
                assert(held==total and unchanged==total and balanced==total and drift<=2,'native state or position differed')
                wait(4)
            end
            for index,u in ipairs(units) do
                for j,flag in ipairs(flags) do if masks[index] & (1<<(j-1))~=0 then u:remove_state(flag) end end
                assert(state(u)==original[index]);u:remove()
            end
            wait(8)
        end
        check('same_native_units_three_scales',seq==48,'paired_trials=24')
    end)
end
return Check
