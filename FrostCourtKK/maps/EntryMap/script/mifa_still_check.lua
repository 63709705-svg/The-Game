local Check={}
local Seed=require 'mifa_relic_offer_seed'

function Check.start(ctx)
    local suite,count=arg.lua_mifa_chest_check,ctx.expected_players
    local c,g,v=ctx.combat,ctx.growth,ctx.choice_view
    local duo=count==2
    ctx.record('STILL_CATALOG','cards='..table.concat(require('mifa_relics').order,','))
    return require('mifa_native_scenario').start(ctx,suite:upper(),200,function(wait,await,check,owners)
        local function point(seat)
            local p=c.hero(seat).unit:get_point()
            return p:get_x(),p:get_y()
        end
        local function place(seat,x,y)
            local u=c.hero(seat).unit
            u:stop();u:set_point(ctx.point(x,y),false)
        end
        local function capture(stage)
            if arg.lua_mifa_capture~='yes' then return end
            y3.player.with_local(function(p)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(suite,ctx.run,p:get_id(),stage),1280,720)
            end)
        end
        local function state(seat)return c.still_stride_state(c.hero(seat)) end
        local function hud(stage)
            y3.player.with_local(function(p)
                local seat=p:get_id()
                local s=state(seat)
                local h=ctx.growth_view.inspect().build_text
                if seat==1 then
                    assert(h:find(('静候疾行 %d/5 · 移速 +%d%%'):format(s.stacks,s.percent),1,true),'stale HUD '..stage)
                else assert(not h:find('静候疾行',1,true),'another seat HUD '..stage) end
                local caption=h:gsub('　','_'):gsub('%s','_')
                ctx.record('STILL_HUD',('stage=%s seat=%d stacks=%d caption=%s'):format(stage,seat,s.stacks,caption))
            end)
        end
        local function sample(stage,n)
            for seat=1,count do
                local s=state(seat)
                local d=ctx.duo_stride.state(seat)
                local x,y=point(seat)
                local h=c.hero(seat)
                ctx.record('STILL_SAMPLE',('stage=%s n=%d seat=%d x=%.6f y=%.6f stacks=%d held=%d pct=%d stationary=%d moved=%d speed=%.5f road=%.4f duo=%.4f expires=%d'):
                    format(stage,n,seat,x,y,s.stacks,s.owned and 1 or 0,s.percent,s.still_ticks,s.moving_ticks,
                        h.unit:get_attr('移动速度'),ctx.road.state(h).bonus,d.bonus,d.expires or 0))
            end
        end
        local function key(stage,down)
            y3.player.with_local(function(p)
                ctx.record('STILL_KEY',('stage=%s seat=%d key=W down=%d'):format(stage,p:get_id(),down and 1 or 0))
                ctx.set_local_key('W',down,'injected')
            end)
        end
        owners('ready',function()local m=ctx.round_view.inspect().meta;return m and m.status=='ready' end)
        owners('role',function(seat)return ctx.role_selection.chosen(seat) or ctx.round_view.test_native_click('CH_001') end)
        await(ctx.role_selection.ready,95,'role selection');wait(6)
        owners('depart',function(seat)return seat~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,95,'expedition')
        ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false);c.set_autocast(false)
        for _,e in ipairs(c.enemies()) do c.remove(e,'still_stride_field') end
        local function chest(n,id,peer)
            place(1,0,0)
            if duo then place(2,-450,500) end
            ctx.seek_next_chest()
            await(function()return ctx.chest.target()~=nil end,40,'natural chest')
            local b=ctx.chest.target()
            assert(b.source=='natural' and b.id=='ob014_'..n)
            local old=y3.math.get_random_seed()
            local found
            for i=1,1024 do
                local seed=20261206+7919*i
                y3.game.set_random_seed(seed)
                if Seed.for_owner(ctx,1,id)==seed and (not duo or Seed.for_owner(ctx,2,peer)==seed) then found=seed;break end
            end
            y3.game.set_random_seed(assert(found))
            ctx.record('STILL_BOX_SEED',('chest=%s seed=%d'):format(b.id,found))
            place(1,b.x,b.y+75)
            await(function()return ctx.chest.target()~=b end,24,'chest pickup')
            y3.game.set_random_seed(old);wait(6)
            local initial={}
            for seat=1,count do initial[seat]=g.choice_state(seat).reward_id end
            owners('panel_'..n,function(seat)
                local s,u=g.choice_state(seat),v.inspect()
                if not u.visible or u.reward_id~=s.reward_id or u.revision~=s.revision then return false end
                local ids={}
                for i,card in ipairs(s.choices) do
                    if not u.buttons[i].visible or u.buttons[i].id~=card.id then return false end
                    ids[i]=card.id
                end
                ctx.record('STILL_BOX_PANEL',('seat=%d chest=%s reward=%s cards=%s target=%s'):
                    format(seat,b.id,s.reward_id,table.concat(ids,','),seat==1 and id or peer))
                return true
            end)
            if n==1 then wait(10);capture('item');wait(4) end
            local frame=0
            owners('pick_'..n,function(seat)
                local s,u=g.choice_state(seat),v.inspect()
                local target=seat==1 and id or peer
                if s.reward_id~=initial[seat] then return true end
                if s.submitted then return s.selected==target end
                frame=frame+1
                if (frame-1)%10==0 and s.revision==u.revision and s.reward_id==u.reward_id then
                    for i,card in ipairs(s.choices) do if card.id==target then v.test_native_click(i);break end end
                end
                return false
            end)
            assert(not g.paused() and g.has_relic(1,id))
        end
        chest(1,'RL_022','RL_014')
        if duo then chest(2,'RL_017','RL_018') end
        local function lane()
            place(1,duo and 800 or 1000,-350)
            if duo then place(2,800,-850) end
            wait(1)
        end
        local function charge()
            lane()
            if duo then
                await(function()return state(1).stacks==5 and ctx.road.state(c.hero(1)).bonus==0 end,130,'five stacks')
            else
                await(function()return state(1).stacks==0 and state(1).still_ticks==0 end,3,'stationary origin')
                sample('charge',0)
                for n=1,120 do
                    wait(1);sample('charge',n)
                    if n==20 or n==80 or n==100 or n==120 then hud('stand'..n) end
                end
                capture('full')
            end
        end
        local function contact(stage)
            local x,y=point(1)
            place(2,x,y-80)
            ctx.record('STILL_CONTACT','stage='..stage..' mover=2')
        end
        local function drive(stage,limit,midcontact)
            local n,moves=0,0
            local prevx,prevy=point(1)
            sample(stage,0);key(stage,true)
            repeat
                wait(1);n=n+1
                local x,y=point(1)
                if math.abs(x-prevx)>.001 or math.abs(y-prevy)>.001 then moves=moves+1 end
                prevx,prevy=x,y
                sample(stage,n)
                if midcontact and moves==48 and not ctx.duo_stride.state(1).expires and not midcontact.done then
                    midcontact.done=true;contact(stage)
                end
                if stage=='late' and moves==115 then hud('stride_only');capture('stride_only') end
                assert(n<=limit+35,'uninterrupted motion '..stage)
            until moves>=limit
            key(stage,false)
            wait(6)
        end
        charge()
        if not duo then
            drive('drain',123)
            hud('empty');capture('empty')
            -- Both subsegments use an actual native locomotion order and its
            -- synchronous stop at the measured sixteenth moving combat tick.
            lane()
            await(function()return state(1).stacks==5 end,125,'recharge for interruption')
            local hero=c.hero(1).unit
            local nx,ny=point(1)
            local function order(label,go)
                ctx.record('STILL_NATIVE_ORDER',('stage=%s action=%s'):format(label,go and 'move_to_pos' or 'stop'))
                if go then hero:move_to_pos(ctx.point(nx+700,ny)) else hero:stop() end
            end
            sample('short',0);order('first',true)
            local n=0
            repeat wait(1);n=n+1;sample('short',n);assert(n<35) until state(1).moving_ticks==16
            order('first',false)
            for i=1,8 do wait(1);n=n+1;sample('short',n);assert(state(1).moving_ticks==16 and state(1).stacks==5,'short stop changed remainder') end
            hud('short_stop');capture('short_stop');order('second',true)
            repeat wait(1);n=n+1;sample('short',n);assert(n<55) until state(1).stacks==4
            order('second',false)
        else
            await(function()return not ctx.duo_stride.state(1).expires and ctx.tick()>=ctx.duo_stride.state(1).ready_at end,210,'ready to touch')
            contact('early')
            await(function()return ctx.duo_stride.state(1).expires~=nil end,10,'first contact')
            wait(40);hud('both');capture('both')
            drive('early',124)
            charge()
            await(function()return ctx.tick()>=ctx.duo_stride.state(1).ready_at end,210,'second touch ready')
            drive('late',184,{})
            hud('baseline');capture('baseline')
        end
        check('complete',g.has_relic(1,'RL_022') and (not duo or not g.has_relic(2,'RL_022')))
    end)
end
return Check
