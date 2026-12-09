-- Exercise the room-owned account store, physical chests and synchronized native card controls.
local Account=require 'mifa_account'
local Relics=require 'mifa_relics'
local Check={}
local item,scroll='RL_015','RL_016'
local defs={{id='TEST_META_A',version=1,event='objective_completed',target=1,relic=item},
    {id='TEST_META_B',version=1,event='EV_002',target=1,relic=item}}
Check.quest_definitions=defs
local function size() return ({chestpinsolo=1,chestpinpair=2,chestpintrio=3})[arg.lua_mifa_chest_check] end
function Check.prepare(backend,run,record)
    for seat=1,size() do
        local owner=y3.player.get_by_id(seat)
        local ns='T'..run
        assert(Account.seed_legacy(owner,ns,{balance=650,rank=0,hunt_unlocked=seat==1,paid={}},backend))
        local store=Account.open(owner,backend,ns,defs)
        local ok,code,p=store.load()
        assert(ok and p.balance==650 and p.hunt_unlocked==(seat==1))
        assert(store.buy('testpin',0,'prepare','RS_019'))
        assert(store.buy('testbanish',0,'prepare','RS_018'))
        record('RIGHTS_LEGACY',('seat=%d status=%s balance=%d hunt=%d'):format(seat,code,p.balance,p.hunt_unlocked and 1 or 0))
    end
    return defs
end
local function index(cards,id)
    for i,card in ipairs(cards) do if card.id==id then return i end end
end
local function ids(cards)
    local out={};for i,c in ipairs(cards) do out[i]=c.id end;return table.concat(out,',')
