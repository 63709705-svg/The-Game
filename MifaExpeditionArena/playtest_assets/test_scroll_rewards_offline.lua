local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression=require 'mifa_progression'
local ordinary={'RL_004','RL_005','RL_014'}
local original_pool={'RL_004','RL_005','RL_014','RL_016'}
local function ids(state)
    local list={}
    for _,card in ipairs(state.choices) do list[#list+1]=card.id end
    return table.concat(list,',')
end
local function pick(g,seat,state,id)
    return g.submit(seat,state.round,state.batch_id,state.reward_id,id,'ui',state.revision)
end
local function denied(reason,ok,actual)
    assert(not ok and actual==reason,('expected %s, got %s'):format(reason,tostring(actual)))
end
local function room(draws)
    local f=fixture(false)
    local heroes={f:hero(1),f:hero(2,-1000,0)}
    local calls,requests,awards,empty={},{},{},{}
    local g=Progression.new(f.world,f.c,{relic_pool=original_pool,relic_roll=function(low,high)
        local result=assert(draws[#calls+1],('unexpected random call %d..%d'):format(low,high))
        assert(low==1 and result>=low and result<=high)
        calls[#calls+1]={low,high,result}
        return result
    end})
    f.world.on_choice_award=function(seat,id,c) awards[#awards+1]={seat=seat,id=id,bonus=c.bonus_relic} end
    f.world.on_choice_unavailable=function(seat,reason,kind)
        assert(kind=='relic')
        empty[#empty+1]=seat..'/'..reason
    end
    f.world.request_extra_chest=function(fact) requests[#requests+1]=fact;return true,'reserved' end
    local function open(id,source,parent)
        return g.on_chest_open({round=f.r,tick=f.t,id=id,opener=1,source=source,parent_id=parent})
    end
    return f,heroes,g,calls,requests,awards,empty,open
end

-- Exhaust every equally likely index in a four-item pool. Both native appearances
-- of one reward (queued, displayed) must share one draw per seat.
local appeared={}
for omitted=1,4 do
    local _,_,g,calls,_,_,_,open=room({omitted,5-omitted})
    assert(open('natural'));g.activate_pending()
    local state=g.choice_state(1)
    assert(#state.choices==3 and state.chest_source=='natural' and not state.parent_id)
    local unique={}
    for _,c in ipairs(state.choices) do assert(not unique[c.id]);unique[c.id]=true;appeared[c.id]=(appeared[c.id] or 0)+1 end
    assert(not unique[original_pool[omitted]] and #calls==2 and calls[1][2]==4 and calls[2][2]==4)
    for _=1,4 do assert(ids(g.choice_state(1))==ids(state));g.activate_pending() end
    assert(#calls==2)
end
for _,id in ipairs(original_pool) do assert(appeared[id]==3) end
print('PASS all four relics appear in exactly three of the four possible opening samples; no duplicates, two seats, stable queued/displayed offers')

for index,expected in ipairs(ordinary) do
    local f,h,g,calls,requests,awards,_,open=room({index,1,index,4-index})
    h[1].build.banish_allowance=1
    assert(open('source'));g.activate_pending()
    local a,b=g.choice_state(1),g.choice_state(2)
    assert(not ids(a):find(expected,1,true),'target bonus should be absent from the three displayed cards')
    denied('wrong_reward',pick(g,2,a,'RL_016'))
    denied('invalid_parent',open('early','extra','source'))
    assert(pick(g,1,a,'RL_016'))
    local done=g.choice_state(1)
    assert(done.submitted and done.bonus_relic==expected and g.has_relic(1,expected) and g.has_relic(1,'RL_016'))
    assert(not g.has_relic(2,expected) and not g.has_relic(2,'RL_016') and ids(g.choice_state(2))==ids(b))
    assert(awards[1].bonus==expected and #calls==3 and calls[3][2]==3)
    local ok,why=pick(g,1,a,'RL_016');assert(ok and why=='already_submitted' and #calls==3 and #requests==1)
    assert(pick(g,2,b,'RL_016'))
    assert(g.has_relic(2,ordinary[4-index]) and #calls==4 and #requests==1 and requests[1].seat==1)
    assert(#f:records('RELIC_SCROLL_BONUS')==2 and #f:records('RELIC_ACQUIRED')==4 and #awards==2)
    assert(f:records('RELIC_SCROLL_CHEST')[2].reason=='duplicate_source')
    assert(open('extra1','extra','source'));g.activate_pending()
    local ea,eb=g.choice_state(1),g.choice_state(2)
    assert(ea.chest_source=='extra' and ea.parent_id=='source' and #ea.choices==2 and #eb.choices==2)
    for seat=1,2 do
        local st=g.choice_state(seat)
        for _,c in ipairs(st.choices) do assert(c.id~='RL_016' and not g.has_relic(seat,c.id)) end
        denied('invalid_option',pick(g,seat,st,'RL_016'))
        assert(pick(g,seat,st,st.choices[1].id))
    end
    denied('invalid_parent',open('nested','extra','extra1'))
    denied('duplicate_source',open('second','extra','source'))
    assert(not g.paused() and #calls==4 and #requests==1 and #f:records('RELIC_ACQUIRED')==6)
end
print('PASS each of three hidden legal bonuses can be drawn, both owners independently credited once, replays consume no RNG, one physical extra per parent, no nested renewal')

local f,h,g,calls,requests,awards,empty,open=room({})
h[1].build.banish_allowance=1
h[1].build.relics={RL_004=true,RL_005=true}
h[2].build.relics={RL_004=true,RL_005=true,RL_014=true}
assert(open('empty'));g.activate_pending()
local a,b=g.choice_state(1),g.choice_state(2)
assert(ids(a)=='RL_014,RL_016' and ids(b)=='RL_016')
assert(g.banish(1,a.round,a.batch_id,a.reward_id,a.revision,'RL_014'))
denied('stale_offer',pick(g,1,a,'RL_016'))
a=g.choice_state(1)
assert(ids(a)=='RL_016' and pick(g,1,a,'RL_016') and not g.choice_state(1).bonus_relic)
assert(pick(g,2,b,'RL_016') and #requests==1 and #calls==0)
assert(not g.has_relic(1,'RL_014') and #awards==2 and not awards[1].bonus)
for _,receipt in ipairs(f:records('RELIC_SCROLL_BONUS')) do assert(receipt.count=='0' and receipt.option=='none') end
assert(open('empty_extra','extra','empty'));g.activate_pending()
assert(table.concat(empty,',')=='1/filtered_empty,2/relic_empty' and not g.paused() and #g.queue(1)==0 and #g.queue(2)==0)
g.finish_round();denied('round_ended',open('stop'))
f.r=f.r+1;for _,hero in ipairs(h) do hero.round=f.r end
g.reset();denied('wrong_round',pick(g,1,a,'RL_016'))
denied('invalid_parent',open('old_extra','extra','empty'))
assert(not g.has_relic(1,'RL_016') and not g.is_banished(1,'relic','RL_014'))
print('PASS held and banned bonuses completely exhaust both seats; zero random grants yet one extra, two skip notices, no frozen queue; old receipt and parent rejected after restart')

local ff,hh,gg,dc,_,_,_,op=room({})
hh[1].build.relics={RL_004=true,RL_005=true}
hh[2].build.relics={RL_004=true,RL_005=true}
assert(op('once'));gg.activate_pending()
local state=gg.choice_state(1)
local reentered=0
ff.world.request_extra_chest=function(fact)
    local ok,why=pick(gg,1,state,'RL_016');assert(ok and why=='already_submitted')
    assert(op('instant','extra',fact.chest_id));gg.activate_pending()
    reentered=reentered+1
    return true,'reserved'
end
gg.leave_seat(2)
assert(pick(gg,1,state,'RL_016') and reentered==1 and #dc==0 and gg.has_relic(1,'RL_014'))
assert(not gg.has_relic(2,'RL_016') and not gg.has_relic(2,'RL_014') and not gg.paused())
assert(#ff:records('RELIC_SCROLL_BONUS')==1 and ff:records('RELIC_SCROLL_BONUS')[1].eligible=='1')
print('PASS a sole eligible bonus, synchronous reentry and opening callback, departed peer excluded, one personal award plus one bonus')

local pf,ph,pg,pc,pr,_,pe,po=room({4})
ph[1].build.relics={RL_004=true,RL_005=true}
assert(po('split'));pg.activate_pending()
assert(pick(pg,1,pg.choice_state(1),'RL_016') and pick(pg,2,pg.choice_state(2),'RL_005'))
assert(po('split_extra','extra','split'));pg.activate_pending()
assert(#pe==1 and pe[1]=='1/relic_empty' and not pg.choice_state(1).reward_id and not pg.has_relic(2,'RL_016'))
local other=pg.choice_state(2)
assert(ids(other)=='RL_004,RL_014' and other.chest_source=='extra' and other.parent_id=='split')
denied('invalid_option',pick(pg,2,other,'RL_016'))
assert(pick(pg,2,other,'RL_004') and not pg.paused() and #pr==1 and #pc==1)
assert(#pf:records('RELIC_SCROLL_BONUS')==1 and #pf:records('RELIC_SCROLL_CHEST')==1)
print('PASS extra chest excludes the scroll even for its non-owner; one seat empty, other seat takes its own eligible relic and play resumes')
