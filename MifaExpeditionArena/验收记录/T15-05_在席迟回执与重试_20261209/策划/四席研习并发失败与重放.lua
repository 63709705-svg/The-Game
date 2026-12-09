local fixture = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Account = require 'mifa_account'
local Sessions = require 'mifa_account_session'
local f = fixture(false)
local key = 'T' .. ('7'):rep(32) .. 'QA14'
local players, working, durable, failure = {}, {}, {}, {}

local function copy(source)
    local result = {}
    for k,v in pairs(source) do result[k] = v end
    return result
end

local backend = {
    read = function(p, k) return working[p:get_id()][k] end,
    write = function(p, k, value)
        local id = p:get_id()
        if failure[id] == 'write' then failure[id] = nil; error('write refused') end
        working[id][k] = value
    end,
    upload = function(p)
        local id = p:get_id()
        if failure[id] == 'before' then failure[id] = nil; error('upload refused') end
        durable[id] = copy(working[id])
        if failure[id] == 'after' then failure[id] = nil; error('acknowledgement lost') end
    end,
}

for id=1,4 do
    players[id] = f:hero(id).player
    players[id].get_id = function() return id end
    working[id], durable[id] = {}, {}
    assert(Account.seed_legacy(players[id], key, {balance=300,rank=0,hunt_unlocked=false,paid={}}, backend))
end

local function open()
    local ctx = {
        roster=function() return {1,2,3,4} end, online=function() return true end,
        player=function(id) return players[id] end, hero=f.c.hero, stats=f.c.spell_stats,
        round=f.world.round, phase=function() return 'prepare' end,
        record=f.world.record, backend=backend, profile_key=key,
    }
    local session = Sessions.new(ctx)
    session.prepare()
    for _=1,2 do session.step() end
    local function state() return {phase='prepare',round=f.r,host=1,match_id='qa014.r1'} end
    local screen,click,receive,packets = assert(loadfile('playtest_assets/camp_research_ui_fixture.lua'))()(players,session,state,f.world.record)
    return session,screen,click,receive,packets
end

local session,screen,click,receive,packets = open()
local studies = {'RS_002','RS_004','RS_002','RS_004'}
for id=1,4 do
    click(id,'research')
    click(id,'change_study')
    if studies[id] == 'RS_004' then click(id,'change_study') end
    assert(screen(id).balance == 300 and screen(id).revision == 0)
end
failure[1],failure[2],failure[3]='write','before','after'
for id=1,4 do
    click(id,'buy')
    receive[id](packets[id],players[id])
end
for _=1,7 do session.step() end
for id=1,3 do
    local view=screen(id)
    assert(view.status=='purchase_failed' and view.balance==300 and view.revision==0)
    assert(view.pull_rank==0 and view.health_rank==0)
    assert(view.buttons.retry_profile.visible and view.buttons.retry_profile.enabled)
    assert(not view.buttons.buy.enabled)
end
assert(screen(4).status=='ready' and screen(4).balance==200 and screen(4).revision==1)
assert(not session.ready())
local original={}
for id=1,4 do original[id]=packets[id] end
-- Retries flow through the actual player button and its synchronized callback.
for id=3,1,-1 do
    click(id,'retry_profile')
    receive[id](packets[id],players[id])
end
for _=1,7 do session.step() end
assert(session.ready())
for id=1,4 do receive[id](original[id],players[id]) end
for _=1,7 do session.step() end
for id=1,4 do
    local v=screen(id)
    assert(v.status=='ready' and v.balance==200 and v.revision==1)
    assert(v.pull_rank==(studies[id]=='RS_002' and 1 or 0))
    assert(v.health_rank==(studies[id]=='RS_004' and 1 or 0))
    working[id]=copy(durable[id])
end
local cold, cold_screen = open()
for id=1,4 do
    local profile=cold.snapshot(id).profile
    assert(profile.balance==200 and profile.revision==1 and cold_screen(id).status=='ready')
    local store=Account.open(players[id],backend,key)
    local ok,reason=store.buy(original[id].nonce,0,'prepare',studies[id])
    assert(ok and reason=='already_present')
    local read,_,now=store.load()
    assert(read and now.balance==200 and now.revision==1)
end
print('STUDY four simultaneous owners, 300 each, 100 per study; P1 refused write, P2 refused upload, P3 lost post-upload ACK, P4 saved')
print('STUDY failed owners displayed purchase_failed at 300/rev0; retry and replay preserved all four wallets at 200/rev1; cold replay already_present x4')
