-- The shared round changes only on the battle clock, the control clock, or a
-- validated Y3 sync message. Player archives are isolated by native handle.
local Training = {}
local Store = require 'mifa_training_save'
local Trace = require 'mifa_event_trace'
local LIMIT = 120 * require('mifa_spell_build').hz
local ACK_TIMEOUT = 15 * require('mifa_spell_build').hz

function Training.new(ctx)
    local api = {}
    local expedition=ctx.expedition
    local account=ctx.account
    local limit=expedition and expedition.limit or LIMIT
    local phase, match, control, next_save, fault = 'prepare', nil, 0, 0, nil
    local field_closed,death_scene=false,false
    local kills, personal, results, saves = 0, {}, {}, {}
    local result_relics={}
    local counted_lives, last_kill = {}, nil
    local function host()
        for id=1,4 do if ctx.online(id) then return id end end
    end
    local function can_return()
        for id=1,4 do
            if ctx.online(id) and saves[id] and saves[id].status~='saved' then return false end
        end
        return true
    end
    local function set_phase(value)
        phase=value
        ctx.record('TRAINING_PHASE',('match=%s phase=%s'):format(match or '-',value))
    end
    local function prepare()
        kills, personal, results, saves = 0, {}, {}, {}
        result_relics={}
        counted_lives, last_kill = {}, nil
        phase, match, fault = 'prepare',nil,nil
        field_closed,death_scene=false,false
        ctx.prepare()
        if account then account.prepare() end
        match=ctx.run..'.r'..ctx.round()
        set_phase('prepare')
    end
    function api.initialize() prepare() end
    function api.phase() return phase end
    function api.enemy_died(actor, death_message_id)
        if phase~='battle' or (actor.round and actor.round~=ctx.round()) then return false end
        local instance, life = actor.id or actor, actor.life or 1
        if counted_lives[instance] and counted_lives[instance]>=life then return false end
        counted_lives[instance]=life
        kills=kills+1
        local id=actor.last_source
        if id and id>=1 and id<=4 then personal[id]=(personal[id] or 0)+1 end
        local death = death_message_id or actor.death_message_id
        if death then
            local message = 'kill.'..death
            ctx.record('TRAINING_KILL', ('target=%s life=%d source=%d kills=%d previous_kill_message_id=%s')
                :format(actor.id,life,id or 0,kills,last_kill or '-')..Trace.fields(ctx,message,death))
            last_kill=message
        end
        return true
    end
    function api.state(id)
        local owner=host()
        local s=saves[id]
        local result
        if results[id] then
            result={}
            for k,v in pairs(results[id]) do result[k]=v end
        end
        return {phase=phase,round=ctx.round(),match_id=match,ticks=ctx.tick(),limit=limit,
            expedition=not not expedition,stage=expedition and expedition.state().stage or nil,
            death_scene=death_scene,paused=(phase=='battle' or phase=='boss') and ctx.paused() or false,host=owner,result=result,
            result_relics=result_relics[id],map_name=ctx.map_name,boss_name=ctx.boss_name and ctx.boss_name(),
            save_status=s and s.status or 'none',save_error=s and s.error or nil,attempt=s and s.attempt or 0,
            can_start=phase=='prepare' and owner==id and ctx.online(id) and (not account or account.ready())
                and (not ctx.roles or ctx.roles.ready()),
            can_retry=s~=nil and s.status=='failed' and ctx.online(id),
            can_return=phase=='result' and can_return() and owner==id}
    end
    function api.finish(outcome, terminal_message_id)
        if phase~='battle' and phase~='boss' then return false end
        local boss_win=phase=='boss' and outcome=='win'
        if expedition and outcome=='win' and not (boss_win and ctx.boss_defeated()) then return false end
        local reason=boss_win and 'boss_defeated' or outcome=='win' and 'survived' or 'all_down'
        local g=ctx.growth()
        -- Lock before cleanup removes actors, queues or listeners. Freeze identical
        -- payloads for every later retry; nobody earns a duplicate terminal award.
        set_phase('confirm')
        ctx.record('TRAINING_LOCK',('match=%s outcome=%s reason=%s ticks=%d kills=%d level=%d xp=%d total_xp=%d last_kill_message_id=%s')
            :format(match,outcome,reason,ctx.tick(),kills,g.level,g.xp,g.total,last_kill or '-')
            ..Trace.fields(ctx,'settlement.lock',terminal_message_id))
        for id=1,4 do
            if ctx.online(id) then
                local p={match_id=match,player_id=id,outcome=outcome,reason=reason,ticks=ctx.tick(),
                    kills=kills,personal_kills=personal[id] or 0,level=g.level,xp=g.xp,total_xp=g.total,
                    reward=Store.reward(outcome)}
                if account then account.attach(p) end
                if expedition then result_relics[id]=ctx.growth(id).result_relics end
                results[id],saves[id]=p,{status='pending',attempt=0}
                local choice = ctx.last_choice_message and ctx.last_choice_message(id)
                ctx.record('TRAINING_PAYLOAD',('match=%s player=%d outcome=%s reason=%s ticks=%d kills=%d personal_kills=%d level=%d xp=%d total_xp=%d reward=%d last_choice_message_id=%s')
                    :format(match,id,outcome,reason,p.ticks,kills,p.personal_kills,g.level,g.xp,g.total,p.reward,choice or '-')
                    ..Trace.fields(ctx,'settlement.p'..id,'settlement.lock'))
            end
        end
        death_scene=boss_win
        if death_scene then ctx.lock_scene() else ctx.clean() end
        next_save=control+(death_scene and 24 or 1)
        return true
    end
    function api.at_deadline()
        if phase~='battle' or ctx.tick()<limit then return false end
        if not expedition then return api.finish('win') end
        if not field_closed then
            field_closed=true
            ctx.end_field()
        end
        if ctx.pending_rewards and ctx.pending_rewards() then return false end
        set_phase('boss')
        ctx.enter_boss()
        ctx.record('EXPEDITION_BOSS_ENTER',('match=%s limit=%d kills=%d'):format(match,limit,kills))
        return true
    end

    -- The owner can confirm the same attempt after its acknowledgement timer expires.
    -- An accepted retry changes the state immediately and supersedes the previous attempt.
    y3.sync.onSync('mifa_training_save_ack',function(data,source)
        if type(data)~='table' or not source or data.match~=match then return end
        local id=source:get_id()
        local s=saves[id]
        if not s or s.attempt~=data.attempt or not ctx.online(id) then return end
        local code=data.status
        local success=code=='submitted' or code=='already_present'
        local late=success and s.status=='failed' and s.error=='timeout' and (phase=='saving' or phase=='result')
        if not late and (phase~='saving' or s.status~='saving') then return end
        if success then
            s.status,s.error='saved',nil
        elseif code=='read_failed' or code=='write_failed' or code=='upload_failed' or code=='readback_mismatch'
            or code=='conflict' or code=='invalid' or code=='save_error' or code=='invalid_profile' then
            s.status,s.error='failed',code
        else return end
        ctx.record('TRAINING_SAVE',('match=%s player=%d attempt=%d status=%s code=%s%s')
            :format(match,id,s.attempt,s.status,code,late and ' late=1' or '')
            ..Trace.fields(ctx,('ack.p%d.a%d.%s'):format(id,s.attempt,s.status),
                account and code=='submitted' and ('credit.p'..id) or ('save.p%d.a%d'):format(id,s.attempt))
            ..(account and code=='already_present' and (' stored_credit_id=credit.p'..id) or ''))
    end)
    local function send(id,s)
        s.status,s.attempt,s.deadline='saving',s.attempt+1,control+ACK_TIMEOUT
        local backend=ctx.save_backend
        if fault then
            backend={read=Store.native.read,write=Store.native.write,upload=Store.native.upload}
            backend[fault]=function() error('injected_training_'..fault,0) end
        end
        -- These native slot operations are marked must_sync by the Y3 SDK.
        local called,ok,code
        local request_message_id=('save.p%d.a%d'):format(id,s.attempt)
        ctx.record('TRAINING_SAVE_REQUEST',('match=%s player=%d attempt=%d'):format(match,id,s.attempt)
            ..Trace.fields(ctx,request_message_id,'settlement.p'..id))
        if account then called,ok,code=pcall(account.settle,id,results[id],request_message_id)
        else called,ok,code=pcall(Store.submit,ctx.player(id),results[id],backend) end
        fault=nil
        if not called then code='save_error' end
        if not ok and code~='read_failed' and code~='write_failed' and code~='upload_failed' and code~='readback_mismatch'
            and code~='conflict' and code~='invalid' and code~='invalid_profile' then code='save_error' end
        local msg={match=match,attempt=s.attempt,status=code}
        y3.player.with_local(function(owner)
            if owner:get_id()==id then
                if ctx.test then
                    ctx.record('TRAINING_ACK_SENT',('match=%s player=%d attempt=%d code=%s')
                        :format(match,id,s.attempt,code))
                end
                y3.sync.send('mifa_training_save_ack',msg)
            end
        end)
    end
    function api.control_step()
        control=control+1
        if account and phase=='prepare' then account.step() end
        if ctx.roles and phase=='prepare' then ctx.roles.step() end
        if phase=='confirm' and control>=next_save then
            if death_scene then ctx.clean(); death_scene=false end
            set_phase('saving')
            next_save=control+1
        elseif phase=='saving' and control>=next_save then
            local waiting=false
            for id=1,4 do
                local s=saves[id]
                if s then
                    if not ctx.online(id) then s.status='left'
                    elseif s.status=='pending' then send(id,s)
                    elseif s.status=='saving' and control>=s.deadline then
                        s.status,s.error='failed','timeout'
                        ctx.record('TRAINING_SAVE',('match=%s player=%d attempt=%d status=failed code=timeout')
                            :format(match,id,s.attempt))
                    end
                    if s.status=='saving' or s.status=='pending' then waiting=true end
                end
            end
            if not waiting then set_phase('result') end
        end
    end
    function api.request(id,round,action,attempt)
        if type(id)~='number' or id<1 or id>4 or round~=ctx.round() or not ctx.online(id) then return false end
        if action=='start' and phase=='prepare' and host()==id and (not account or account.ready()) then
            local function depart()
                if phase~='prepare' or not host() or (account and not account.ready()) then return end
                set_phase('battle')
                if account then account.depart() end
                ctx.start()
            end
            if ctx.roles then return ctx.roles.start(depart) end
            depart()
        elseif action=='return' and phase=='result' and can_return() and host()==id then
            prepare()
        elseif action=='retry' and (phase=='result' or phase=='saving') then
            local s=saves[id]
            if not s or s.status~='failed' or attempt~=s.attempt then return false end
            s.status,s.error='pending',nil
            if phase~='saving' then set_phase('saving') end
            next_save=control+1
        else return false end
        return true
    end
    if ctx.test then
        function api.test_fail_once(step)
            step=step or 'upload'
            assert(step=='write' or step=='upload')
            fault=step
        end
    end
    return api
end

return Training
