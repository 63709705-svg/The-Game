-- Two actual Y3 clients. Gameplay fixtures advance only on shared state or a
-- barrier acknowledged by both native owners. A slow local panel can only delay a test.
local Check = {}
local Store = require 'mifa_training_save'

function Check.start(ctx)
    if arg.lua_mifa_growth=='pair' then
        ctx.expected_players=2
        return require('mifa_shard_pair_check').start(ctx)
    end
    local tr,view,combat,enemies,growth=ctx.training,ctx.round_view,ctx.combat,ctx.enemies,ctx.growth
    local channel='mifa_round_pair_probe'
    local inbox,seen_saving={},{}
    local seq,passed,finished=0,0,false
    y3.sync.onSync(channel,function(data,source)
        if type(data)~='table' or data.run~=ctx.run or math.type(data.seq)~='integer'
            or data.seq<seq or data.seq>seq+1 or type(data.ok)~='boolean' then return end
        local id=source:get_id()
        if id~=1 and id~=2 then return end
        inbox[data.seq]=inbox[data.seq] or {}
        if inbox[data.seq][id]==nil then inbox[data.seq][id]=data.ok end
    end)

    local function wait(n) for _=1,n do coroutine.yield() end end
    local function await(condition,limit,message)
        for _=1,limit do if condition() then return end; wait(1) end
        assert(condition(),message)
    end
    local function barrier(stage,inspect)
        seq=seq+1
        local sent=false
        for frame=1,220 do
            if not sent then
                y3.player.with_local(function(player)
                    local ok,ready=pcall(inspect,player,player:get_id())
                    if not ok or ready or frame>=160 then
                        sent=true
                        if not ok then ctx.record('ROUND_PAIR_PROBE_ERROR','stage='..stage..' detail='..tostring(ready):gsub('%s','_')) end
                        y3.sync.send(channel,{run=ctx.run,seq=seq,ok=ok and ready==true})
                    end
                end)
            end
            local ack=inbox[seq]
            if ack and ack[1]~=nil and ack[2]~=nil then
                inbox[seq]=nil
                local ok=ack[1] and ack[2]
                ctx.record('ROUND_PAIR_CASE',('stage=%s seq=%d pass=%d'):format(stage,seq,ok and 1 or 0))
                assert(ok,stage)
                passed=passed+1
                return
            end
            wait(1)
        end
        error('two_owner_barrier_timeout_'..stage)
    end
    local function flag(value) return value and 1 or 0 end
    local function button(ui,action) return ui.buttons and ui.buttons[action] or {} end
    local function clean()
        local warns,bolts=enemies.ranged_counts()
        return #combat.enemies()==0 and #combat.projectiles()==0 and #growth.orbs()==0
            and not growth.paused() and warns==0 and bolts==0 and not ctx.choice_view.inspect().visible
    end
    local function click_host(action)
        barrier('native_'..action,function(_,id)
            if id==2 then return true end
            local fired,path=view.test_native_click(action)
            return fired and type(path)=='string' and path~=''
        end)
    end
    local function prepare(round)
        barrier('prepare',function(_,id)
            local s,ui=tr.state(id),view.inspect()
            local a,b=ctx.hero(1),ctx.hero(2)
            local visible,enabled=button(ui,'start').visible,button(ui,'start').enabled
            if s.phase~='prepare' or s.round~=round or ctx.tick()~=0 or #ctx.roster()~=2
                or not a or not b or a==b or not a:is_alive() or not b:is_alive() or not clean()
                or ui.phase~='prepare' or not ui.visible or flag(visible)~=flag(id==1)
                or flag(enabled)~=flag(id==1) or growth.state().level~=1 then return false end
            ctx.record('ROUND_PAIR_PREP',('player=%d match=%s heroes=2 hero1=%d hero2=%d start_visible=%d start_enabled=%d')
                :format(id,s.match_id,a:get_id(),b:get_id(),flag(visible),flag(enabled)))
            return true
        end)
    end
    local function place(unit,x,y)
        unit:stop()
        unit:set_point(ctx.point(x,y),false)
    end
    local function mob(kind,x,y,hp)
        local opts={kind=kind,hp=hp,fixture=true,stationary=true}
        for _,p in ipairs({{x,y},{500,-380},{-440,190},{100,-600},{550,480}}) do
            local actor=enemies.spawn(p[1],p[2],opts)
            if actor then place(actor.unit,x,y); return actor end
        end
        error('fixture_spawn_'..kind)
    end
    local function opening(round)
        prepare(round)
        click_host('start')
        await(function() return tr.phase()=='battle' end,100,'battle_not_started')
        -- Stable positions isolate settlement, identity and clock behaviour between clients.
        enemies.set_ai(false); enemies.set_spawning(false); combat.set_autocast(false)
        local p1,p2=assert(combat.hero(1)),assert(combat.hero(2))
        place(p1.unit,-260,-180); place(p2.unit,-260,180)
        local shooter=round%2==1 and p1 or p2
        local victim=mob('EN_001',10,shooter==p1 and -180 or 180,10)
        assert(combat.cast(shooter,victim),'no_orb')
        await(function() return victim.death_recorded end,32,'orb_no_kill')
        return p1,p2
    end
    local function defeat(round,p1,p2)
        if round==1 then tr.test_fail_once('upload') end
        local hitter=mob('EN_001',10,0,100)
        local far=mob('EN_005',720,180,100)
        local flying=assert(combat.cast(p2,far))
        assert(combat.melee(hitter,p1,200,1500)); assert(combat.melee(hitter,p2,200,1500))
        await(function() return tr.phase()~='battle' end,12,'party_did_not_end')
        assert(not flying.effect and not hitter.unit:is_exist() and not far.unit:is_exist(),'old_objects_remain')
    end
    local function survive(p1,p2)
        place(p1.unit,-28,0);place(p2.unit,28,0)
        for _,kind in ipairs({'EN_001','EN_005'}) do mob(kind,0,0,10).unit:kill_by(p1.unit) end
        await(growth.paused,42,'missing_shared_upgrade')
        local frozen,clock=ctx.tick(),growth.choice_state(1).clock
        wait(22)
        barrier('choice_clock',function(_,id)
            local ui=ctx.choice_view.inspect()
            if not ui.visible or not button(ui,id).visible or ctx.tick()~=frozen
                or growth.choice_state(id).clock-clock<22 or not view.inspect().clock_visible then return false end
            ctx.record('ROUND_PAIR_CHOICE',('player=%d tick=%d control_elapsed=%d option=%s')
                :format(id,frozen,growth.choice_state(id).clock-clock,id==1 and 'UG_006' or 'UG_007'))
            return true
        end)
        barrier('native_choice',function(_,id)
            local fired,path=ctx.choice_view.test_native_click(id)
            return fired and type(path)=='string' and path~=''
        end)
        await(function() return not growth.paused() end,100,'shared_choice_never_closed')
        assert(combat.spell_stats(p1).damage==11 and math.abs(combat.spell_stats(p2).radius-44.8)<0.01,
            'independent_choices')
        ctx.record('ROUND_PAIR_ROUTE','mode=stationary spawn=off ai=off survivors=2 limit=2400')
        await(function() return tr.phase()~='battle' end,2450,'deadline_missing')
        assert(ctx.tick()==2400,'deadline_moved')
    end
    local function retry()
        barrier('separate_save_status',function(_,id)
            local s,ui=tr.state(id),view.inspect()
            local retry_btn=button(ui,'retry')
            local expected=id==1 and 'failed' or 'saved'
            if s.phase~='result' or s.save_status~=expected or ui.phase~='result' or ui.save_status~=expected
                or flag(retry_btn.visible)~=flag(id==1) or (id==1 and s.save_error~='upload_failed')
                or not seen_saving[s.round] then return false end
            ctx.record('ROUND_PAIR_RECOVERY',('player=%d match=%s status=%s attempt=%d retry_visible=%d retry_enabled=%d saving_seen=1')
                :format(id,s.match_id,s.save_status,s.attempt,flag(retry_btn.visible),flag(retry_btn.enabled)))
            return true
        end)
        click_host('retry')
    end
    local function result(round,p1,p2)
        local expected=round==11 and 'win' or 'loss'
        barrier('result_and_receipt',function(player,id)
            local s,ui=tr.state(id),view.inspect()
            if s.phase~='result' or s.save_status~='saved' or ui.phase~='result' or ui.save_status~='saved'
                or not ui.visible or not seen_saving[round] or not ui.save_text:find('已提交',1,true)
                or p1.unit:is_exist() or p2.unit:is_exist() or not clean() then return false end
            local ret=button(ui,'return')
            local r=s.result
            local count,level,reward=ui.stats:match('个人击杀%s+(%d+)%s+队伍等级%s+(%d+)%s+测试收益%s+%+(%d+)')
            if flag(ret.visible)~=flag(id==1) or flag(ret.enabled)~=flag(id==1)
                or r.outcome~=expected or not count or tonumber(count)~=r.personal_kills
                or tonumber(level)~=r.level or tonumber(reward)~=r.reward then return false end
            local ok,receipt=Store.read(player,s.match_id)
            local saved=ok and Store.decode(receipt)
            if not saved then return false end
            for _,k in ipairs({'match_id','player_id','outcome','reason','ticks','kills','personal_kills','level','xp','total_xp','reward'}) do
                if saved[k]~=r[k] then return false end
            end
            ctx.record('ROUND_PAIR_VIEW',('player=%d match=%s outcome=%s reason=%s ticks=%d kills=%d personal_kills=%d level=%d xp=%d total_xp=%d reward=%d ui_kills=%s ui_level=%s ui_reward=%s return_visible=%d return_enabled=%d attempt=%d saving_seen=1 saved=1 clean=1 receipt=%s')
                :format(id,s.match_id,r.outcome,r.reason,r.ticks,r.kills,r.personal_kills,r.level,r.xp,r.total_xp,
                    r.reward,count,level,reward,flag(ret.visible),flag(ret.enabled),s.attempt,receipt))
            if round==11 and arg.lua_mifa_capture=='yes' then
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('roundpair_%s_p%dwin'):format(ctx.run,id),1600,900)
            end
            return true
        end)
        click_host('return')
    end
    local runner=coroutine.create(function()
        for round=1,11 do
            local a,b=opening(round)
            if round==11 then survive(a,b) else defeat(round,a,b) end
            if round==1 then retry() end
            result(round,a,b)
        end
        prepare(12)
    end)
    local function exit_local()
        y3.player.with_local(function(player) player:exit_game() end)
    end
    local function end_test(ok,err)
        if finished then return end
        finished=true
        if not ok then ctx.record('ROUND_PAIR_ERROR','detail='..tostring(err):gsub('%s','_')) end
        ctx.record('ROUND_PAIR_END',('cases=%d failures=%d'):format(passed+(ok and 0 or 1),ok and 0 or 1))
        y3.ctimer.wait(2,exit_local)
    end
    -- Independent wall clock so a disconnected peer cannot strand the other client.
    y3.ctimer.wait(330,function() end_test(false,'local_timeout') end)
    local driver
    driver=y3.timer.loop(.05,function()
        if finished then driver:remove(); return end
        y3.player.with_local(function()
            local ui=view.inspect()
            if ui.phase=='saving' and ui.save_text and ui.save_text:find('正在保存',1,true) then
                seen_saving[ui.round]=true
            end
        end)
        local ok,err=coroutine.resume(runner)
        if not ok or coroutine.status(runner)=='dead' then driver:remove(); end_test(ok,err) end
    end)
end

return Check
