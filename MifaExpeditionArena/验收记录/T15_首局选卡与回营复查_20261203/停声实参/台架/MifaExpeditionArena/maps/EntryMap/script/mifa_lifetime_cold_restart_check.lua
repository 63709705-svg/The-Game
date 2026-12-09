-- Same cold ordinary bodies, same reward and elapsed time. Each seat owns a one-body
-- production lifetime manager so discard+birth can be interleaved, as at a real spawn.
local Probe={}
local function clock() return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp())))) end

function Probe.start(ctx)
    require('mifa_native_scenario').start(ctx,'LIFETIME',490,function(wait,await,check)
        await(function() return ctx.training.state(1).can_start end,240,'camp')
        local hero=assert(ctx.hero(1))
        local owner=y3.player.get_by_id(31)
        local center=hero:get_point()
        local manager=require('mifa_enemy_lifetime')
        local crawler={model=203042,name='灰壳爬兽',hp=30,speed=165}
        local spitter=require('mifa_spitter').style
        local seats={}
        local serial=820000
        local function born(s,previous,expected)
            local u,key,mode,reused=s.pool.take(owner,s.style.model,s.point)
            assert(u and mode=='direct' and reused==expected,'unexpected production take')
            if previous then
                assert((u==previous)==expected and (u:get_id()==previous:get_id())==expected,'invalid generation identity')
                if not expected then assert(not previous:is_exist(),'previous native identity kept') end
            end
            if not s.key then
                s.key=key
                local def=y3.object.unit[key].lua_data
                assert(tonumber(tostring(def.keep_dead_body_time))==5 and tostring(def.die_anim)=='die')
            end
            assert(key==s.key)
            if s.style==crawler then y3.game.set_object_color(u,102,118,138,44) end
            u:set_name(s.style.name)
            u:set_blood_bar_type(65537)
            u:set_name_show_type('单位名')
            if not reused or not u:has_state('禁止普攻') then u:add_state('禁止普攻') end
            if not reused or not u:has_state('禁止施法') then u:add_state('禁止施法') end
            u:set_alert_range(0)
            u:set_attr('移动速度',s.style.speed)
            u:set_attr('生命恢复',0)
            u:set_attr('百分比生命恢复',0)
            u:set_reward_exp(0)
            u:set_attr('最大生命',s.style.hp)
            u:set_attr('生命恢复',0)
            u:set_attr('百分比生命恢复',0)
            u:set_hp(s.style.hp)
            local pos=u:get_point()
            assert(u:is_exist() and u:is_alive() and u:get_model()==s.style.model and u:get_hp()==s.style.hp and not u:has_state('隐藏'))
            if previous then
                assert((pos:get_x()-s.x)^2+(pos:get_y()-s.y)^2<=70^2,'spawn position')
            else
                -- Reuse the engine-accepted point for both paths in every measured generation.
                s.x,s.y=pos:get_x(),pos:get_y()
                s.point=ctx.point(s.x,s.y)
            end
            serial=serial+1
            local life={id=serial,life=1,round=ctx.round(),unit=u,team='enemy',kind=s.kind,death_recorded=false,credited=false}
            life.listener=u:event('单位-死亡',function(_,e)
                assert(not life.death_recorded)
                life.death_recorded=true
                life.credited=e and e.source_unit==hero
            end)
            s.life=life
        end
        local fallback=0
        for i=1,48 do
            local angle=((i-1)%12+(i-1)//12*.25)*math.pi/6
            local radius=300+(i-1)//12*106
            local x,y=center:get_x()+radius*math.cos(angle),center:get_y()+radius*math.sin(angle)
            local ranged=i%6==0
            local s={x=x,y=y,point=ctx.point(x,y),style=ranged and spitter or crawler,kind=ranged and 'EN_005' or 'EN_001'}
            s.pool=manager.new(function(event)
                if event=='ENEMY_LIFETIME_FALLBACK' then fallback=fallback+1 end
            end)
            born(s,nil,false)
            seats[i]=s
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
        local function run(block,arm,waves)
            local measured=block>0
            local killed,credited,drops,amount,retired,reused,new,removed=0,0,0,0,0,0,0,0
            local amin,amax,age_total=1e15,0,0
            if measured then window(block,arm,'before') end
            for wave=1,waves do
                local start=clock()
                for _,s in ipairs(seats) do
                    s.life.unit:kill_by(hero)
                    s.life.unit:set_animation_speed((s.style==crawler and 1.199 or 2)/.95)
                    killed=killed+1
                end
                wait(1)
                for _,s in ipairs(seats) do
                    local life=s.life
                    assert(life.death_recorded and life.credited and not life.unit:is_alive())
                    credited=credited+1
                    local orb=assert(ctx.growth.on_enemy_death(life,s.x,s.y))
                    assert(orb.id==life.xp_orb_id and orb.amount==(s.style==crawler and 4 or 6))
                    local second,reason=ctx.growth.on_enemy_death(life,s.x,s.y)
                    assert(not second and reason=='already_dropped')
                    drops=drops+1
                    amount=amount+orb.amount
                end
                assert(ctx.growth.clear_drops('cold_restart_probe')==48)
                wait(19)
                for _,s in ipairs(seats) do
                    local life=s.life
                    life.listener:remove()
                    assert(s.pool.retire(life,'retired',false),'unexpected production retirement')
                    assert(life.unit:is_exist() and not life.unit:is_alive() and life.unit:has_state('隐藏'))
                    retired=retired+1
                end
                -- Median of the 390 prior deaths whose original unit was reused after >=5 s is 9.216 s.
                wait(164)
                local age=clock()-start
                amin,amax,age_total=math.min(amin,age),math.max(amax,age),age_total+age
                for _,s in ipairs(seats) do
                    local old=s.life.unit
                    if arm=='fresh' then
                        s.pool.clear('cold_restart_probe')
                        assert(not old:is_exist())
                        removed=removed+1
                    end
                    born(s,old,arm=='reuse')
                    if arm=='fresh' then new=new+1 else reused=reused+1 end
                end
                wait(3)
            end
            ctx.record('COLD_RESTART_BLOCK',('block=%d arm=%s waves=%d deaths=%d credited=%d drops=%d amount=%d retired=%d reused=%d fresh=%d removed=%d fallback=%d age_min_ms=%.2f age_mean_ms=%.2f age_max_ms=%.2f')
                :format(block,arm,waves,killed,credited,drops,amount,retired,reused,new,removed,fallback,amin/1e6,age_total/waves/1e6,amax/1e6))
            if measured then window(block,arm,'after') end
        end
        run(-1,'reuse',1)
        run(-2,'fresh',1)
        for block,arm in ipairs({'reuse','fresh','fresh','reuse','fresh','reuse','reuse','fresh'}) do run(block,arm,2) end
        for _,s in ipairs(seats) do
            local a=s.life
            a.listener:remove()
            assert(not s.pool.retire(a,'probe_cleanup',false))
            a.unit:remove()
            assert(not a.unit:is_exist())
            s.pool.clear('probe_cleanup')
        end
        local profile=ctx.account.snapshot(1).profile
        check('cold_body_match',fallback==0 and serial==820912)
        check('no_save',profile.revision==0 and profile.balance==0 and #ctx.growth.orbs()==0 and ctx.growth.state().total==0)
        if arg.lua_mifa_cold_profile_tail=='yes' then
            -- All memory windows, entity cleanup and ordinary game assertions have already finished.
            local profiler=enable_lua_profile
            local binding=type(profiler)
            -- Y3 also publishes this callable through the Python bridge as userdata.
            local supported=binding=='function' or binding=='userdata' or binding=='table'
            ctx.record('COLD_PROFILE_READY',('supported=%d binding=%s counter_ns=%d'):format(supported and 1 or 0,binding,clock()))
            local function set_profiler(enabled) return profiler(enabled) end
            local enabled=supported and pcall(set_profiler,true) or false
            ctx.record('COLD_PROFILE_ENABLED',('enabled=%d counter_ns=%d'):format(enabled and 1 or 0,clock()))
            local function cold_profile_read_unit()
                local position=hero:get_point()
                return position:get_x(),position:get_y(),hero:get_hp()
            end
            local function cold_profile_read_hud()
                local visible=false
                y3.player.with_local(function(p)
                    local hud=y3.ui.get_ui(p,'GameHUD')
                    visible=hud and hud:is_visible()
                end)
                return visible
            end
            local run_ok,run_error=pcall(function()
                for frame=1,300 do
                    wait(1)
                    local x,y,hp=cold_profile_read_unit()
                    if frame%20==0 then
                        local visible=cold_profile_read_hud()
                        ctx.record('COLD_PROFILE_PULSE',('frame=%d hud=%d x=%.2f y=%.2f hp=%.2f counter_ns=%d')
                            :format(frame,visible and 1 or 0,x,y,hp,clock()))
                    end
                end
            end)
            local disabled=enabled and pcall(set_profiler,false) or false
            ctx.record('COLD_PROFILE_END',('read_ok=%d enabled=%d disabled=%d error=%s counter_ns=%d')
                :format(run_ok and 1 or 0,enabled and 1 or 0,disabled and 1 or 0,
                        run_ok and 'none' or tostring(run_error):gsub('%s','_'),clock()))
        end
    end)
end
return Probe

