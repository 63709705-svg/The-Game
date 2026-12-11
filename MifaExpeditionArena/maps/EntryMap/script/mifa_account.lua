-- Each account publishes its balance, research, unlock and latest operation with a single head setter.
-- Before the next operation replaces that head, index its exact receipt individually or on an archive page.
local json=require 'y3.tools.json'
local RelicQuests=require 'mifa_relic_quests'
local Archive=require 'mifa_receipt_archive'
local Meta={slot=2,version=2,max_rank=5}
local percents={0,7,12,15,20,25}
local prices={100,150,200,250,300}
Meta.studies={
    RS_001={name='锋研',action='buy',field='rank',prices=prices},
    RS_002={name='引屑研',action='buy_pull',field='pull_rank',prices={100},percent=20},
    RS_004={name='生息研',action='buy_health',field='health_rank',prices={100},health=150},
    -- Only rank one's base price is documented. Later prices stay closed.
    RS_014={name='重择研',action='buy_reroll',field='reroll_rank',prices={250},counts={1}},
    RS_018={name='弃择研',action='buy_banish',field='banish_rank',prices={300},counts={1}},
    RS_019={name='留择研',action='buy_pin',field='pin_rank',prices={300},counts={1}},
}
Meta.purchase_actions={}
for id,study in pairs(Meta.studies) do Meta.purchase_actions[study.action]=id end
local LIMIT=9007199254740991

function Meta.percent(rank) return percents[rank+1] end
function Meta.price(rank) return prices[rank+1] or 0 end
function Meta.payout(outcome,seal)
    local base=outcome=='win' and 100 or outcome=='loss' and 40
    if not base or type(seal)~='boolean' then return nil end
    local bonus=seal and 60 or 0
    return base,bonus,base+bonus
end

local function hash(s)
    local h=2166136261
    for i=1,#s do h=((h~s:byte(i))*16777619)&0xffffffff end
    return ('%08x'):format(h)
end

-- Y3's real-time table limits each string value to 128 bytes. Keep small legacy
-- JSONs inline. Longer values publish an inactive bank only after every chunk is
-- present; killing the process during a write leaves the preceding bank readable.
local chunk_bytes=112
local function chunk_key(key,bank,i)
    return 'C'..bank..i..'K'..key
end
local function read_native(p,key,slot_id)
    local slot=y3.save_data.load_table(p,slot_id,true)
    local pointer=slot[key]
    if type(pointer)~='string' or pointer:sub(1,2)~='W2' then return pointer end
    local bank,count,digest=pointer:match('^W2([AB])(%d+)H(%x%x%x%x%x%x%x%x)$')
    count=tonumber(count)
    assert(bank and count and count>=1 and count<=65535,'invalid account manifest')
    local chunks={}
    for i=1,count do
        local v=slot[chunk_key(key,bank,i)]
        assert(type(v)=='string','missing account chunk')
        chunks[i]=v
    end
    local raw=table.concat(chunks)
    assert(hash(raw)==digest,'account chunk checksum mismatch')
    return raw
