-- Run with Lua 5.4 from the project root. The fake native store separates local writes from uploads.
package.path='maps/EntryMap/script/?.lua;'..package.path
local Meta=require 'mifa_account'
local json=require 'y3.tools.json'
local player={get_id=function() return 1 end}
local other={get_id=function() return 2 end}
local ns='T'..('a'):rep(32)
local local_data,durable,old_training={},{},{}
local fail_at,skip_writes,reads,writes,uploads=nil,false,0,0,0
local function copy(value) return json.decode(json.encode(value)) end
local function key(p,k) return p:get_id()..'/'..k end
local io_backend={}
function io_backend.read(p,k)
    reads=reads+1
    if fail_at=='read' then error('read failure') end
    return local_data[key(p,k)]
end
function io_backend.write(p,k,v)
    if fail_at=='write' then error('write failure') end
    writes=writes+1
    if not skip_writes then local_data[key(p,k)]=v end
end
function io_backend.upload()
    uploads=uploads+1
    if fail_at=='upload' then error('upload failure') end
    durable=copy(local_data)
end
function io_backend.training(p,id)
    if fail_at=='legacy' then error('legacy slot unreadable') end
    return old_training[key(p,id)]
end
local count=0
local function expect(code,ok,actual,view)
    assert(actual==code,('expected %s got %s'):format(code,tostring(actual)))
    count=count+1
    return ok,view
end
local function payload(n,winner,seal)
    return {match_id=('run.r%d'):format(n),player_id=1,outcome=winner and 'win' or 'loss',
        reason=winner and 'boss_defeated' or 'all_down',ticks=40,kills=3,personal_kills=1,level=2,xp=1,total_xp=11,
        seal_success=seal}
end
local a=Meta.open(player,io_backend,ns)
local ok,s=expect('new',a.load())
assert(ok and s.balance==0 and s.rank==0 and not s.hunt_unlocked and s.next_cost==100 and writes==0)
expect('insufficient',a.buy('b0',0,'prepare'))
expect('wrong_phase',a.buy('b0',0,'battle'))
expect('invalid',a.settle({outcome='aborted'}))
local old=payload(77,false,false)
old_training[key(player,old.match_id)]=old
ok,s=expect('already_present',a.settle(old))
assert(ok and s.receipt.training and s.balance==0 and writes==0)
local mismatched=copy(old);mismatched.ticks=41
expect('conflict',a.settle(mismatched))
fail_at='legacy'
expect('read_failed',a.settle(payload(1,true,true)));assert(writes==0)
fail_at=nil
ok,s=expect('submitted',a.settle(payload(1,true,false)))
assert(ok and s.balance==100 and s.quest_progress==0 and s.last.base==100 and s.last.bonus==0)
ok,s=expect('submitted',a.buy('buy1',0,'prepare'))
assert(ok and s.rank==1 and s.balance==0 and s.permanent_percent==7 and s.next_percent==12 and s.next_cost==150)
expect('already_present',a.buy('buy1',0,'prepare'))
expect('conflict',a.buy('buy1',1,'prepare'))
expect('stale_rank',a.buy('double-click',0,'prepare'))
expect('insufficient',a.buy('another',1,'prepare'))
ok,s=expect('already_present',a.settle(payload(1,true,false)))
assert(s.rank==1 and s.revision==2 and s.balance==0 and s.receipt.match_id=='run.r1')
expect('conflict',a.settle(payload(1,true,true)))
local gain=payload(2,false,true)
fail_at='read'
local n=writes;expect('read_failed',a.settle(gain));assert(writes==n)
fail_at='write';expect('write_failed',a.settle(gain))
fail_at=nil
skip_writes=true;expect('readback_mismatch',a.settle(gain));skip_writes=false
ok,s=expect('loaded',a.load());assert(s.balance==0 and not s.hunt_unlocked)
fail_at='upload'
ok,s=expect('upload_failed',a.settle(gain));assert(not ok and not s)
ok,s=expect('upload_failed',a.load());assert(not ok and not s)
local on_disk=json.decode(durable[key(player,a.key)])
assert(on_disk.balance==0 and on_disk.rank==1 and not on_disk.hunt_unlocked)
fail_at=nil
ok,s=expect('already_present',a.settle(gain))
assert(s.balance==100 and s.rank==1 and s.hunt_unlocked and s.quest_progress==1 and s.last.unlocked_now and s.receipt.total==100)
local_data=copy(durable)
local reopened=Meta.open(player,io_backend,ns)
ok,s=expect('loaded',reopened.load());assert(s.balance==100 and s.hunt_unlocked and s.rank==1)
ok,s=expect('submitted',reopened.settle(payload(3,true,true)))
assert(s.balance==260 and s.quest_progress==1 and not s.last.unlocked_now)
ok,s=expect('already_present',reopened.settle(gain))
assert(s.balance==260 and s.last.match_id=='run.r3' and s.receipt.match_id=='run.r2')
ok,s=expect('new',Meta.open(other,io_backend,ns).load());assert(s.balance==0)
ok,s=expect('new',Meta.open(player,io_backend).load());assert(s.balance==0)

