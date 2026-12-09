-- Fresh Lua VM; reads the archived slot and the original P1 game log. All account fields are read-only.
local Account=require 'mifa_account'
local json=require 'y3.tools.json'
local input=assert(os.getenv('MIFA_PEER_REPLAY_DIR'),'set MIFA_PEER_REPLAY_DIR to the evidence copy')
local function read(name)
    local f=assert(io.open(input..'/'..name,'rb'))
    local text=f:read('a')
    f:close()
    return text
end
local snap=json.decode(read('snapshot.json'))
assert(snap.slot==2 and snap.when=='after' and snap.namespace=='T'..snap.run)
local payloads={}
for line in read('p1.log'):gmatch('[^\r\n]+') do
    if line:find('event=TRAINING_PAYLOAD ',1,true) then
        local r={}
        for k,v in line:gmatch('(%w[%w_]*)=([^%s]+)') do r[k]=v end
        assert(r.run==snap.run and r.match==snap.run..'.r1' and not payloads[r.player])
        local p={match_id=r.match,player_id=tonumber(r.player),outcome=r.outcome,reason=r.reason,
            seal_success=r.reward=='100'}
        assert(r.reward=='40' or r.reward=='100')
        for _,name in ipairs({'ticks','kills','personal_kills','level','xp','total_xp'}) do p[name]=assert(tonumber(r[name])) end
        payloads[r.player]=p
    end
end
for i=1,2 do
    local seat=tostring(i)
    local actual=snap.seats[seat].fields
    if not next(actual) then
        print(('P%d room=%s no account fields in snapshot; replay skipped'):format(i,snap.run))
    else
        local slot=setmetatable({},{
            __index=actual,
            __pairs=function()return next,actual,nil end,
            __newindex=function()error('cold duplicate tried to change physical account fields') end})
        local p={get_id=function()return i end,upload_save_data=function()end}
        y3={save_data={load_table=function(owner,number,disable_cover)
            assert(owner==p and number==2 and disable_cover)
            return slot
        end}}
        local store=Account.open(p,nil,snap.namespace)
        local loaded,status,before=store.load()
        assert(loaded and status=='loaded' and before.revision==1)
        local payload=assert(payloads[seat])
        local total=payload.seal_success and 100 or 40
        assert(before.balance==total and before.last.match_id==payload.match_id and before.last.total==total)
        local ok,code,after=store.settle(payload)
        assert(ok and code=='already_present' and after.revision==before.revision and after.balance==before.balance
            and json.encode(after.receipt)==json.encode(before.last))
        print(('PASS P%d room=%s balance=%d revision=%d receipt=%s status=%s setters=0'):format(
            i,snap.run,after.balance,after.revision,after.receipt.match_id,code))
    end
end