end
local function has(t,id) return t and t[id]==true end
function Check.start(ctx)
    local c,g,v,count=ctx.combat,ctx.growth,ctx.choice_view,size()
    local sync={}
    require('mifa_native_scenario').start(ctx,arg.lua_mifa_chest_check:upper(),400,function(wait,await,check,owners)
        local room=require('mifa_native_relic_expedition')(ctx,wait,await,owners,'PINRIGHTS',{})
        local function rights(seat,token)
            local events={'objective_completed','EV_002'}
            local before=ctx.account.snapshot(seat).profile
            local ok,why,p=ctx.account.quest_event(seat,token,events)
            assert(ok and has(p.relic_unlocks,item) and #p.receipt.granted==1 and p.receipt.granted[1]==item,tostring(why))
            for _,d in ipairs(defs) do assert(p.relic_quests[d.id].completed and p.relic_quests[d.id].progress==1) end
            local ok2,replayed,again=ctx.account.quest_event(seat,token,events)
            assert(ok2 and replayed=='already_present' and again.revision==p.revision)
            local ok3,other,last=ctx.account.quest_event(seat,token..'.next',events)
            assert(ok3 and other=='unchanged' and has(last.relic_unlocks,item))
            local new_store=Account.open(y3.player.get_by_id(seat),ctx.relic_account_backend,'T'..ctx.run,defs)
            local loaded,status,saved=new_store.load()
            assert(loaded and has(saved.relic_unlocks,item) and saved.balance==before.balance and saved.hunt_unlocked==before.hunt_unlocked)
            ctx.record('RIGHTS_DUAL',('seat=%d receipt=%s result=%s old=%d new=%d repeats=%s second=%s tasks=2 grants=%s reopened=%d balance=%d hunt=%d')
                :format(seat,token,why,before.revision,p.revision,replayed,other,table.concat(p.receipt.granted,','),saved.revision,saved.balance,saved.hunt_unlocked and 1 or 0))
        end
        local function states(label)
            for seat=1,count do
                local b=c.hero(seat).build
                ctx.record('RIGHTS_START',('stage=%s seat=%d locked=%d account=%d balance=%d pins=%d')
                    :format(label,seat,has(b.locked_relics,item) and 1 or 0,has(ctx.account.snapshot(seat).profile.relic_unlocks,item) and 1 or 0,
                        ctx.account.snapshot(seat).profile.balance,b.pin_allowance))
            end
        end
        local function legal(seat,extra)
            local pool={}
            for _,id in ipairs(Relics.order) do
                if (id~=scroll or not extra) and not g.is_banished(seat,'relic',id) and Relics.preview(c.hero(seat).build,id,count) then
                    pool[#pool+1]=id
                end
            end
            return pool
        end
        local function open(label,extra,filter)
            room.park();room.place(c.hero(1),0,0)
            if not extra and not ctx.chest.target() then ctx.seek_next_chest() end
            await(function()return ctx.chest.target()~=nil end,90,'chest spawned '..label)
            local b=ctx.chest.target()
            assert(b.source==(extra and 'extra' or 'natural'))
            local pools={};for seat=1,count do pools[seat]=legal(seat,extra) end
            local seed,previous=nil,y3.math.get_random_seed()
            for n=1,20000 do
                local trial=20261207+n*7919
                y3.game.set_random_seed(trial)
                local good=true
                for seat=1,count do
                    local hand={table.unpack(pools[seat])}
                    while #hand>3 do table.remove(hand,GameAPI.get_random_int(1,#hand)) end
                    if not filter(hand,seat) then good=false;break end
                end
                if good then seed=trial;break end
            end
            assert(seed,'no seed '..label);y3.game.set_random_seed(seed)
            room.place(c.hero(1),b.x,b.y+75)
            await(function()return ctx.chest.target()~=b end,50,'physical contact '..label)
            y3.game.set_random_seed(previous);wait(6)
            ctx.record('RIGHTS_CHEST',('stage=%s chest=%s source=%s seed=%d batch=%s'):format(label,b.id,b.source,seed,g.choice_state(1).batch_id))
        end
        local function panel(label,limit)
            owners('panel_'..label,function(seat)
                if seat>(limit or count) then return true end
                local s,u=g.choice_state(seat),v.inspect()
                if not u.visible or u.reward_id~=s.reward_id or u.revision~=s.revision or u.visible_button_count~=#s.choices then return false end
                if not u.pin_caption or u.reroll_visible then return false end
                local xs,ys={},{};
                for i,candidate in ipairs(s.choices) do
                    local b=u.buttons[i]
                    if not (b and b.visible and b.id==candidate.id and b.pinned==(candidate.pinned==true)) then return false end
                    xs[i],ys[i]=('%.3f'):format(b.x),('%.3f'):format(b.y)
                end
                ctx.record('RIGHTS_PANEL',('stage=%s seat=%d reward=%s batch=%s revision=%d ids=%s x=%s y=%s pins=%d pinned=%s slot=%d bans=%d')
                    :format(label,seat,s.reward_id,s.batch_id,s.revision,ids(s.choices),table.concat(xs,','),table.concat(ys,','),s.pins,s.pinned or 'none',s.pin_slot or 0,s.banishes))
                return true
            end)
        end
        local function act(label,seat,action,id)
            local s=g.choice_state(seat)
            owners('mode_'..label,function(n)return n~=seat or v.test_native_click(action) end)
            owners('click_'..label,function(n)
                if n~=seat then return true end
                if v.inspect().action_mode~=action then return false end
                return v.test_native_click(assert(index(s.choices,id)))
            end)
            await(function()return g.choice_state(seat).revision>s.revision end,70,'action '..label)
            wait(4)
        end
        local function repeat_pin(seat,stage)
            local seen=sync.stale_offer or 0
            owners('repeat_'..stage,function(n)return n~=seat or v.test_repeat() end)
            await(function()return (sync.stale_offer or 0)>seen end,60,'stale pin replay')
        end
        local function take(label,targets,limit)
            for seat=1,(limit or count) do
                local s=g.choice_state(seat)
                local target=targets and targets[seat] or s.choices[1].id
                local slot=assert(index(s.choices,target))
                local previous=y3.math.get_random_seed()
                if target==scroll then
                    local pool=legal(seat,true)
                    -- Keep RL_015 eligible in the following extra chest by choosing a different direct bonus.
                    for i=1,500 do
                        local seed=53467*i+1
                        y3.game.set_random_seed(seed)
                        local id=pool[GameAPI.get_random_int(1,#pool)]
                        if id~=item and id~='RL_009' and id~='RL_010' then y3.game.set_random_seed(seed);break end
                    end
                end
                owners('award_'..label..'_p'..seat,function(n)return n~=seat or v.test_native_click(slot) end)
                await(function()return g.has_relic(seat,target) end,80,'take '..target)
                y3.game.set_random_seed(previous);wait(4)
            end
        end
        local function natural_filter(hand,seat)
            if seat>2 then return true end
            for i,id in ipairs(hand) do if id==scroll then return seat==2 or i>1 end end
            return false
        end
        local function targets() return count>1 and {scroll,scroll} or {scroll} end
        room.start(1,function() if count>1 then rights(2,'pinrights.pre2') end end)
        states('first')
        rights(1,'pinrights.inrun1');states('frozen')
        open('n1',false,natural_filter);panel('n1_open')
        local s=g.choice_state(1);local pin=s.choices[2].id
        act('n1_pin',1,'pin',pin);repeat_pin(1,'n1')
        panel('n1_fixed');room.capture('fixed')
        act('n1_banish',1,'banish',s.choices[1].id);panel('n1_refreshed')
        assert(g.choice_state(1).pinned==pin)
        take('n1',targets())
        open('x1',true,function()return true end);panel('x1_open');take('x1')
        room.defeat_and_return()
        room.start(2);states('reopened')
        open('n2',false,natural_filter);panel('n2_open');take('n2',targets())
        open('x2',true,function(hand,seat)
            return count<2 or seat~=1 or not Relics.party_eligible(hand[2],1)
        end);panel('x2_open')
        s=g.choice_state(1);pin=s.choices[2].id
        act('x2_pin',1,'pin',pin);repeat_pin(1,'x2');panel('x2_fixed');room.capture('extra')
        local remaining=count
        if count>1 then
            c.leave_seat(count,'pin_fixture_leave');g.leave_seat(count)
            remaining=count-1;wait(7);panel('x2_after_leave',remaining)
        end
        if count~=2 then act('x2_release',1,'banish',pin) end
        panel('x2_released',remaining);room.capture('release')
        assert(not g.choice_state(1).pinned and g.choice_state(1).pins==0)
        take('x2',nil,remaining)
        check('terminal',not g.paused())
    end)
    return function(event,detail)
        if event=='CHOICE_CARD_ACTION_SYNC' then
            local reason=detail:match('reason=(%w+)') or ''
            reason=detail:match('reason=([%w_]+)') or reason
            sync[reason]=(sync[reason] or 0)+1
        end
    end
end
return Check

