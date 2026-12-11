-- Exercise real chunking, migration and settlement replay at the native slot limit.
local Account=require 'mifa_account'
local json=require 'y3.tools.json'
local player={get_id=function() return 1 end, upload_save_data=function() end}
local slots={[1]={},[2]={},[4]={}}
local fail_after
local function count(t)
    local n=0
    for _ in pairs(t) do n=n+1 end
    return n
end
y3={save_data={load_table=function(_,id)
    local data=assert(slots[id])
    return setmetatable({},{
        __index=data,__pairs=function() return next,data,nil end,
        __newindex=function(_,key,value)
            if id==4 and fail_after then
                if fail_after==0 then error('interrupted migration') end
                fail_after=fail_after-1
            end
            assert(not value or data[key] or count(data)<500,'slot full')
            data[key]=value
        end,
    })
end}}
local function result(round)
    return {match_id='room.r'..round,player_id=1,outcome='loss',reason='all_down',
        ticks=30,kills=0,personal_kills=0,level=1,xp=0,total_xp=0,seal_success=false}
end
local function full_legacy()
    for i=count(slots[2])+1,500 do slots[2]['A33NTfixture'..i]='test' end
    return json.encode(slots[2])
end
local function expect(code,ok,actual,profile)
    assert(ok and code==actual,actual)
    return profile
end

-- The affected room has only test accounts in slot 2 and an unpaid result.
local before=full_legacy()
local account=Account.open(player)
assert(expect('submitted',account.recover_sealed(result(1),1)).balance==40)
local reopened=Account.open(player)
assert(expect('already_present',reopened.recover_sealed(result(1),1)).revision==1)
assert(before==json.encode(slots[2]))

-- An older personal account has both an indexed receipt and a chunked head.
slots[2],slots[4]={},{}
local legacy=Account.open(player,Account.native,'profile')
expect('submitted',legacy.settle(result(1)))
expect('submitted',legacy.settle(result(2)))
before=full_legacy()
fail_after=2
local ok,status=Account.open(player).load()
assert(not ok and status=='read_failed' and slots[4][Account.key()]==nil)
fail_after=nil
local migrated=Account.open(player)
assert(expect('loaded',migrated.load()).balance==80)
for k,v in pairs(slots[4]) do assert(not k:find('fixture') and slots[2][k]==v) end
assert(expect('already_present',migrated.recover_sealed(result(1),1)).revision==2)
assert(expect('submitted',migrated.settle(result(3))).balance==120)
local cold=expect('loaded',Account.open(player).load())
assert(cold.balance==120 and cold.revision==3 and before==json.encode(slots[2]))
print('PASS personal account: full legacy slot, interrupted migration, cold reload, exact-once reward')
