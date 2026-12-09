-- Four fresh clients share only the dedicated capacity fixture's native slot 2.
local Account=require 'mifa_account'
local json=require 'y3.tools.json'
local Check={}
local defs={{id='FIRST',event='seal',target=1,version=1,relic='RL_015'}}
local rounds=18
local function result(expected,ok,status,value,detail)
    assert(ok and status==expected,('expected %s got %s: %s'):format(expected,tostring(status),tostring(detail)))
    return value
end
local function payload(n)
    local won=n%2==1
    return {match_id='history.r'..n,player_id=1,outcome=won and 'win' or 'loss',reason=won and 'boss_defeated' or 'all_down',
        ticks=700+n,kills=30+n,personal_kills=n,level=4,xp=1,total_xp=22,seal_success=won}
end
function Check.exercise(player,token,phase,record)
    assert(#token==32 and token:match('^[0-9a-f]+$'))
    local ns='T'..token
    local slot=y3.save_data.load_table(player,2,true)
    assert(slot.MifaCapacityTestPermit=='isolated-slot2-v1')
    local function count(tab)
        local n=0
        for k in pairs(tab) do if tab[k]~=nil then n=n+1 end end
        return n
    end
    local cases=0
    local function check(name,valid)
        assert(valid,name)
        cases=cases+1
        record('RECEIPT_ARCHIVE_CASE','name='..name..' pass=1')
    end
    local function state(label,store,expected_revision,expected_balance)
        local p=result('loaded',store.load())
        check(label..'_assets',p.revision==expected_revision and p.balance==expected_balance and p.rank==2 and p.hunt_unlocked
            and p.migrated and p.relic_unlocks.RL_015 and p.relic_quests.FIRST.completed and p.relic_quests.FIRST.progress==1)
        record('RECEIPT_ARCHIVE_STATE',('stage=%s revision=%d balance=%d keys=%d'):format(label,p.revision,p.balance,count(slot)))
    end
    local native=Account.native
    local old={read=native.read,write=native.write,upload=native.upload}
    if phase=='write' then
        local store=Account.open(player,old,ns,defs)
        check('empty',native.read(player,store.key)==nil)
        result('seeded',Account.seed_legacy(player,ns,{balance=400,rank=1,hunt_unlocked=true,paid={['legacy.r7']=true}},old))
        result('migrated',store.load())
        for n=1,rounds do
            result('submitted',store.settle(payload(n)))
            if n==3 then
                result('submitted',store.buy('old.study',1,'prepare'))
                result('submitted',store.quest_event('old.seal',{'seal'}))
            end
        end
        local start=count(slot)
        assert(start<498)
        for i=1,498-start do
            local k='ReceiptFill'..i
            assert(slot[k]==nil)
            slot[k]=token
            assert(slot[k]==token)
        end
        check('near_capacity',count(slot)==498)
        native.upload(player)
        state('legacy',store,20,2050)
    elseif phase=='interrupt' then
        local copied,deleted=0,nil
        local interrupted=setmetatable({}, {__index=native})
        interrupted.archive_slot=function()
            return setmetatable({}, {
                __pairs=function()return pairs(slot) end,
                __index=function(_,k)return slot[k] end,
                __newindex=function(_,k,v)
                    if v==nil then
                        assert(copied>0 and not deleted and slot[k]~=nil,'unexpected archive cleanup')
                        slot[k]=nil
                        assert(slot[k]==nil)
                        deleted=k
                        native.upload(player)
                        error('receipt_archive_test_interruption',0)
                    end
                    slot[k]=v
                end,
            })
        end
        interrupted.upload=function(p)
            native.upload(p)
            copied=copied+1
        end
        local store=Account.open(player,interrupted,ns,defs)
        state('before_interrupt',store,20,2050)
        local ok=store.archive_receipts()
        check('stopped_after_published_copy_and_first_delete',not ok and deleted and count(slot)==497)
        record('RECEIPT_ARCHIVE_CUT','key='..deleted..' uploads='..copied)
    else
        assert(phase=='read' or phase=='reopen')
        local store=Account.open(player,nil,ns,defs)
        local previous=phase=='read' and 18 or 19
        local balance=previous==18 and 2050 or 2210
        state('cold_'..phase,store,previous+2,balance)
        for n=1,previous do
            local p=result('already_present',store.settle(payload(n)))
            local won=n%2==1
            local receipt={match_id='history.r'..n,outcome=won and 'win' or 'loss',base=won and 100 or 40,
                bonus=won and 60 or 0,total=won and 160 or 40,seal_success=won,unlocked_now=false}
            assert(json.encode(receipt)==json.encode(p.receipt) and p.balance==balance and p.revision==previous+2)
        end
        check('all_settlements_return_original_receipts',true)
        local buy=result('already_present',store.buy('old.study',1,'prepare'))
        check('original_purchase',buy.receipt.cost==150 and buy.receipt.to_rank==2 and buy.receipt.from_rank==1 and buy.receipt.study=='RS_001')
        local quest=result('already_present',store.quest_event('old.seal',{'seal'}))
        check('original_quest',#quest.receipt.granted==1 and quest.receipt.granted[1]=='RL_015' and quest.receipt.completed[1]=='FIRST')
        local legacy=payload(7)
        legacy.match_id='legacy.r7'
        check('legacy_paid_id',result('already_present',store.settle(legacy)).receipt.legacy)
        local conflict=payload(1)
        conflict.ticks=conflict.ticks+1
        local ok,why=store.settle(conflict)
        check('reused_id_conflict',not ok and why=='conflict')
        local next_round=previous+1
        local award=result('submitted',store.settle(payload(next_round)))
        local repeated=result('already_present',store.settle(payload(next_round)))
        local total=next_round%2==1 and 160 or 40
        check('one_new_award',award.receipt.total==total and repeated.balance==balance+total and repeated.revision==next_round+2)
        state('after_'..phase,store,next_round+2,balance+total)
    end
    return cases
end
function Check.start(ctx)
    y3.timer.wait(.5,function()
        local player=y3.player.get_by_id(1)
        local ok,n=pcall(Check.exercise,player,ctx.token,ctx.phase,ctx.record)
        if not ok then ctx.record('RECEIPT_ARCHIVE_ERROR','detail='..tostring(n):gsub('%s','_')) end
        y3.timer.wait(3,function()
            ctx.record('RECEIPT_ARCHIVE_END',('phase=%s token=%s cases=%d failures=%d'):format(ctx.phase,ctx.token,ok and n or 0,ok and 0 or 1))
            player:exit_game()
        end)
    end)
end
return Check
