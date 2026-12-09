-- Two independent solo processes use the same isolated namespace in the real editor account slot.
local Account=require 'mifa_account'
local defs=require('mifa_chest_pin_rights_check').quest_definitions
local Check={}

function Check.start(ctx)
    local count,phase=0,ctx.phase
    local function verify(label,condition)
        assert(condition,label)
        count=count+1
        ctx.record('RIGHTS_ARCHIVE_CASE','name='..label..' pass=1')
    end
    local function result(ok,code,value,why)
        assert(ok,tostring(code)..' '..tostring(why))
        return code,value
    end
    local function exercise()
        assert(phase=='write' or phase=='read')
        assert(type(ctx.token)=='string' and #ctx.token==32 and ctx.token:match('^[a-f0-9]+$'))
        local ns='T'..ctx.token
        local player=y3.player.get_by_id(1)
        local backend=Account.test_native(ns)
        local slot=require('mifa_test_save').slot
        local store=Account.open(player,backend,ns,defs)
        local receipt='seal.r1'
        local events={'objective_completed','EV_002'}
        local function state(label,code,p)
            local a=p.relic_quests.TEST_META_A or {}
            local b=p.relic_quests.TEST_META_B or {}
            ctx.record('RIGHTS_ARCHIVE_STATE',('label=%s ns=%s slot=%d status=%s balance=%d rank=%d hunt=%d revision=%d a=%d b=%d owns=%d grants=%s')
                :format(label,ns,slot,code,p.balance,p.rank,p.hunt_unlocked and 1 or 0,p.revision,
                    a.completed and a.progress or 0,b.completed and b.progress or 0,p.relic_unlocks.RL_015 and 1 or 0,
                    table.concat((p.receipt or {}).granted or {},','):match('.+') or '-'))
            verify(label..'_assets',p.migrated and p.balance==186 and p.rank==2 and p.hunt_unlocked)
        end
        if phase=='write' then
            verify('empty_isolated_key',backend.read(player,store.key)==nil)
            result(Account.seed_legacy(player,ns,{balance=186,rank=2,hunt_unlocked=true,paid={}},backend))
            local code,profile=result(store.load())
            state('legacy',code,profile)
            verify('migrated_without_auto_unlock',code=='migrated' and not profile.relic_unlocks.RL_015)
            local submitted,granted=result(store.quest_event(receipt,events))
            state('granted',submitted,granted)
            verify('atomic_grant',submitted=='submitted' and granted.revision==profile.revision+1
                and #granted.receipt.granted==1 and granted.receipt.granted[1]=='RL_015'
                and granted.relic_quests.TEST_META_A.completed and granted.relic_quests.TEST_META_B.completed)
        else
            local loaded,profile=result(store.load())
            state('reopened',loaded,profile)
            verify('read_committed_profile',loaded=='loaded' and profile.relic_unlocks.RL_015)
            verify('read_both_completed',profile.relic_quests.TEST_META_A.completed and profile.relic_quests.TEST_META_B.completed)
            local duplicate,same=result(store.quest_event(receipt,events))
            state('duplicate',duplicate,same)
            verify('duplicate_read_original',duplicate=='already_present' and same.revision==profile.revision and #same.receipt.granted==1)
            local repeated,other=result(store.quest_event('seal.r2',events))
            state('other_receipt',repeated,other)
            verify('second_receipt_no_grant',repeated=='unchanged' and other.revision==profile.revision and #other.receipt.granted==0)
            local backup=backend.read(player,store.backup_key)
            local v=type(backup)=='string' and require('y3.tools.json').decode(backup)
            verify('native_v1_backup_preserved',v and v.version==1 and v.balance==186 and v.rank==2 and v.hunt_unlocked)
        end
    end
    y3.timer.wait(.5,function()
        local ok,err=pcall(exercise)
        if not ok then ctx.record('RIGHTS_ARCHIVE_ERROR','detail='..tostring(err):gsub('%s','_')) end
        y3.timer.wait(phase=='write' and 3 or .2,function()
            ctx.record('RIGHTS_ARCHIVE_END',('phase=%s token=%s cases=%d failures=%d'):format(phase,ctx.token,count,ok and 0 or 1))
            y3.player.get_by_id(1):exit_game()
        end)
    end)
end
return Check
