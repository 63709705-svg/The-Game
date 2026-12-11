-- Synchronized prepare-page operations. The build used in combat is frozen at departure.
local Account=require 'mifa_account'
local Trace=require 'mifa_event_trace'
local RelicQuests=require 'mifa_relic_quests'
local Session={}
local retryable_quest={read_failed=true,write_failed=true,readback_mismatch=true,upload_failed=true}

function Session.new(ctx)
    local api={}
    local seats,seal_success={},false
    local pending_moves,pending_reads={},{}
    local pending_quests={}
    local handoff,initial_recovery,recovery_delay
    local handoff_status,awaiting_witness={},{}
    if ctx.settlement_handoff then
        local key=Account.key(ctx.profile_key)..'J'
        local storage=ctx.backend or Account.native
        -- Fault instrumentation may wrap account writes while keeping native reads.
        -- Both writer and cold reader must use the same private journal slot.
        if storage.read==Account.native.read and not storage.handoff_read then storage=Account.native end
        local read=storage.handoff_read or storage.read
        local write=storage.handoff_write or storage.write
        local claims={}
        handoff=require('mifa_settlement_handoff').new{
            player=ctx.player,online=ctx.online,
            read=function(id) return read(ctx.player(id),key) end,
            write=function(id,raw) return write(ctx.player(id),key,raw) end,
            upload=function(id) return storage.upload(ctx.player(id)) end,
            credit=function(id,p,original_seat)
                local seat=seats[id]
                local ok,status,profile=seat.store.recover_sealed(p,original_seat)
                if ok then
                    if ctx.first_move_guide then profile.first_move_done=seat.first_move_done==true end
                    seat.profile=profile
                end
                return ok,status
            end,
            log=function(action,id,code,match,origin)
                if code=='awaiting_witness' then
                    awaiting_witness[id]=awaiting_witness[id] or {}
                    awaiting_witness[id][match]=true
                elseif action=='recover' and retryable_quest[code] then
                    handoff_status[id]='recovery_retry'
                elseif code=='handoff_full' or code=='handoff_io' or
                    code=='identity_mismatch' or code=='handoff_conflict' then handoff_status[id]=code
                elseif code=='reserved' or code=='unchanged' or code=='submitted' or code=='already_present' then
                    handoff_status[id]=nil
                end
                ctx.record('ACCOUNT_HANDOFF',('action=%s seat=%d origin=%s match=%s code=%s')
                    :format(action,id,tostring(origin or '-'),match or '-',code))
            end,
            request_ack=function(id,match,origin,party)
                claims[id]=claims[id] or {}
                claims[id][match]={origin=origin,party=party,owner=ctx.player(id)}
                y3.player.with_local(function(player)
                    if player:get_id()==id then
                        y3.sync.send('mifa_handoff_claim_ack',{match=match,origin=origin})
                    end
                end)
            end,
        }
        y3.sync.onSync('mifa_handoff_claim_ack',function(data,source)
            if type(data)~='table' or type(data.match)~='string' or not source then return end
            local id=source:get_id()
            local claim=claims[id] and claims[id][data.match]
            if not claim or claim.origin~=data.origin or claim.owner~=source or not ctx.online(id) then return end
            if handoff.ack_claim(id,data.match,claim.origin,claim.party) then
                claims[id][data.match]=nil
                if awaiting_witness[id] then awaiting_witness[id][data.match]=nil end
                handoff_status[id]=nil
            end
        end)
        initial_recovery,recovery_delay=true,0
    end
    function api.reserve_match(match)
        if handoff then return handoff.reserve(match) end
        return true
    end
    function api.seal_match(match,results)
        if handoff then return handoff.seal(match,results) end
        return true
    end
    function api.ack_match(match,id)
        if handoff then return handoff.ack(match,id) end
        return true
    end
    local move_key='Move1'..(ctx.profile_key or '')
    local fail_read=ctx.test_recovery
    local fail_purchase_upload=ctx.test_recovery
    local function log(id,action,code,s,trace)
        local p=s.profile
        ctx.record('ACCOUNT_OPERATION',('seat=%d action=%s status=%s balance=%s rank=%s hunt=%s revision=%s')
            :format(id,action,code,p and p.balance or '-',p and p.rank or '-',
                p and tostring(p.hunt_unlocked) or '-',p and p.revision or '-')..(trace or ''))
    end
    local function move_error(id,action,detail)
        ctx.record('ACCOUNT_SAVE_ERROR',('seat=%d action=%s slot=3 detail=%s'):format(id,action,tostring(detail):gsub('[\r\n]+',' ')))
    end
    local function move_value(id)
        local flags=y3.save_data.load_table(ctx.player(id),3,true)
        local value=flags[move_key]
        assert(value==nil or type(value)=='boolean','invalid first move flag')
        return value,flags
    end
    local function load_move(id)
        local s=seats[id]
        local ok,value=pcall(move_value,id)
        if ok then
            s.move_loaded,s.first_move_done=true,value==true and pending_moves[id]==nil
            pending_reads[id]=nil
            if s.profile then s.profile.first_move_done=s.first_move_done end
        else
            pending_reads[id]=100
            move_error(id,'load_first_move',value)
        end
    end
    function api.prepare()
        seats,seal_success,pending_reads={},false,{}
        for _,id in ipairs(ctx.roster()) do
            local s={status='loading',job='load',delay=1}
            local backend=ctx.backend
            if ctx.test_recovery then
                backend={write=Account.native.write,training=Account.native.training,read=function(player,key)
                    if fail_read then fail_read=false;error('test_account_read') end
                    return Account.native.read(player,key)
                end,upload=function(player)
                    if fail_purchase_upload and s.status=='saving' then fail_purchase_upload=false;error('test_account_upload') end
                    return Account.native.upload(player)
                end}
            end
            s.store=Account.open(ctx.player(id),backend,ctx.profile_key,ctx.relic_quests)
            seats[id]=s
        end
    end
    local function save_first_move(id)
        local s=seats[id]
        -- An independent native slot keeps tutorial progress writable if slot 2 is full.
        local stage='read_failed'
        local ok,code=pcall(function()
            local value,flags=move_value(id)
            if not value then
                stage='write_failed'
                flags[move_key]=true
                stage='readback_mismatch'
                assert(flags[move_key]==true,'native first move flag missing after setter')
            end
            stage='upload_failed'
            ctx.player(id):upload_save_data()
            return value and 'already_present' or 'submitted'
        end)
        if ok then
            s.move_loaded,s.first_move_done=true,true
            if s.profile then s.profile.first_move_done=true end
            pending_moves[id]=nil
        else
            move_error(id,'first_move',code)
            code=stage
            pending_moves[id]=100 -- Retry in five seconds of control time, including during a choice.
        end
        log(id,'first_move',code,s)
    end
    function api.needs_first_move(id)
        local s=seats[id]
        return s~=nil and s.profile~=nil and s.move_loaded==true and not s.first_move_done and pending_moves[id]==nil
    end
    function api.first_move_done(id)
        return seats[id] and seats[id].first_move_done==true
    end
    function api.complete_first_move(id)
        if not api.needs_first_move(id) or not ctx.online(id) or ctx.phase()~='battle' then return false end
        save_first_move(id)
        return true
    end
    function api.retry_first_moves()
        if not next(pending_moves) and not next(pending_reads) then return end
        for id=1,4 do
            local ticks=pending_moves[id]
            if ticks then
                if ticks>0 then pending_moves[id]=ticks-1
                elseif seats[id] and ctx.online(id) then save_first_move(id) end
            end
            ticks=pending_reads[id]
            if ticks then
                if not seats[id] or not ctx.online(id) then pending_reads[id]=nil
                elseif ticks>0 then pending_reads[id]=ticks-1
                else load_move(id) end
            end
        end
    end
    local function profiles_ready()
        for id,s in pairs(seats) do
            if ctx.online(id) and s.status~='ready' then return false end
        end
        return true
    end
    function api.step()
        for id=1,4 do
            local s=seats[id]
            if s and s.job and s.delay>0 then s.delay=s.delay-1
            elseif s and s.job then
                local action=s.job
                s.job=nil
                local ok,code,p
                if action=='load' then ok,code,p=s.store.load()
                else ok,code,p=s.store.buy(s.nonce,s.rank,'prepare',s.study) end
                if ctx.first_move_guide and p then
                    if action=='load' and not s.move_loaded then load_move(id) end
                    p.first_move_done=s.first_move_done==true
                end
                if ok then
                    s.profile,s.status,s.error=p,'ready',nil
                elseif action=='buy' and p and (code=='stale_rank' or code=='insufficient' or code=='max_rank') then
                    s.profile,s.status,s.error=p,'ready',code
                else
                    local uncertain=code=='conflict' or code=='invalid_profile' or code=='invalid'
                    s.status=(action=='load' or uncertain) and 'load_failed' or 'purchase_failed'
                    s.error=code
                end
                log(id,action,code,s)
            end
        end
        if initial_recovery and profiles_ready() then
            if recovery_delay>0 then recovery_delay=recovery_delay-1
            elseif handoff.recover() then initial_recovery=false
            else recovery_delay=100 end
        end
    end
    function api.ready()
        return not initial_recovery and profiles_ready()
    end
    function api.boss_unlocked(id)
        local s=seats[id]
        if not s or not s.profile then return false end
        if s.profile.boss_cleared then return true end
        if s.historical_win==nil then
            local ok,won=pcall(s.store.historical_boss_clear)
            if not ok then ctx.record('BOSS_POOL_HISTORY_ERROR','seat='..id);return false end
            s.historical_win=won
        end
        return s.historical_win
    end
    function api.snapshot(id)
        local s=seats[id]
        if s then return {status=s.status,error=s.error,profile=s.profile,seal_success=seal_success,
            handoff_status=handoff_status[id] or (awaiting_witness[id] and next(awaiting_witness[id]) and 'awaiting_witness')} end
    end
    local function apply_quest(id,receipt,events)
        local s=seats[id]
        local ok,status,p,detail=s.store.quest_event(receipt,events)
        if p and ok then
            if ctx.first_move_guide then p.first_move_done=s.first_move_done==true end
            s.profile=p
        end
        if status~='unmatched' then
            local granted=p and p.receipt and p.receipt.granted
            ctx.record('ACCOUNT_RELIC_QUEST',('seat=%d receipt=%s status=%s granted=%s revision=%s')
                :format(id,tostring(receipt),status,granted and #granted>0 and table.concat(granted,',') or 'none',
                    s.profile and s.profile.revision or '-'))
        end
        return ok,status,p,detail
    end
    -- Only trusted, synchronized gameplay code submits personal facts. A player cannot select a reward ID.
    function api.quest_event(id,receipt,events)
        local s=seats[id]
        if not s or not ctx.online(id) or s.status~='ready' then return false,'not_ready' end
        local phase=ctx.phase()
        if phase~='battle' and phase~='prepare' then return false,'wrong_phase' end
        for _,q in ipairs(pending_quests) do
            if q.seat==id and q.receipt==receipt then
                local names=RelicQuests.names(events)
                if not names or table.concat(names,'|')~=table.concat(q.events,'|') then return false,'conflict' end
                return false,'queued'
            end
        end
        local ok,status,p,detail=apply_quest(id,receipt,events)
        if not ok and retryable_quest[status] then
            pending_quests[#pending_quests+1]={seat=id,player=ctx.player(id),receipt=receipt,events=RelicQuests.names(events),delay=100}
        end
        return ok,status,p,detail
    end
    function api.retry_quest_events()
        local i=1
        while i<=#pending_quests do
            local q=pending_quests[i]
            local s=seats[q.seat]
            local done=false
            if not ctx.online(q.seat) or ctx.player(q.seat)~=q.player then
                ctx.record('ACCOUNT_RELIC_QUEST',('seat=%d receipt=%s status=left granted=none'):format(q.seat,q.receipt))
                done=true
            elseif q.delay>0 then q.delay=q.delay-1
            elseif s and s.status=='ready' then
                local ok,status=apply_quest(q.seat,q.receipt,q.events)
                done=ok or not retryable_quest[status]
                q.delay=100
            end
            if done then table.remove(pending_quests,i) else i=i+1 end
        end
    end
    function api.request(id,round,action,nonce,revision)
        local s=seats[id]
        if not s or not ctx.online(id) or ctx.phase()~='prepare' or round~=ctx.round() then return false,'wrong_phase' end
        if action=='retry_profile' then
            if s.status=='load_failed' then s.job,s.status='load','loading'
            elseif s.status=='purchase_failed' then s.job,s.status='buy','saving'
            else return false,'unavailable' end
        elseif Account.purchase_actions[action] then
            local p=s.profile
            if s.status~='ready' or not p or revision~=p.revision then return false,'stale' end
            local study=Account.purchase_actions[action]
            local def=Account.studies[study]
            local rank=p[def.field]
            local price=def.prices[rank+1]
            if not price then return false,'max_rank' end
            if p.balance<price then return false,'insufficient' end
            if type(nonce)~='string' or #nonce==0 or #nonce>128 or not nonce:match('^[%w_.%-]+$') then return false,'invalid' end
            s.nonce,s.rank,s.study,s.job,s.status=nonce,rank,study,'buy','saving'
        else return false,'invalid' end
        s.error=nil
        s.delay=6
        ctx.record('ACCOUNT_QUEUED',('seat=%d action=%s round=%d'):format(id,action,round))
        return true
    end
    function api.depart()
        for _,id in ipairs(ctx.roster()) do
            if ctx.online(id) then
                local s=seats[id]
                local p=s.profile
                local hero=ctx.hero(id)
                s.hunt=p.hunt_unlocked
                hero.build.locked_relics=s.store.locked_relics(p)
                hero.build.permanent_rank=p.rank
                hero.build.permanent_pull_percent=p.pull_percent
                hero.build.reroll_allowance=p.rerolls
                hero.build.banish_allowance=p.banishes
                hero.build.pin_allowance=p.pins
                local gain=p.health_bonus-(hero.build.permanent_health or 0)
                if gain~=0 then
                    local hp=hero.unit:get_hp()
                    hero.unit:add_attr('最大生命',gain,'增益')
                    hero.unit:set_hp(math.min(hero.unit:get_attr('最大生命'),hp+gain))
                    hero.build.permanent_health=p.health_bonus
                    if ctx.health_changed then ctx.health_changed(hero) end
                end
                local stats=ctx.stats(hero)
                ctx.record('ACCOUNT_DEPART',('seat=%d rank=%d permanent=%d local_percent=%.2f base=%.2f damage=%.3f hunt=%d balance=%d rerolls=%d banishes=%d pins=%d')
                    :format(id,p.rank,stats.permanent_percent,stats.local_percent,stats.base_damage,stats.damage,s.hunt and 1 or 0,
                        p.balance,p.rerolls,p.banishes,p.pins))
            end
        end
    end
    function api.imprint(id,option)
        return option~='AU_009' or (seats[id] and seats[id].hunt==true)
    end
    function api.seal_completed() seal_success=true end
    function api.attach(result)
        result.seal_success=seal_success
        result.account_base,result.account_bonus,result.account_total=Account.payout(result.outcome,seal_success)
        result.reward=result.account_total
    end
    function api.settle(id,result,request_message_id)
        local s=seats[id]
        local ok,code,p,detail=s.store.settle(result)
        if not ok then ctx.record('ACCOUNT_SAVE_ERROR',('seat=%d code=%s detail=%s'):format(id,code,tostring(detail))) end
        if ok then
            if ctx.first_move_guide then p.first_move_done=s.first_move_done==true end
            s.profile=p
        end
        local trace
        if ok then
            local credit='credit.p'..id
            if code=='submitted' then
                trace=Trace.fields(ctx,credit,request_message_id or ('settlement.p'..id),result.match_id)
            else
                trace=(' replay_of=%s match_id=%s'):format(credit,result.match_id)
            end
        end
        log(id,'settle',code,s,trace)
        return ok,code
    end
    return api
end
return Session
