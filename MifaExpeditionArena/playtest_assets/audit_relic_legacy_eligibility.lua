-- Compare the actual current catalog for three historical account shapes in an in-memory store.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Account=require 'mifa_account'
local Session=require 'mifa_account_session'
local Progression=require 'mifa_progression'
local Build=require 'mifa_spell_build'
local Relics=require 'mifa_relics'
local json=require 'y3.tools.json'
local ns='T'..('a'):rep(32)..'RL'
local data={}
local function key(player,id) return player:get_id()..'/'..id end
local backend={
    read=function(player,id) return data[key(player,id)] end,
    write=function(player,id,val) data[key(player,id)]=val end,
    upload=function() end
}
local function result(seat,id)
    return {match_id=id,player_id=seat,outcome='loss',reason='all_down',ticks=12,kills=0,personal_kills=0,
        level=1,xp=0,total_xp=0,seal_success=false}
end
local players={}
for id=1,4 do players[id]={get_id=function() return id end} end
local v1=Account.open(players[1],backend,ns)
assert(Account.seed_legacy(players[1],ns,{balance=186,rank=2,hunt_unlocked=true,paid={['old.r4']=true}},backend))
local raw1=backend.read(players[1],v1.key)
local ok,code,view=v1.load()
assert(ok and code=='migrated' and view.migrated and view.balance==186 and view.rank==2 and view.hunt_unlocked)
assert(backend.read(players[1],v1.backup_key)==raw1)
ok,code,view=v1.settle(result(1,'old.r4'))
assert(ok and code=='already_present' and view.balance==186 and view.receipt.legacy)
local v2=Account.open(players[2],backend,ns)
assert(v2.settle(result(2,'old.r1')))
ok,code,view=v2.load()
assert(ok and code=='loaded' and view.balance==40 and not view.hunt_unlocked)
local raw2=json.decode(backend.read(players[2],v2.key))
assert(raw2.version==2 and raw2.pin_rank==nil)
local blank=Account.open(players[3],backend,ns)
ok,code,view=blank.load()
assert(ok and code=='new' and not view.hunt_unlocked and view.balance==0 and backend.read(players[3],blank.key)==nil)
print('PASS isolated profiles: P1 v1 -> v2 kept 186, rank 2, hunt and exact v1 backup; legacy settled match stayed paid. P2 v2 without optional research kept 40, hunt false. P3 fresh remained unwritten.')
local representations={backend.read(players[1],v1.key),backend.read(players[2],v2.key)}
local function roster_audit(seats)
    local f=fixture(false)
    local heroes,ids={},{}
    for seat=1,seats do ids[seat]=seat;heroes[seat]=f:hero(seat,seat*100,0) end
    local s=Session.new({backend=backend,profile_key=ns,roster=function() return ids end,
        online=function() return true end,player=function(i) return players[i] end,
        hero=function(i) return heroes[i] end,stats=function(hero) return Build.stats(hero.build) end,
        record=f.world.record})
    s.prepare();s.step();s.step();assert(s.ready());s.depart()
    assert(s.imprint(1,'AU_009') and heroes[1].build.permanent_rank==2)
    for i=2,seats do assert(not s.imprint(i,'AU_009') and heroes[i].build.permanent_rank==0) end
    local function pool(stage,seat)
        for _,r in ipairs(f:records(stage=='bonus' and 'RELIC_SCROLL_BONUS' or 'RELIC_POOL')) do
            if r.player==tostring(seat) and (stage=='bonus' or r.chest==stage) then return r end
        end
        error('missing '..stage..' seat '..seat)
    end
    -- Keep the fourth catalog entry (RL_016) in the initial hand for the bonus/extra paths.
    local g=Progression.new(f.world,f.c,{relic_roll=function(lo,hi) return hi==4 and lo or hi end})
    f.world.request_extra_chest=function() return true,'reserved' end
    local function open(id,parent)
        assert(g.on_chest_open({round=f.r,tick=f.t,id=id,opener=1,source=parent and 'extra' or 'natural',parent_id=parent}))
        g.activate_pending()
    end
    local function expect_csv(str,mode,bonus)
        local set={}
        for id in str:gmatch('RL_%d+') do assert(not set[id]);set[id]=true end
        local n=0
        local multiplayer={RL_007=true,RL_011=true,RL_017=true,RL_021=true}
        for _,id in ipairs(Relics.order) do
            local eligible=(seats>1 or not multiplayer[id]) and (mode=='natural' or id~='RL_016') and (mode~='extra' or id~=bonus)
            assert((set[id]==true)==eligible,id..' '..mode)
            if eligible then n=n+1 end
        end
        return n
    end
    open('natural')
    local baseline,picked={},{}
    for i=1,seats do
        baseline.natural=baseline.natural or pool('natural',i).pool
        local state=g.choice_state(i)
        assert(baseline.natural==pool('natural',i).pool)
        assert(g.submit(i,state.round,state.batch_id,state.reward_id,'RL_016','ui',state.revision))
        local bonus=pool('bonus',i)
        baseline.bonus=baseline.bonus or bonus.pool
        assert(bonus.pool==baseline.bonus and bonus.count=='1' and g.has_relic(i,bonus.option))
        picked[i]=bonus.option
    end
    open('extra','natural')
    for i=1,seats do
        baseline.extra=baseline.extra or pool('extra',i).pool
        assert(pool('extra',i).pool==baseline.extra and picked[i]==picked[1])
    end
    print(('PASS seats=%d normal=%d bonus=%d extra=%d; each legal set identical across these account shapes, including actual bonus %s.'):format(
        seats,expect_csv(baseline.natural,'natural'),expect_csv(baseline.bonus,'bonus'),expect_csv(baseline.extra,'extra',picked[1]),picked[1]))
end
roster_audit(1);roster_audit(3)
assert(backend.read(players[1],v1.key)==representations[1] and backend.read(players[2],v2.key)==representations[2])
assert(backend.read(players[3],blank.key)==nil)
local broken=Account.open(players[4],backend,ns)
local corrupt='{"version":2,"checksum":"broken"}'
backend.write(players[4],broken.key,corrupt)
ok,code,view=broken.load()
assert(not ok and code=='invalid_profile' and view==nil and backend.read(players[4],broken.key)==corrupt)
print('PASS display, normal choice, renewal and extra chest did not write the accounts; corrupted account was refused intact.')

