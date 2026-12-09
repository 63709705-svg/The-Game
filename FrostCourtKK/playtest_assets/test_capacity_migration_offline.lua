-- Reuse the three native acceptance phases through the real account string adapter with a finite test table.
local Check=require 'mifa_capacity_archive_check'
local Account=require 'mifa_account'
local Quests=require 'mifa_relic_quests'
local json=require 'y3.tools.json'
local function clone(t)return json.decode(json.encode(t)) end
local fields={MifaCapacityTestPermit='isolated-slot2-v1'}
for i=1,360 do fields['fixture'..i]='seed' end
local durable=clone(fields)
local function count()
    local n=0
    for _ in pairs(fields) do n=n+1 end
    return n
end
local proxy=setmetatable({},{
    __index=function(_,k)return fields[k] end,
    __newindex=function(_,k,v)
        assert(not v or type(v)=='string' and #v<=128,'string capacity')
        assert(not v or fields[k] or count()<500,'table capacity')
        fields[k]=v
    end,
    __pairs=function()return next,fields,nil end,
})
y3={save_data={load_table=function(_,slot) assert(slot==2);return proxy end}}
local function player()return {get_id=function()return 1 end,upload_save_data=function()durable=clone(fields) end} end
for _,phase in ipairs({'write','read','reopen'}) do
    fields=clone(durable)
    local cases=Check.exercise(player(),('e'):rep(32),phase,function(k,v)
        if k=='CAPACITY_ARCHIVE_STATE' then print(v) end
    end)
    print(('PASS capacity phase=%s checks=%d'):format(phase,cases))
end

-- A content update may itself complete two old tasks. Stop between the durable completion and reward
-- delivery, then open without those definitions so recovery must use the stored migration receipt.
local raw,fail={},false
local backend={read=function(_,k)return raw[k] end,upload=function()end,
    write=function(_,k,v)
        local s=json.decode(v)
        if fail=='full' then error('no space for the receipt index') end
        if fail=='delivery' and s.relic_unlocks and s.relic_unlocks.RL_015 and not s.relic_award_pending then
            error('delivery interrupted')
        end
        raw[k]=v
    end}
local initial={
    {id='L',event='left',target=6,relic='RL_015',version=1},
    {id='R',event='right',target=6,relic='RL_015',version=1},
    {id='Z',event='zero',target=6,relic='RL_013',version=1},
}
local updated=clone(initial)
for _,d in ipairs(updated) do
    d.version=2
    d.migrations={[1]={mode='inherit'}}
end
updated[1].target=1
updated[2].target=2
updated[2].migrations[1]={mode='scale',numerator=5,denominator=2}
updated[3].migrations[1]={mode='scale',numerator=1,denominator=2}
local ns='T'..('d'):rep(32)
local p=player()
local function open(defs)return Account.open(p,backend,ns,defs) end
local function status(want,ok,actual,s)
    assert(ok and actual==want,actual)
    return s
end
status('submitted',open(initial).quest_event('objective.1',{'left','right','zero'}))
local key=open(initial).key
local old=raw[key]
fail='full'
local blocked,code=open(updated).load()
assert(not blocked and code=='write_failed' and raw[key]==old)
local unchanged=status('loaded',open(initial).load())
assert(unchanged.revision==1 and unchanged.relic_quests.L.progress==1 and unchanged.relic_quests.L.version==1)
fail='delivery'
local delivered,delivery_status=open(updated).load()
assert(not delivered and delivery_status=='write_failed' and raw[key]~=old)
local committed=json.decode(raw[key])
assert(committed.revision==2 and committed.relic_award_pending and not committed.relic_unlocks.RL_015)
assert(#committed.last_op.receipt.completed==2 and #committed.last_op.receipt.granted==1)
p=player();fail=false
local done=status('loaded',open({}).load())
assert(done.revision==2 and done.relic_unlocks.RL_015 and done.relic_quests.L.progress==1
    and done.relic_quests.R.progress==2 and done.relic_quests.Z.version==2 and done.relic_quests.Z.progress==0)
local published=raw[key]
status('loaded',open(updated).load());assert(raw[key]==published)
status('loaded',open(initial).load());assert(raw[key]==published)
local old_event=status('already_present',open(updated).quest_event('objective.1',{'zero','right','left'}))
assert(old_event.revision==2 and #old_event.receipt.granted==0)
local back,conflict=open(initial).quest_event('old2',{'zero'})
assert(not back and conflict=='quest_version_conflict' and raw[key]==published)
local fresh=status('submitted',open(updated).quest_event('new2',{'zero'}))
assert(fresh.relic_quests.Z.progress==1 and fresh.revision==3)
print('PASS failed migration index write preserved the exact old head; retry completed two routes with one award, recovered after a delivery failure and cold open with removed definitions. Floor-to-zero progress, downgrade refusal and historical event replay verified.')

local huge=9007199254740991
local d={id='W',event='w',version=2,relic='RL_014',target=huge,migrations={[1]={mode='scale',numerator=huge-1,denominator=huge}}}
local state={relic_quests={W={version=1,progress=huge-1,completed=false}}}
Quests.migrate(state,Quests.compile({d}))
assert(state.relic_quests.W.progress==huge-2 and not state.relic_quests.W.completed)
assert(not pcall(Quests.compile,{{id='W',event='w',version=2,target=3,relic='RL_014',
    migrations={[1]={mode='scale',numerator=2,denominator=0}}}}))
print('PASS exact scaling for the maximum supported integer range; invalid migration denominator refused.')
