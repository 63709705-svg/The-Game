-- Isolated editor project only. The production account backend and slot are used unchanged.
local Account=require 'mifa_account'
local Check={}
local function definitions(version)
    local defs={
        {id='KEEP',version=version,event='keep',target=version==1 and 5 or 8,relic='RL_012'},
        {id='SCALE',version=version,event='scale',target=version==1 and 7 or 9,relic='RL_013'},
        {id='EARN',version=1,event='earn',target=2,relic='RL_015'},
        {id='OWNED',version=1,event='owned',target=1,relic='RL_001'},
    }
    if version==2 then
        defs[1].migrations={[1]={mode='inherit'}}
        defs[2].migrations={[1]={mode='scale',numerator=3,denominator=2}}
    end
    return defs
end
local function expect(code,ok,actual,value,why)
    assert(ok and code==actual,('expected %s got %s %s'):format(code,tostring(actual),tostring(why)))
    return value
end
function Check.exercise(player,token,phase,record)
    assert(type(token)=='string' and #token==32 and token:match('^[a-f0-9]+$'))
    assert(phase=='write' or phase=='read' or phase=='reopen')
    local ns='T'..token
    local root='CapFill'..token
    local function slot() return y3.save_data.load_table(player,2,true) end
    assert(slot().MifaCapacityTestPermit=='isolated-slot2-v1','missing dedicated capacity project permit')
    local function entries()
        local tab=slot()
        local n=0
        for key in pairs(tab) do if tab[key]~=nil then n=n+1 end end
        return n
    end
    local cases=0
    local function verified(name,ok)
        assert(ok,name)
        cases=cases+1
        record('CAPACITY_ARCHIVE_CASE','name='..name..' pass=1')
    end
    local function open(version)return Account.open(player,nil,ns,definitions(version)) end
    local old=open(1)
    -- These historical signatures do not fit an inline archive page. The full
    -- table therefore exercises real refusal even after archive maintenance.
    local historical_fact=('legacy.context.'):rep(9)
    local first={'keep','scale','earn','owned',historical_fact}
    local second={'keep','scale',historical_fact}
    local function state(label,p)
        local q=p.relic_quests
        verified(label..'_assets',p.balance==186 and p.rank==2 and p.hunt_unlocked and p.migrated
            and p.relic_unlocks.RL_001 and q.OWNED.completed)
        record('CAPACITY_ARCHIVE_STATE',('stage=%s ns=%s slot=2 balance=%d rank=%d hunt=1 rev=%d keep=%d keep_v=%d scale=%d scale_v=%d earn=%d owned=%d reward=%d keys=%d')
            :format(label,ns,p.balance,p.rank,p.revision,q.KEEP.progress,q.KEEP.version,q.SCALE.progress,q.SCALE.version,
                q.EARN.progress,p.relic_unlocks.RL_001 and 1 or 0,p.relic_unlocks.RL_015 and 1 or 0,entries()))
    end
    local function prior(store,revision)
        local p=expect('already_present',store.quest_event('objective.2',second))
        verified('old_receipt_unchanged',p.revision==revision and #p.receipt.advanced==2 and #p.receipt.granted==0)
        local original=expect('already_present',store.quest_event('objective.1',first))
        verified('original_owned_receipt',original.revision==revision and #original.receipt.granted==1 and original.receipt.granted[1]=='RL_001')
    end
    local function full_state(label)
        local p=expect('loaded',old.load())
        state(label,p)
        verified('full_unchanged',entries()==500 and p.revision==3 and p.relic_quests.EARN.progress==1
            and p.relic_quests.KEEP.progress==2 and p.relic_quests.SCALE.progress==3 and not p.relic_unlocks.RL_015)
        prior(old,3)
    end
    if phase=='write' then
        verified('isolated_profile_empty',Account.native.read(player,old.key)==nil)
        expect('seeded',Account.seed_legacy(player,ns,{balance=186,rank=2,hunt_unlocked=true,paid={['past.r1']=true}}))
        expect('migrated',old.load())
        expect('submitted',old.quest_event('objective.1',first))
        expect('submitted',old.quest_event('objective.2',second))
        expect('submitted',old.quest_event('objective.3',{'scale'}))
        local start=entries()
        assert(start>0 and start<500,'no isolated fill space')
        local tab=slot()
        for i=1,500-start do
            local k=root..i
            assert(tab[k]==nil,'filler already exists')
            tab[k]=token
            assert(tab[k]==token,'filler rejected before 500')
        end
        verified('filled_real_slot',entries()==500)
        local overflow=root..'Overflow'
        pcall(function() tab[overflow]=token end)
        verified('new_501st_key_refused',slot()[overflow]==nil and entries()==500)
        local before=Account.native.read(player,old.key)
        local ok,status=old.quest_event('goal.4',{'earn'})
        verified('native_account_write_refused',not ok and (status=='write_failed' or status=='readback_mismatch'))
        verified('active_head_same_bytes',Account.native.read(player,old.key)==before)
        full_state('blocked')
        player:upload_save_data()
    elseif phase=='read' then
        full_state('cold_blocked')
        local tab=slot()
        local count=0
        for i=1,500 do
            local k=root..i
            if tab[k]==nil then break end
            assert(tab[k]==token,'foreign filler')
            tab[k]=nil
            assert(tab[k]==nil,'own filler removal failed')
            count=count+1
        end
        verified('freed_only_run_filler',count>0 and entries()==500-count)
        local granted=expect('submitted',old.quest_event('goal.4',{'earn'}))
        state('restored',granted)
        verified('one_new_grant',granted.revision==4 and #granted.receipt.granted==1 and granted.receipt.granted[1]=='RL_015')
        local repeated=expect('already_present',old.quest_event('goal.4',{'earn'}))
        local separate=expect('unchanged',old.quest_event('other.5',{'earn'}))
        verified('restored_replay_unchanged',repeated.revision==4 and separate.revision==4 and #separate.receipt.granted==0)
        local current=open(2)
        local moved=expect('migrated',current.load())
        state('migrated',moved)
        local raw=Account.native.read(player,current.key)
        local unchanged=expect('loaded',open(2).load())
        verified('migration_runs_once',moved.revision==5 and unchanged.revision==5 and raw==Account.native.read(player,current.key))
        verified('inherited_and_scaled',moved.relic_quests.KEEP.progress==2 and moved.relic_quests.SCALE.progress==4
            and moved.relic_quests.KEEP.version==2 and moved.relic_quests.SCALE.version==2 and moved.relic_unlocks.RL_015)
        prior(current,5)
    else
        local current=open(2)
        local p=expect('loaded',current.load())
        state('cold_migrated',p)
        verified('cold_migration_preserved',p.revision==5 and p.relic_quests.KEEP.progress==2 and p.relic_quests.KEEP.version==2
            and p.relic_quests.SCALE.progress==4 and p.relic_quests.SCALE.version==2 and p.relic_unlocks.RL_015)
        prior(current,5)
        local old_award=expect('already_present',current.quest_event('goal.4',{'earn'}))
        local again=expect('unchanged',current.quest_event('other.6',{'earn'}))
        verified('cold_grant_replayed_once',old_award.revision==5 and #old_award.receipt.granted==1 and again.revision==5 and #again.receipt.granted==0)
        local backup=require('y3.tools.json').decode(Account.native.read(player,current.backup_key))
        verified('original_legacy_backup',backup.version==1 and backup.paid['past.r1'] and backup.rank==2 and backup.balance==186 and backup.hunt_unlocked)
    end
    return cases
end
function Check.start(ctx)
    y3.timer.wait(.5,function()
        local p=y3.player.get_by_id(1)
        local ok,result=pcall(Check.exercise,p,ctx.token,ctx.phase,ctx.record)
        if not ok then ctx.record('CAPACITY_ARCHIVE_ERROR','detail='..tostring(result):gsub('%s','_')) end
        y3.timer.wait(ctx.phase=='reopen' and .2 or 3,function()
            ctx.record('CAPACITY_ARCHIVE_END',('phase=%s token=%s cases=%d failures=%d'):format(ctx.phase,ctx.token,ok and result or 0,ok and 0 or 1))
            p:exit_game()
        end)
    end)
end
return Check