local oldns=ns..'Old'
local historic={balance=1240,rank=1,hunt_unlocked=false,paid={['run.r80']=true},opaque='retained'}
assert(Meta.seed_legacy(player,oldns,historic,io_backend))
local b=Meta.open(player,io_backend,oldns)
local v1=io_backend.read(player,b.key)
fail_at='upload'
ok,s=expect('upload_failed',b.load());assert(not ok and not s)
fail_at=nil
ok,s=expect('loaded',b.load())
assert(s.version==2 and s.migrated and s.balance==1240 and s.rank==1)
assert(io_backend.read(player,b.backup_key)==v1 and json.decode(v1).opaque=='retained')
ok,s=expect('already_present',b.settle(payload(80,true,true)))
assert(s.balance==1240 and not s.hunt_unlocked and s.receipt.legacy)
for rank=1,4 do
    local prior=s.balance
    ok,s=expect('submitted',b.buy('buy'..rank,rank,'prepare'))
    assert(s.rank==rank+1 and s.balance==prior-Meta.price(rank) and s.permanent_percent==Meta.percent(rank+1))
end
expect('max_rank',b.buy('capped',5,'prepare'))
assert(s.rank==5 and s.balance==340 and s.next_cost==0)
local bad=Meta.open(player,io_backend,ns..'Bad')
for _,blob in ipairs({'broken','{"version":99}','{"version":1,"balance":42}','{"version":2,"checksum":"wrong"}'}) do
    local_data[key(player,bad.key)]=blob
    local before=writes
    expect('invalid_profile',bad.load())
    expect('invalid_profile',bad.settle(payload(44,true,true)))
    assert(writes==before and local_data[key(player,bad.key)]==blob)
end
assert(not Meta.seed_legacy(player,'profile',historic,io_backend))
print(('PASS %d account operations; %d reads, %d writes, %d upload attempts'):format(count,reads,writes,uploads))

-- Exercise the production Y3 string adapter itself. Interrupt every setter, including
-- the publishing pointer, then construct a fresh adapter view over the persisted data.
local raw_slot,setters,interrupt,after,max_value
local test_slot={trunr81p1='damaged historical receipt'}
local proxy=setmetatable({},{
    __index=function(_,k) return raw_slot[k] end,
    __newindex=function(_,k,v)
        assert(#v<=128 and utf8.len(v),'Y3 rejects oversized or invalid UTF-8')
        max_value=math.max(max_value,#v)
        setters=setters+1
        if setters==interrupt and not after then error('interrupt before setter') end
        raw_slot[k]=v
        if setters==interrupt and after then error('interrupt after setter') end
    end,
})
y3={save_data={load_table=function(p,slot,diff)
    assert(p==player and diff==true)
    if slot==1 then return test_slot end
    assert(slot==2)
    return proxy
end}}
local raw_key=Meta.key(ns)
local initial=json.encode({note=('已发放'):rep(57),balance=160})
local following=json.encode({note=('历史字段'):rep(79),balance=60})
raw_slot,setters,max_value={},0,0
local native=Meta.open(player,nil,ns)
local status,code=native.settle(payload(81,true,true))
assert(not status and code=='read_failed' and not next(raw_slot),'malformed historical record awarded currency')
Meta.native.write(player,raw_key,initial)
assert(Meta.native.read(player,raw_key)==initial and raw_slot[raw_key]:sub(1,3)=='W2A')
local checkpoint=copy(raw_slot)
setters=0
Meta.native.write(player,raw_key,following)
local publication=setters
local published=copy(raw_slot)
assert(Meta.native.read(player,raw_key)==following and raw_slot[raw_key]:sub(1,3)=='W2B')
local interrupts=0
for i=1,publication do
    for _,fail_after in ipairs({false,true}) do
        raw_slot,setters,interrupt,after=copy(checkpoint),0,i,fail_after
        assert(not pcall(Meta.native.write,player,raw_key,following))
        local visible=fail_after and i==publication and following or initial
        assert(Meta.native.read(player,raw_key)==visible,'interrupted write exposed incomplete state')
        interrupt=nil
        Meta.native.write(player,raw_key,following)
        assert(Meta.native.read(player,raw_key)==following,'retry failed to reconstruct full profile')
        interrupts=interrupts+1
    end
end
raw_slot=copy(published)
local chunk='CB1K'..raw_key
raw_slot[chunk]=nil
assert(not pcall(Meta.native.read,player,raw_key),'missing committed chunk was accepted')
raw_slot[chunk]='changed'
assert(not pcall(Meta.native.read,player,raw_key),'corrupt committed chunk was accepted')
raw_slot[raw_key]='{"version":1}'
assert(Meta.native.read(player,raw_key)=='{"version":1}','existing inline JSON must still load')
print(('PASS %d interruptions across %d native setters, longest value %d bytes; UTF-8, missing/corrupt chunks, damaged historical receipt and legacy inline reads passed')
    :format(interrupts,publication,max_value))

local isolated=Meta.test_native(ns)
assert(not pcall(Meta.test_native,'profile'))
assert(not pcall(isolated.write,player,Meta.key('profile'),initial))
assert(not pcall(isolated.read,player,Meta.key(ns..'Old')))
isolated.write(player,raw_key,initial)
assert(isolated.read(player,raw_key)==initial and test_slot[raw_key]:sub(1,3)=='W2A')
assert(test_slot.trunr81p1=='damaged historical receipt' and raw_slot[raw_key]=='{"version":1}')
print('PASS isolated cold-read backend uses only its own slot-one namespace and preserves training receipts and the primary slot.')
