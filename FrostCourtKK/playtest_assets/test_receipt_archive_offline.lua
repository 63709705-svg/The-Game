local Account=require 'mifa_account'
local Archive=require 'mifa_receipt_archive'
local json=require 'y3.tools.json'
local function copy(t)
    local result={}
    for k,v in pairs(t) do result[k]=v end
    return result
end
local function count(t)
    local n=0
    for _ in pairs(t) do n=n+1 end
    return n
end
local live,disk={},{}
local foreign_reads=0
local step,interrupt,after=0,nil,false
local function change(write)
    step=step+1
    if step==interrupt and not after then error('stopped before write') end
    write()
    if step==interrupt and after then error('stopped after write') end
end
local slot=setmetatable({},{
    __pairs=function()return next,live,nil end,
    __index=function(_,k)
        if k:match('^other') then foreign_reads=foreign_reads+1 end
        return live[k]
    end,
    __newindex=function(_,k,v)
        assert(not v or (type(v)=='string' and #v<=128))
        assert(not v or live[k] or count(live)<500,'slot full')
        change(function()live[k]=v end)
    end})
y3={save_data={load_table=function(_,id)assert(id==2);return slot end},proxy={raw=function()return live end}}
local function player()
    return {get_id=function()return 1 end,upload_save_data=function()change(function()disk=copy(live) end) end}
end
local ns='T'..('a'):rep(32)
local root=Account.key(ns):sub(1,-2)
local backend={read=Account.native.read,write=Account.native.write,upload=Account.native.upload}
local native={read=backend.read,write=backend.write,upload=backend.upload,archive_slot=Account.native.archive_slot}
local defs={{id='q',version=1,event='quest',target=4,relic='RL_015'}}
local p=player()
local function open(b)return Account.open(p,b or native,ns,defs) end
local function expect(expected,ok,code,value,why)
    assert(ok and expected==code,tostring(code)..' '..tostring(why))
    return value
end
local function payload(i)
    local win=i%2==0
    return {player_id=1,match_id='party.Z_0-1.r'..i,outcome=win and 'win' or 'loss',
        reason=win and 'boss_defeated' or 'all_down',ticks=10*i,kills=5,personal_kills=3,
        level=3,xp=i,total_xp=i+1,seal_success=i%3==0}
end
local old=open(backend)
expect('seeded',Account.seed_legacy(p,ns,{balance=600,rank=0,hunt_unlocked=false,paid={['old.r1']=true}},backend))
expect('migrated',old.load())
local history={}
local function submit(method,...)
    local args={...}
    local result=expect('submitted',old[method](table.unpack(args)))
    history[#history+1]={method=method,args=args,receipt=json.encode(result.receipt)}
end
for i=1,15 do
    submit('settle',payload(i))
    if i<=4 then submit('quest_event','goal:'..i,{'quest'}) end
    if i<=2 then submit('buy','study.'..i,i-1,'prepare') end
end
local head=Account.native.read(p,old.key)
local saved=expect('loaded',old.load())
assert(saved.revision==21 and saved.rank==2 and saved.relic_unlocks.RL_015)
local backup=Account.native.read(p,old.backup_key)
-- Preserve extended legacy data and other namespaces, even with similar chunk names.
local extended=Archive.key(root,'buy','study.2')
local extra=json.decode(Account.native.read(p,extended))
extra.receipt.note='opaque historical extension'
Account.native.write(p,extended,json.encode(extra))
for _,op in ipairs(history) do
    if op.args[1]=='study.2' then op.receipt=json.encode(extra.receipt) end
end
local foreign_key='CA1K'..Archive.key(root..'X','settle','unused.r7')
live[foreign_key]='foreign'
for i=1,500-count(live) do live['other'..i]='foreign' end
local original=copy(live)
assert(count(live)==500)
local function restore(f)
    interrupt=nil
    live=copy(f)
    disk=copy(f)
    p=player()
    step=0
    return open()
end
local function replay(store,revision)
    for _,op in ipairs(history) do
        local value=expect('already_present',store[op.method](table.unpack(op.args)))
        assert(value.revision==revision and json.encode(value.receipt)==op.receipt,'historical receipt differs')
    end
    local bad=payload(4)
    bad.kills=6
    local ok,code=store.settle(bad)
    assert(not ok and code=='conflict','different signature accepted')
    assert(Account.native.read(p,old.backup_key)==backup and live[foreign_key]=='foreign')
    for key in pairs(original) do
        if key:match('^other') then assert(live[key]=='foreign') end
    end
end
local store=restore(original)
local stats=expect('archived',store.archive_receipts())
local writes=step
local fully_archived=copy(live)
assert(store.historical_boss_clear(),'a compacted victory must qualify an older profile after a later loss')
assert(stats.receipts==19 and stats.keys_before==500 and stats.keys_after<480 and stats.removed==500-stats.keys_after,
    json.encode(stats))
assert(Account.native.read(p,old.key)==head and Account.native.read(p,extended)==json.encode(extra))
replay(store,saved.revision)
local same=expect('unchanged',open().archive_receipts())
assert(same.receipts==0 and same.keys_after==stats.keys_after)
print(('PASS full slot, %d mixed receipts archived into existing keys: %d -> %d keys; %d keys removed, %d setter/upload boundaries')
    :format(stats.receipts,stats.keys_before,stats.keys_after,stats.removed,writes))

-- Treat each setter/upload as an interruption boundary. New processes may see
-- the last upload, or a newer locally persisted prefix. Both must be recoverable.
for stop=1,writes do
    for _,fail_after in ipairs({false,true}) do
        local interrupted=restore(original)
        interrupt,after=stop,fail_after
        local ok,code=interrupted.archive_receipts()
        assert(not ok and code=='archive_failed')
        local candidates={copy(live),copy(disk)}
        for _,image in ipairs(candidates) do
            local resumed=restore(image)
            replay(resumed,saved.revision)
            local success,status,_,why=resumed.archive_receipts()
            assert(success and (status=='archived' or status=='unchanged'),tostring(why))
            assert(count(live)==stats.keys_after and Account.native.read(p,old.key)==head)
            replay(resumed,saved.revision)
        end
    end
end
print(('PASS %d cold recoveries across every write, removal and upload, before/after; exact old results, conflicts, asset head, v1 backup and foreign keys retained')
    :format(writes*4))

local low=copy(original)
for i=1,55 do low['other'..i]=nil end
store=restore(low)
interrupt,after=writes-1,false
local ok,code=store.archive_receipts()
assert(not ok and code=='archive_failed' and count(live)<450)
store=restore(live)
local debris
for key in pairs(live) do
    if original[key] and not fully_archived[key] then
        assert(not debris,'expected one interrupted cleanup key')
        debris=key
    end
end
assert(debris,'missing interrupted cleanup key')
expect('submitted',store.settle(payload(16)))
assert(live[debris]==nil,'automatic cleanup did not finish below the high water mark')
print('PASS final leftover of interrupted cleanup below 450 recovered by the next ordinary settlement.')

store=restore(original)
for i=1,85 do live['other'..i]=nil end
foreign_reads=0
expect('submitted',store.settle(payload(16)))
assert(foreign_reads==0,'ordinary account operation fetched foreign keys through the native getter')
print('PASS routine settlement at 415 keys performs zero native reads for foreign keys.')

store=restore({})
assert(not store.historical_boss_clear())
assert(not expect('submitted',open(backend).settle(payload(1))).boss_cleared)
assert(expect('submitted',open(backend).settle(payload(2))).boss_cleared)
for i=1,500-count(live) do live['other'..i]='foreign' end
local third=expect('submitted',store.settle(payload(3)))
assert(third.revision==3 and count(live)<500)
assert(third.boss_cleared and expect('loaded',open().load()).boss_cleared)
print('PASS boss pool entitlement survives victory, later loss, cold load and historical receipt compaction')
local first=expect('already_present',store.settle(payload(1)))
assert(first.revision==3 and first.receipt.total==40)
print('PASS even one eligible old index can release room for a fresh payout at 500 keys.')

store=restore(original)
local new=expect('submitted',store.settle(payload(16)))
assert(new.balance==saved.balance+100 and new.rank==saved.rank and new.revision==saved.revision+1 and new.relic_unlocks.RL_015)
store=restore(disk)
local repeated=expect('already_present',store.settle(payload(16)))
assert(repeated.revision==new.revision and repeated.balance==new.balance)
replay(store,new.revision)
-- Force ongoing high pressure: normal commits can index an old head directly
-- in an existing page without temporary legacy chunks.
for i=1,485-count(live) do live['more'..i]='other' end
for i=17,28 do
    local v=expect('submitted',open().settle(payload(i)))
    assert(v.revision==saved.revision+i-15)
end
store=restore(disk)
replay(store,saved.revision+13)
local key
for k,v in pairs(live) do if k:sub(1,#root+1)==root..'M' and v:sub(1,2)=='R3' then key=k;break end end
assert(key)
live[key]='R300000000:'..live[key]:sub(12)
local before=Account.native.read(p,old.key)
local ok,code=open().settle(payload(29))
assert(not ok and code=='read_failed' and Account.native.read(p,old.key)==before)
print('PASS automatic recovery from a full slot, new reward and 12 further expeditions; damaged archive rejected without advancing the durable head.')
