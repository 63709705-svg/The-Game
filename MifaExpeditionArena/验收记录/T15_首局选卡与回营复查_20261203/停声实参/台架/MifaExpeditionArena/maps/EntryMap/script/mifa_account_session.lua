-- Synchronized prepare-page operations. The build used in combat is frozen at departure.
local Account=require 'mifa_account'
local Session={}

function Session.new(ctx)
    local api={}
    local seats,seal_success={},false
    local fail_read=ctx.test_recovery
    local fail_purchase_upload=ctx.test_recovery
    local function log(id,action,code,s)
        local p=s.profile
        ctx.record('ACCOUNT_OPERATION',('seat=%d action=%s status=%s balance=%s rank=%s hunt=%s revision=%s')
            :format(id,action,code,p and p.balance or '-',p and p.rank or '-',
                p and tostring(p.hunt_unlocked) or '-',p and p.revision or '-'))
    end
    function api.prepare()
        seats,seal_success={},false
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
            s.store=Account.open(ctx.player(id),backend,ctx.profile_key)
            seats[id]=s
        end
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
                else ok,code,p=s.store.buy(s.nonce,s.rank,'prepare') end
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
    end
    function api.ready()
        for id,s in pairs(seats) do
            if ctx.online(id) and s.status~='ready' then return false end
        end
        return true
    end
    function api.snapshot(id)
        local s=seats[id]
        if s then return {status=s.status,error=s.error,profile=s.profile,seal_success=seal_success} end
    end
    function api.request(id,round,action,nonce,revision)
        local s=seats[id]
        if not s or not ctx.online(id) or ctx.phase()~='prepare' or round~=ctx.round() then return false,'wrong_phase' end
        if action=='retry_profile' then
            if s.status=='load_failed' then s.job,s.status='load','loading'
            elseif s.status=='purchase_failed' then s.job,s.status='buy','saving'
            else return false,'unavailable' end
        elseif action=='buy' then
            local p=s.profile
            if s.status~='ready' or not p or revision~=p.revision then return false,'stale' end
            if p.rank>=p.max_rank then return false,'max_rank' end
            if p.balance<p.next_cost then return false,'insufficient' end
            if type(nonce)~='string' or #nonce==0 or #nonce>128 or not nonce:match('^[%w_.%-]+$') then return false,'invalid' end
            s.nonce,s.rank,s.job,s.status=nonce,p.rank,'buy','saving'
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
                hero.build.permanent_rank=p.rank
                local stats=ctx.stats(hero)
                ctx.record('ACCOUNT_DEPART',('seat=%d rank=%d permanent=%d local_percent=%.2f base=%.2f damage=%.3f hunt=%d balance=%d')
                    :format(id,p.rank,stats.permanent_percent,stats.local_percent,stats.base_damage,stats.damage,s.hunt and 1 or 0,p.balance))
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
    function api.settle(id,result)
        local s=seats[id]
        local ok,code,p,detail=s.store.settle(result)
        if not ok then ctx.record('ACCOUNT_SAVE_ERROR',('seat=%d code=%s detail=%s'):format(id,code,tostring(detail))) end
        if ok then s.profile=p end
        log(id,'settle',code,s)
        return ok,code
    end
    return api
end
return Session