end
local function write_native(p,key,raw,slot_id)
    local slot=y3.save_data.load_table(p,slot_id,true)
    if #raw<=chunk_bytes then slot[key]=raw;return end
    local old=slot[key]
    local bank=type(old)=='string' and old:sub(1,3)=='W2A' and 'B' or 'A'
    local first,count=1,0
    while first<=#raw do
        local last=math.min(#raw,first+chunk_bytes-1)
        -- The native boundary accepts valid UTF-8 strings, including legacy field values.
        while last<#raw and raw:byte(last+1)&0xc0==0x80 do last=last-1 end
        assert(last>=first and count<65535,'invalid account chunk length')
        count=count+1
        local k,v=chunk_key(key,bank,count),raw:sub(first,last)
        slot[k]=v
        assert(slot[k]==v,'account chunk write mismatch')
        first=last+1
    end
    slot[key]=('W2%s%dH%s'):format(bank,count,hash(raw))
end
Meta.native={
    read=function(p,key)return read_native(p,key,Meta.slot) end,
    write=function(p,key,raw)return write_native(p,key,raw,Meta.slot) end,
    handoff_read=function(p,key)return read_native(p,key,3) end,
    handoff_write=function(p,key,raw)return write_native(p,key,raw,3) end,
    archive_slot=function(p)return y3.save_data.load_table(p,Meta.slot,true) end,
    upload=function(p) p:upload_save_data() end,
    training=function(p,id,original_seat)
        local old=require 'mifa_training_save'
        local ok,raw,why=old.read(p,id,nil,original_seat)
        if not ok then error(tostring(raw)..' '..tostring(why),0) end
        if raw~=nil then return assert(old.decode(raw),'invalid historical training receipt') end
    end,
}
local function integer(n,min,max)
    return math.type(n)=='integer' and n>=min and n<=max
end
local function token(id)
    return type(id)=='string' and #id>0 and #id<=160 and id:match('^[%w_.:%-]+$')~=nil
end
local function match(id)
    return token(id) and id:match('^[%w_.%-]+%.r[1-9]%d*$')~=nil
end
local function test_namespace(name)
    return type(name)=='string' and #name>=33 and #name<=41 and name:sub(1,1)=='T' and
        name:sub(2,33):match('^[0-9a-f]+$') and name:sub(34):match('^%w*$')
end
local function prefix(ns)
    ns=ns or 'profile'
    assert(ns=='profile' or test_namespace(ns),'invalid account namespace')
    return 'A'..#ns..'N'..ns
end
function Meta.key(ns) return prefix(ns)..'H' end

-- Real accounts have their own 500-key budget. Keep the legacy table intact and
-- publish its head last, so an interrupted first load can repeat the copy.
local function personal_backend()
    local slot_id=4
    local root=prefix('profile')
    local head=root..'H'
    local ready,copy_needs_upload=false,false
    local function ensure_slot(player)
        if ready then return end
        local target=y3.save_data.load_table(player,slot_id,true)
        if target[head]==nil then
            local legacy=y3.save_data.load_table(player,Meta.slot,true)
            local old_head=legacy[head]
            if old_head~=nil then
                local keys=y3.proxy and y3.proxy.raw(legacy) or legacy
                for key in pairs(keys) do
                    local logical=type(key)=='string' and (key:match('^C[AB]%d+K(.+)$') or key)
                    if logical and logical:sub(1,#root)==root and key~=head then
                        local value=legacy[key]
                        if target[key]~=value then target[key]=value end
                        assert(target[key]==value,'personal account copy mismatch')
                    end
                end
                assert(legacy[head]==old_head,'legacy account changed during copy')
                copy_needs_upload=true
                target[head]=old_head
                assert(target[head]==old_head,'personal account head copy mismatch')
            end
        end
        if copy_needs_upload then player:upload_save_data() end
        ready=true
    end
    return {
        read=function(p,k) ensure_slot(p);return read_native(p,k,slot_id) end,
        write=function(p,k,v) ensure_slot(p);write_native(p,k,v,slot_id) end,
        archive_slot=function(p) ensure_slot(p);return y3.save_data.load_table(p,slot_id,true) end,
        upload=Meta.native.upload,training=Meta.native.training,
    }
end

-- Cold-read tests share the training slot using a dedicated namespace. No default profile keys are accessible.
function Meta.test_native(ns)
    assert(test_namespace(ns),'expected isolated account namespace')
    local root=prefix(ns)
    local function scoped(key)
        assert(type(key)=='string' and key:sub(1,#root)==root,'account key outside the test namespace')
        return key
    end
    return {read=function(p,k)return read_native(p,scoped(k),1) end,
        write=function(p,k,v)return write_native(p,scoped(k),v,1) end,upload=Meta.native.upload}
end
local function encode(state)
    state.checksum=nil
    state.checksum=hash(json.encode(state))
    return json.encode(state)
end
local function parse(raw)
    if type(raw)~='string' then return nil end
    local ok,v=pcall(json.decode,raw)
    return ok and type(v)=='table' and v or nil
end
local function valid_v1(s)
    if s.version~=1 or not integer(s.balance,0,LIMIT) or not integer(s.rank,0,5)
        or type(s.hunt_unlocked)~='boolean' or type(s.paid)~='table' then return false end
    for id,v in pairs(s.paid) do if v~=true or not match(id) then return false end end
    return true
end
local function valid_v2(s)
    if s.version~=2 or type(s.checksum)~='string' or not integer(s.balance,0,LIMIT)
        or not integer(s.rank,0,5) or not integer(s.revision,0,LIMIT) or type(s.hunt_unlocked)~='boolean'
        or type(s.migrated)~='boolean' or not RelicQuests.valid_state(s) then return false end
    if s.boss_cleared~=nil and type(s.boss_cleared)~='boolean' then return false end
    if s.pull_rank~=nil and not integer(s.pull_rank,0,#Meta.studies.RS_002.prices) then return false end
    if s.health_rank~=nil and not integer(s.health_rank,0,#Meta.studies.RS_004.prices) then return false end
    for _,study in pairs(Meta.studies) do
        if study.counts and s[study.field]~=nil and not integer(s[study.field],0,#study.prices) then return false end
    end
    if s.last_op then
        local o=s.last_op
        if type(o)~='table' or not Archive.valid_kind(o.kind)
            or not token(o.id) or type(o.signature)~='string' then return false end
    elseif s.revision~=0 then return false end
    if s.relic_award_pending~=nil then
        local o=s.last_op
        if s.relic_award_pending~=true or type(s.relic_unlocks)~='table' or not o
            or (o.kind~='quest' and o.kind~='quest_migration') or type(o.receipt)~='table'
            or type(o.receipt.granted)~='table' or #o.receipt.granted==0 then return false end
        for _,id in ipairs(o.receipt.granted) do
            if type(id)~='string' or not id:match('^RL_%d%d%d$') then return false end
        end
    end
    local declared=s.checksum
    s.checksum=nil
    local same=hash(json.encode(s))==declared
    s.checksum=declared
    return same
end
local function blank()
    return {version=2,revision=0,balance=0,rank=0,hunt_unlocked=false,migrated=false}
end
local function clone(value)
    return value and json.decode(json.encode(value)) or nil
end
local function snapshot(s,receipt)
    return {version=s.version,revision=s.revision,balance=s.balance,rank=s.rank,max_rank=Meta.max_rank,
        pull_rank=s.pull_rank or 0,pull_percent=(s.pull_rank or 0)*Meta.studies.RS_002.percent,
        health_rank=s.health_rank or 0,health_bonus=(s.health_rank or 0)*Meta.studies.RS_004.health,
        reroll_rank=s.reroll_rank or 0,rerolls=Meta.studies.RS_014.counts[s.reroll_rank] or 0,
        banish_rank=s.banish_rank or 0,banishes=Meta.studies.RS_018.counts[s.banish_rank] or 0,
        pin_rank=s.pin_rank or 0,pins=Meta.studies.RS_019.counts[s.pin_rank] or 0,
        permanent_percent=Meta.percent(s.rank),next_percent=Meta.percent(math.min(5,s.rank+1)),
        next_cost=Meta.price(s.rank),quest_progress=s.hunt_unlocked and 1 or 0,hunt_unlocked=s.hunt_unlocked,
        boss_cleared=s.boss_cleared==true or (s.last and s.last.outcome=='win') or false,
        migrated=s.migrated,last=clone(s.last),receipt=clone(receipt),
        relic_unlocks=clone(s.relic_unlocks) or {},relic_quests=clone(s.relic_quests) or {}}
end
local function defer_grants(s,receipt)
    if #receipt.granted>0 then
        for _,relic in ipairs(receipt.granted) do s.relic_unlocks[relic]=nil end
        s.relic_award_pending=true
    end
end
local function settle_signature(p,seat)
    if type(p)~='table' or p.player_id~=seat or not match(p.match_id) or type(p.seal_success)~='boolean'
        or not ((p.outcome=='win' and p.reason=='boss_defeated') or (p.outcome=='loss' and p.reason=='all_down')) then return end
    for _,k in ipairs({'ticks','kills','personal_kills','level','xp','total_xp'}) do
        if not integer(p[k],0,LIMIT) then return end
    end
    if p.level<1 or p.personal_kills>p.kills or p.xp>p.total_xp then return end
    return table.concat({p.player_id,p.outcome,p.reason,p.ticks,p.kills,p.personal_kills,p.level,p.xp,p.total_xp,p.seal_success and 1 or 0},'|')
end

-- A setter can succeed before readback/upload throws. Never expose that transient head as saved.
-- A new process has no pending flags and reads the actual persisted head from the engine.
local dirty=setmetatable({},{__mode='k'})
function Meta.open(player,backend,ns,quest_defs)
    assert(player and integer(player:get_id(),1,4),'invalid native player')
    backend=backend or ((ns==nil or ns=='profile') and personal_backend() or Meta.native)
    local root=prefix(ns)
    local quests=RelicQuests.compile(quest_defs)
    local head,backup=root..'H',root..'V1'
    local api={key=head,backup_key=backup}
    dirty[player]=dirty[player] or {}
    local pending=dirty[player]
    local function read(k)
        local ok,val=pcall(backend.read,player,k)
        if not ok then return false,'read_failed',tostring(val) end
        return true,val
    end
    local function write(k,v)
        pending[head]=true
        local ok,err=pcall(backend.write,player,k,v)
        if not ok then return false,'write_failed',tostring(err) end
        local loaded,actual,why=read(k)
        if not loaded then return false,actual,why end
        if actual~=v then return false,'readback_mismatch','native value differs' end
        return true
    end
    local function upload()
        local ok,err=pcall(backend.upload,player)
        if not ok then pending[head]=true;return false,'upload_failed',tostring(err) end
        pending[head]=nil
        return true
    end
    local commit
    local function read_state()
        if pending[head] then
            local ok,code,why=upload()
            if not ok then return nil,code,why end
        end
        local ok,raw,why=read(head)
        if not ok then return nil,raw,why end
        if raw==nil then return blank(),'new',nil,nil end
        local s=parse(raw)
        if not s then return nil,'invalid_profile','malformed' end
        if s.version==1 then
            if not valid_v1(s) then return nil,'invalid_profile','legacy_fields' end
            local got,old,detail=read(backup)
            if not got then return nil,old,detail end
            if old~=nil and old~=raw then return nil,'conflict','legacy_backup' end
            if old==nil then
                local wrote,code,err=write(backup,raw)
                if not wrote then return nil,code,err end
            end
            local next_state=blank()
            next_state.balance,next_state.rank,next_state.hunt_unlocked=s.balance,s.rank,s.hunt_unlocked
            next_state.migrated=true
            local next_raw=encode(next_state)
            local wrote,code,err=write(head,next_raw)
            if not wrote then return nil,code,err end
            wrote,code,err=upload()
            if not wrote then return nil,code,err end
            return next_state,'migrated',nil,next_raw
        end
        if not valid_v2(s) then return nil,'invalid_profile','unknown_version_or_checksum' end
        -- The completion receipt is durable before the reward is delivered. A new session
        -- can finish delivery from this exact receipt, even after the quest definition changes.
        if s.relic_award_pending then
            for _,id in ipairs(s.last_op.receipt.granted) do s.relic_unlocks[id]=true end
            s.relic_award_pending=nil
            local loaded,head_now,detail=read(head)
            if not loaded then return nil,head_now,detail end
            if head_now~=raw then return nil,'conflict','profile_changed' end
            raw=encode(s)
            local saved,code,why=write(head,raw)
            if not saved then return nil,code,why end
            saved,code,why=upload()
            if not saved then return nil,code,why end
        end
        local moved=RelicQuests.migrate(s,quests)
        if moved then
            -- Versioned progress and its receipt publish together. A subsequent load sees the
            -- new versions (or resumes a pending grant), so it cannot apply the ratio twice.
            defer_grants(s,moved)
            local op={kind='quest_migration',id='revision.'..(s.revision+1),signature='quest_versions',receipt=moved}
            local saved,status,_,why=commit(s,raw,op)
            if not saved then return nil,status,why end
            local current,code,err,current_raw=read_state()
            return current,current and 'migrated' or code,err,current_raw
        end
        return s,'loaded',nil,raw
    end
    function api.historical_boss_clear()
        if not backend.archive_slot then return false end
        return Archive.has_victory(backend.archive_slot(player),root,function(k) return backend.read(player,k) end,hash)
    end
    function api.load()
        local s,code,why=read_state()
        if not s then return false,code,nil,why end
        return true,code,snapshot(s)
    end
    local function acknowledged(s,receipt)
        local ok,code,why=upload()
        if not ok then return false,code,nil,why end
        return true,'already_present',snapshot(s,receipt)
    end
    local function receipt(kind,id)
        if not backend.archive_slot then return read(Archive.key(root,kind,id)) end
        local ok,value=pcall(function()
            return Archive.lookup(backend.archive_slot(player),root,kind,id,
                function(key)return backend.read(player,key) end,hash)
        end)
        if not ok then return false,'read_failed',tostring(value) end
        return true,value
    end
    local function archive(automatic)
        if not backend.archive_slot then return true,'unchanged' end
        local ok,stats=pcall(function()
            return Archive.compact(backend.archive_slot(player),root,function(key)return backend.read(player,key) end,
                function() backend.upload(player) end,hash,automatic)
        end)
        if not ok then
            pending[head]=true
            return false,'archive_failed',nil,tostring(stats)
        end
        return true,(stats.receipts>0 or stats.removed>0) and 'archived' or 'unchanged',stats
    end
    function api.archive_receipts()
        local s,code,why=read_state()
        if not s then return false,code,nil,why end
        return archive(false)
    end
    local function lookup(s,kind,id,signature)
        if s.last_op and s.last_op.kind==kind and s.last_op.id==id then
            if s.last_op.signature~=signature then return true,false,'conflict',nil,'reused_operation' end
            return true,acknowledged(s,s.last_op.receipt)
        end
        local got,raw,why=receipt(kind,id)
        if not got then return true,false,raw,nil,why end
        if raw~=nil then
            local prior=parse(raw)
            if not prior or prior.kind~=kind or prior.id~=id or prior.signature~=signature then
                return true,false,'conflict',nil,'stored_operation'
            end
            return true,acknowledged(s,prior.receipt)
        end
        if s.migrated and kind=='settle' then
            local loaded,old,detail=read(backup)
            if not loaded then return true,false,old,nil,detail end
            local legacy=parse(old)
            if not legacy or not valid_v1(legacy) then return true,false,'invalid_profile',nil,'legacy_backup' end
            if legacy.paid[id] then return true,acknowledged(s,{match_id=id,legacy=true}) end
        end
        return false
    end
    function commit(s,raw,op)
        if s.revision>=LIMIT then return false,'invalid_profile',nil,'revision_overflow' end
        local maintained,maintenance_code,stats,detail=archive(true)
        if not maintained then return false,maintenance_code,nil,detail end
        local old=s.last_op
        if old then
            local k=Archive.key(root,old.kind,old.id)
            local encoded=json.encode(old)
            local got,stored,why=receipt(old.kind,old.id)
            if not got then return false,stored,nil,why end
            if stored~=nil and stored~=encoded then return false,'conflict',nil,'receipt_index' end
            if not stored then
                local compacted=false
                if stats and stats.pressure then
                    pending[head]=true
                    local ok,value=pcall(function()
                        return Archive.store(backend.archive_slot(player),root,old,hash)
                    end)
                    if not ok then return false,'write_failed',nil,tostring(value) end
                    compacted=value
                end
                if not compacted then
                    local ok,code,err=write(k,encoded)
                    if not ok then return false,code,nil,err end
                end
            end
        end
        -- Synchronized handlers run to completion. Check the original native head again
        -- before replacing it to prevent a stale session snapshot from overwriting progress.
        local read_ok,current,detail=read(head)
        if not read_ok then return false,current,nil,detail end
        if current~=raw then return false,'conflict',nil,'profile_changed' end
        s.last_op=op
        s.revision=s.revision+1
        local ok,code,why=write(head,encode(s))
        if not ok then return false,code,nil,why end
        ok,code,why=upload()
        if not ok then return false,code,nil,why end
        return true,'submitted',snapshot(s,op.receipt)
    end
    local function settle(p,original_seat)
        local sig=settle_signature(p,original_seat)
        if not sig then return false,'invalid',nil,'payload' end
        local s,code,why,raw=read_state()
        if not s then return false,code,nil,why end
        local seen,ok,status,result,detail=lookup(s,'settle',p.match_id,sig)
        if seen then return ok,status,result,detail end
        if backend.training then
            local got,legacy=pcall(backend.training,player,p.match_id,original_seat)
            if not got then return false,'read_failed',nil,tostring(legacy) end
            if legacy then
                for _,k in ipairs({'match_id','player_id','outcome','reason','ticks','kills','personal_kills','level','xp','total_xp'}) do
                    if legacy[k]~=p[k] then return false,'conflict',nil,'historical_training_match' end
                end
                return true,'already_present',snapshot(s,{match_id=p.match_id,legacy=true,training=true})
            end
        end
        local base,bonus,total=Meta.payout(p.outcome,p.seal_success)
        if s.balance>LIMIT-total then return false,'invalid_profile',nil,'balance_overflow' end
        local reward={match_id=p.match_id,outcome=p.outcome,base=base,bonus=bonus,total=total,
            seal_success=p.seal_success,unlocked_now=p.seal_success and not s.hunt_unlocked}
        s.balance=s.balance+total
        s.hunt_unlocked=s.hunt_unlocked or p.seal_success
        if p.outcome=='win' or (s.last and s.last.outcome=='win') then s.boss_cleared=true end
        s.last=reward
        return commit(s,raw,{kind='settle',id=p.match_id,signature=sig,receipt=reward})
    end
    function api.settle(p) return settle(p,player:get_id()) end
    -- Called only after the original seat's private participation ticket matches
    -- an immutable witness record. Seat numbers may change in a later lobby.
    function api.recover_sealed(p,original_seat)
        return settle(p,original_seat)
    end
    function api.locked_relics(profile)
        return RelicQuests.locked(quests,profile.relic_unlocks)
    end
    function api.quest_event(id,events)
        if not token(id) then return false,'invalid',nil,'quest_receipt' end
        local signature,routes=RelicQuests.match(quests,events)
        if not signature then return false,'invalid',nil,'quest_events' end
        if #routes==0 then return true,'unmatched' end
        local s,code,why,raw=read_state()
        if not s then return false,code,nil,why end
        local seen,ok,status,res,detail=lookup(s,'quest',id,signature)
        if seen then return ok,status,res,detail end
        local receipt,err=RelicQuests.apply(s,routes)
        if not receipt then return false,err end
        if #receipt.advanced==0 then return true,'unchanged',snapshot(s,receipt) end
        defer_grants(s,receipt)
        local saved,result,view,detail=commit(s,raw,{kind='quest',id=id,signature=signature,receipt=receipt})
        if not saved or not s.relic_award_pending then return saved,result,view,detail end
        local delivered,delivery,why=read_state()
        if not delivered then return false,delivery,nil,why end
        return true,result,snapshot(delivered,receipt)
    end
    function api.buy(id,expected_rank,phase,study)
        if phase~='prepare' then return false,'wrong_phase' end
        study=study or 'RS_001'
        local def=Meta.studies[study]
        if not def or not token(id) or not integer(expected_rank,0,#def.prices) then return false,'invalid',nil,'purchase' end
        local s,code,why,raw=read_state()
        if not s then return false,code,nil,why end
        local signature=study..'|'..expected_rank
        local seen,ok,status,result,detail=lookup(s,'buy',id,signature)
        if seen then return ok,status,result,detail end
        local rank=s[def.field] or 0
        local price=def.prices[rank+1]
        if not price then return false,'max_rank',snapshot(s) end
        if rank~=expected_rank then return false,'stale_rank',snapshot(s) end
        if s.balance<price then return false,'insufficient',snapshot(s) end
        s.balance,s[def.field]=s.balance-price,rank+1
        return commit(s,raw,{kind='buy',id=id,signature=signature,receipt={id=id,study=study,
            cost=price,from_rank=expected_rank,to_rank=rank+1}})
    end
    return api
end

-- The legacy fixture can only seed an empty, explicitly isolated acceptance profile.
function Meta.seed_legacy(player,ns,fields,backend)
    if not test_namespace(ns) or type(fields)~='table' then return false,'invalid' end
    backend=backend or Meta.native
    local s=clone(fields)
    s.version=1
    if not valid_v1(s) then return false,'invalid' end
    local key=Meta.key(ns)
    local ok,current=pcall(backend.read,player,key)
    if not ok then return false,'read_failed' end
    local raw=json.encode(s)
    if current~=nil and current~=raw then return false,'conflict' end
    if current==nil then
        local why
        ok,why=pcall(backend.write,player,key,raw)
        if not ok then return false,'write_failed',tostring(why) end
    end
    ok,current=pcall(backend.read,player,key)
    if not ok or current~=raw then return false,'readback_mismatch' end
    if not pcall(backend.upload,player) then return false,'upload_failed' end
    return true,'seeded'
end
return Meta
