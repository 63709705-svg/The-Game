-- Each account publishes its balance, research, unlock and latest operation with a single slot-2 setter.
-- Before the next operation replaces that head, its immutable receipt is indexed under its own key.
local json=require 'y3.tools.json'
local Meta={slot=2,version=2,max_rank=5}
local percents={0,7,12,15,20,25}
local prices={100,150,200,250,300}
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
local function read_native(p,key)
    local slot=y3.save_data.load_table(p,Meta.slot,true)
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
local function write_native(p,key,raw)
    local slot=y3.save_data.load_table(p,Meta.slot,true)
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
    read=read_native,
    write=write_native,
    upload=function(p) p:upload_save_data() end,
    training=function(p,id)
        local old=require 'mifa_training_save'
        local ok,raw,why=old.read(p,id)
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
local function escape(id)
    return (id:gsub('[Z_.:%-]',{Z='ZZ',['_']='Zu',['.']='Zd',[':']='Zc',['-']='Zh'}))
end
local function index_key(root,op,id)
    return root..(op=='settle' and 'M' or 'P')..escape(id)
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
        or type(s.migrated)~='boolean' then return false end
    if s.last_op then
        local o=s.last_op
        if type(o)~='table' or o.kind~='settle' and o.kind~='buy' or not token(o.id) or type(o.signature)~='string' then return false end
    elseif s.revision~=0 then return false end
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
        permanent_percent=Meta.percent(s.rank),next_percent=Meta.percent(math.min(5,s.rank+1)),
        next_cost=Meta.price(s.rank),quest_progress=s.hunt_unlocked and 1 or 0,hunt_unlocked=s.hunt_unlocked,
        migrated=s.migrated,last=clone(s.last),receipt=clone(receipt)}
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
function Meta.open(player,backend,ns)
    assert(player and integer(player:get_id(),1,4),'invalid native player')
    backend=backend or Meta.native
    local root=prefix(ns)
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
        return s,'loaded',nil,raw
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
    local function lookup(s,kind,id,signature)
        if s.last_op and s.last_op.kind==kind and s.last_op.id==id then
            if s.last_op.signature~=signature then return true,false,'conflict',nil,'reused_operation' end
            return true,acknowledged(s,s.last_op.receipt)
        end
        local got,raw,why=read(index_key(root,kind,id))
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
    local function commit(s,raw,op)
        if s.revision>=LIMIT then return false,'invalid_profile',nil,'revision_overflow' end
        local old=s.last_op
        if old then
            local k=index_key(root,old.kind,old.id)
            local encoded=json.encode(old)
            local got,stored,why=read(k)
            if not got then return false,stored,nil,why end
            if stored~=nil and stored~=encoded then return false,'conflict',nil,'receipt_index' end
            if not stored then
                local ok,code,err=write(k,encoded)
                if not ok then return false,code,nil,err end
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
    function api.settle(p)
        local sig=settle_signature(p,player:get_id())
        if not sig then return false,'invalid',nil,'payload' end
        local s,code,why,raw=read_state()
        if not s then return false,code,nil,why end
        local seen,ok,status,result,detail=lookup(s,'settle',p.match_id,sig)
        if seen then return ok,status,result,detail end
        if backend.training then
            local got,legacy=pcall(backend.training,player,p.match_id)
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
        s.last=reward
        return commit(s,raw,{kind='settle',id=p.match_id,signature=sig,receipt=reward})
    end
    function api.buy(id,expected_rank,phase)
        if phase~='prepare' then return false,'wrong_phase' end
        if not token(id) or not integer(expected_rank,0,5) then return false,'invalid',nil,'purchase' end
        local s,code,why,raw=read_state()
        if not s then return false,code,nil,why end
        local signature='RS_001|'..expected_rank
        local seen,ok,status,result,detail=lookup(s,'buy',id,signature)
        if seen then return ok,status,result,detail end
        if s.rank>=5 then return false,'max_rank',snapshot(s) end
        if s.rank~=expected_rank then return false,'stale_rank',snapshot(s) end
        local price=Meta.price(s.rank)
        if s.balance<price then return false,'insufficient',snapshot(s) end
        s.balance,s.rank=s.balance-price,s.rank+1
        return commit(s,raw,{kind='buy',id=id,signature=signature,receipt={id=id,study='RS_001',
            cost=price,from_rank=expected_rank,to_rank=s.rank}})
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
        ok=pcall(backend.write,player,key,raw)
        if not ok then return false,'write_failed' end
    end
    ok,current=pcall(backend.read,player,key)
    if not ok or current~=raw then return false,'readback_mismatch' end
    if not pcall(backend.upload,player) then return false,'upload_failed' end
    return true,'seeded'
end
return Meta
