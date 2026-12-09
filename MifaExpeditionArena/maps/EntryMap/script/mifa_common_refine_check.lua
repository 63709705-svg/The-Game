-- Ordinary expedition RL_015. Seed only the rarity RNG, keep all card and damage entry points live.
local Build=require 'mifa_spell_build'
local Common=require 'mifa_common_upgrades'
local Check={}
local neutral_relic={RL_001=true,RL_004=true,RL_005=true,RL_007=true,RL_008=true,RL_012=true,RL_014=true}
local excluded={UG_006=true,UG_009=true,UG_010=true,UG_013=true}

local function find_seed(test)
    local previous=y3.math.get_random_seed()
    for i=1,16000 do
        local seed=20261207+i*7919
        y3.game.set_random_seed(seed)
        if test() then y3.game.set_random_seed(previous);return seed end
    end
    y3.game.set_random_seed(previous)
    error('no reproducible native RNG seed')
end

function Check.start(ctx)
    local c,g,v=ctx.combat,ctx.growth,ctx.choice_view
    local count,suite=ctx.expected_players,arg.lua_mifa_chest_check
    local replies={}
    require('mifa_native_scenario').start(ctx,suite:upper(),460,function(wait,await,check,owners)
        local room=require('mifa_native_relic_expedition')(ctx,wait,await,owners,'REFINE_TEST',neutral_relic)
        local function stacks(seat)return c.hero(seat).build.common_refine_stacks or 0 end
        local function snapshot(stage,holder)
            for seat=1,count do
                local h=c.hero(seat)
                local actual=stacks(seat)
                ctx.record('REFINE_STATE',('stage=%s seat=%d held=%d stacks=%d aid=%d bonus=%g'):format(stage,seat,
                    g.has_relic(seat,'RL_015') and 1 or 0,actual,h.build.rescue_power_stacks or 0,Build.effective_bonus(h.build,'UG_010')))
                check(stage..'_p'..seat,actual==(seat==1 and holder or 0))
            end
        end
        local function study()
            local function button(label,id)
                owners(label,function(seat)return seat~=1 or ctx.round_view.test_native_click(id) end)
                wait(5)
            end
            button('research','research')
            for i=1,3 do button('study_'..i,'change_study') end
            button('buy','buy')
            owners('rank',function(seat)return ctx.round_view.inspect().meta.reroll_rank==(seat==1 and 1 or 0) end)
            button('prepare','prepare')
        end
        room.start(1,study)
        ctx.record('REFINE_TEST_CATALOG','cards='..table.concat(require('mifa_relics').order,','))
        room.open('refine',{'RL_015'})
        local seeds={}
        for _,face in ipairs({1,100}) do
            seeds[face]=find_seed(function()return GameAPI.get_random_int(1,100)==face end)
        end
        local function quality(tier,slots)
            return find_seed(function()
                for slot=1,slots do
                    local seat=(slot-1)//3+1
                    if Common.tier(Build.effective_bonus(c.hero(seat).build,'UG_013'),GameAPI.get_random_int(0,999))~=tier then return false end
                    GameAPI.get_random_int(0,5)
                end
                return true
            end)
        end
        local common_seed,refined_seed=quality(1,3*count),quality(2,3)
        local function enemy(kind,hp)
            for _,p in ipairs({{350,120},{500,-380},{-440,190},{100,-600},{550,480},{-650,290}}) do
                local obj=ctx.enemies.spawn(p[1],p[2],{kind=kind,hp=hp,stationary=true,fixture=true})
                if obj then return obj end
            end
            error('no legal enemy spawn')
        end
        local function damage(stage,n,aid)
            room.park()
            for seat=1,count do
                local h=c.hero(seat)
                local s=seat==1 and n or 0
                local a=seat==1 and aid or 0
                local p=h.unit:get_point()
                local foe=enemy('EN_001',1000)
                room.place(foe,p:get_x()+80,p:get_y())
                for _,face in ipairs({100,1}) do
                    local before,hits=foe.unit:get_hp(),foe.hits
                    local shot=assert(c.cast_spell(h,'SP_003',foe))
                    local previous=y3.math.get_random_seed()
                    y3.game.set_random_seed(seeds[face])
                    await(function()return foe.hits>hits end,22,'starter impact')
                    y3.game.set_random_seed(previous)
                    local after=foe.unit:get_hp()
                    ctx.record('REFINE_HIT',('stage=%s seat=%d key=%s foe=%d face=%d before=%.6f after=%.6f stacks=%d aid=%d'):format(
                        stage,seat,shot.key,foe.id,face,before,after,stacks(seat),h.build.rescue_power_stacks or 0))
                    local expected=10*(1+.1*a)*(face==1 and (1.5+.01*s+.3*a) or 1)
                    check(('hit_%s_p%d_%d'):format(stage,seat,face),math.abs(before-after-expected)<.012)
                end
                c.remove(foe,'refine_hit_complete')
            end
        end
        local function give_crit_chance()
            for seat=1,count do assert(c.apply_upgrade(c.hero(seat),'UG_009',1)) end
        end
        give_crit_chance()
        snapshot('zero',0);damage('zero',0,0)
        local function new_level(target)
            local s=g.state()
            assert(s.level+1==target and not g.paused())
            room.park()
            local pct=100+Build.effective_bonus(c.hero(1).build,'UG_012')
            local n=math.ceil(((s.threshold-s.xp)*100-s.xp_remainder)/(6*pct))
            for _=1,n do
                local a=enemy('EN_005',10)
                room.place(a,0,0);a.unit:kill_by(c.hero(1).unit)
            end
            await(function()return #g.orbs()==n end,35,'ordinary enemy drops');wait(2)
            local previous=y3.math.get_random_seed()
            for i,o in ipairs(g.orbs()) do
                room.place(c.hero(1),o.x,o.y)
                if i==n then y3.game.set_random_seed(common_seed) end
                local ok,why=g.try_pickup(o.id,1)
                assert(ok and why=='picked','level shard '..tostring(why))
            end
            y3.game.set_random_seed(previous)
            assert(g.paused() and g.state().level==target)
        end
        local function select_card(s,tier)
            for _,card in ipairs(s.choices) do
                if tier and card.category=='generic' and card.tier==tier and not excluded[card.id] then return card end
                if not tier and card.id~='SP_003' and (card.category=='new_spell' or card.category=='spell_level') then return card end
            end
            for _,card in ipairs(s.choices) do
                if not tier and card.id~='SP_003' and not excluded[card.id] and (card.category~='generic' or card.tier~=1) then return card end
            end
            error('no suitable actual option at '..s.kind..' level '..s.level..' tier '..tostring(tier))
        end
        local function request(seat,card)
            local s=g.choice_state(seat)
            return {round=s.round,batch_id=s.batch_id,reward_id=s.reward_id,revision=s.revision,option=card.id,origin='ui'}
        end
        local function resend(req,stage,reason)
            owners('send_'..stage,function(seat)
                if seat==1 then y3.sync.send('mifa_choice',req) end
                return true
            end)
            await(function()return replies[req.reward_id..'/'..reason] end,42,stage..' '..reason)
            ctx.record('REFINE_REPLAY',('stage=%s reward=%s revision=%d option=%s reason=%s'):format(stage,req.reward_id,req.revision,req.option,reason))
        end
        local function click(stage,seat,card)
            local req=request(seat,card)
            local frames=0
            owners(stage..'_p'..seat,function(id)
                if id~=seat or replies[req.reward_id..'/applied'] then return true end
                local s,u=g.choice_state(id),v.inspect()
                if u.visible and not u.submitted and u.reward_id==req.reward_id and u.revision==req.revision and u.visible_button_count==#s.choices then
                    frames=frames+1
                    for i,b in ipairs(u.buttons) do
                        if b.visible and b.id==card.id and (frames-1)%8==0 then v.test_native_click(i);break end
                    end
                end
                return false
            end)
            return req
        end
        local function describe(level,seat,card)
            local s=g.choice_state(seat)
            ctx.record('REFINE_HAND',('level=%d seat=%d kind=%s reward=%s revision=%d option=%s tier=%d category=%s roll=%s'):format(level,seat,s.kind,
                s.reward_id,s.revision,card.id,card.tier or 0,card.category,tostring(card.roll or '-')))
        end
        local function attendant_rewards(level)
            local seq=0
            while g.paused() do
                seq=seq+1;assert(seq<6)
                for seat=1,count do
                    local s=g.choice_state(seat)
                    if s.reward_id and not s.submitted then click('child_'..level..'_'..seq,seat,select_card(s)) end
                end
            end
        end
        local final_req
        for level=2,16 do
            new_level(level)
            if level==16 then
                local s=g.choice_state(1)
                local first=s.choices[1]
                assert(first.category=='generic' and first.tier==1)
                describe(level,1,first)
                for _=1,s.remaining_ticks+1 do if g.paused() then g.control_step() end end
                assert(not g.paused(),'timeout closed')
                snapshot('timeout',2)
                break
            end
            local selected={}
            for seat=1,count do
                local tier=(level==4 or level==8 or level==12) and 1 or nil
                selected[seat]=select_card(g.choice_state(seat),tier)
            end
            if level==4 then
                wait(5);room.capture('hand',true)
                snapshot('visible',0)
            elseif level==8 then
                local old=request(1,selected[1])
                local state=g.choice_state(1)
                wait(5)
                local old_seed=y3.math.get_random_seed()
                y3.game.set_random_seed(refined_seed)
                owners('paid_redraw',function(id)return id~=1 or v.test_native_click('reroll') end)
                await(function()return g.choice_state(1).revision==old.revision+1 end,45,'reroll revision')
                y3.game.set_random_seed(old_seed)
                check('one_reroll_spent',g.choice_state(1).rerolls==state.rerolls-1)
                resend(old,'old_hand','stale_offer')
                snapshot('redraw',1)
                selected[1]=select_card(g.choice_state(1),2)
            end
            for seat=count,1,-1 do
                local card=selected[seat]
                describe(level,seat,card)
                if seat==1 and level==4 then snapshot('peers_confirmed',0) end
                local req=click('level'..level,seat,card)
                if seat==1 and level==4 then
                    resend(req,'duplicate','already_submitted')
                    snapshot('one',1);damage('one',1,0)
                elseif seat==1 and level==8 then snapshot('higher',1)
                elseif seat==1 and level==12 then
                    final_req=req;resend(req,'second_duplicate','already_submitted')
                    snapshot('two',2);damage('two',2,0);room.capture('damage')
                end
            end
            attendant_rewards(level)
            if level==12 and count>1 then
                room.open('aid',{'RL_011'})
                room.park()
                local partner=c.hero(count)
                local oldlife=partner.life
                local attacker=enemy('EN_001',1000)
                local p=partner.unit:get_point()
                room.place(attacker,p:get_x()+30,p:get_y())
                local before=y3.math.get_random_seed()
                y3.game.set_random_seed(seeds[100])
                assert(c.melee(attacker,partner,5000,160))
                y3.game.set_random_seed(before)
                await(function()return partner.ghost_unit end,25,'fallen partner')
                c.remove(attacker,'refine_aid_downed')
                local mark=partner.ghost_unit:get_point()
                room.place(c.hero(1),mark:get_x()+40,mark:get_y())
                await(function()return partner.life==oldlife+1 and c.alive(partner) end,110,'completed rescue')
                snapshot('synergy',2);damage('synergy',2,1)
                await(function()return not partner.unit:has_state('无敌') end,60,'rescue protection expired')
            end
        end
        room.defeat_and_return();room.start(2)
        resend(final_req,'old_round','wrong_round')
        snapshot('restart',0)
        for seat=1,count do check('restart_owned_p'..seat,not g.has_relic(seat,'RL_015') and not g.has_relic(seat,'RL_011')) end
        give_crit_chance();damage('restart',0,0);room.capture('final')
    end)
    return function(event,detail)
        if event=='CHOICE_INPUT_SYNC' then
            local reward,why=detail:match('reward=(%S+)'),detail:match('reason=(%S+)')
            replies[reward..'/'..why]=true
        end
    end
end
return Check
