local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_023'
local function capture(ctx,wait,stage,g)
    if arg.lua_mifa_capture~='yes' then return end
    ctx.set_test_pause(true);wait(3)
    y3.player.with_local(function(viewer)
        local die,ring
        if g then die,ring=ctx.combat.dice.inspect_view(g) end
        local out=('stage=%s viewer=%d die=%d ring=%d width=%.1f height=%.1f'):
            format(stage,viewer:get_id(),die and die.visible and 1 or 0,ring and ring.visible and 1 or 0,
            y3.ui.get_window_width(),y3.ui.get_window_height())
        if die and die.visible then
            out=out..(' x=%.3f y=%.3f display=%d rotation=%.5f scale=%.5f'):format(die.x,die.y,die.value,die.angle,die.scale)
        end
        if ring and ring.visible then
            out=out..(' cx=%.3f cy=%.3f rx=%.3f ry=%.3f'):format(ring.cx,ring.cy,ring.rx,ring.ry)
        end
        ctx.record('DICECHECK_SCREEN',out)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('dice_%s_p%d_%s'):format(ctx.run,viewer:get_id(),stage),1280,720)
    end)
    wait(2);ctx.set_test_pause(false)
end
local function seed_for(first,second)
    -- Select actual reproducible test streams covering specified face values. Production never sets a seed.
    for i=1,1024 do
        local seed=20261202+i*7919
        y3.game.set_random_seed(seed)
        local a,b=GameAPI.get_random_int(1,6),GameAPI.get_random_int(1,6)
        if a==first and (not second or b==second) then return seed end
    end
    error('no suitable Y3 test stream')
end
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'DICECHECK',220,function(wait,await,check,owners)
        local c,mod=ctx.combat,ctx.combat.dice
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6);owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'expedition did not start')
        local cards=require 'mifa_cardinal_check'
        local one,origin,ox,oy,spawn,_,level_up=cards.field_targets_and_cards(ctx,wait,await,owners,'dice')
        local two=c.hero(2)
        cards.earn_final_cards(level_up)
        local function rank(n)
            one.unit:stop();one.unit:set_point(origin,false)
            level_up(21+n,function(id)return (n==1 or id==1) and SPELL or 'SP_003' end)
            wait(3)
            owners('hud'..n,function(id)
                local level=id==1 and n or 1
                return c.spell_stats(c.hero(id),SPELL).spell_level==level and
                    (ctx.growth_view.inspect().build_text or ''):find('掷命方 '..level..'级',1,true)~=nil
            end)
        end
        local function clear()
            for _,a in ipairs(c.enemies()) do c.remove(a,'dice_field') end
        end
        local saved=y3.math.get_random_seed()
        local low,high=seed_for(1),seed_for(6,3)
        y3.game.set_random_seed(saved)
        local function run(phase,seed,count)
            clear()
            local sides={one,two}
            for i,h in ipairs(sides) do
                h.unit:stop();h.unit:set_point(ctx.point(ox+(i==1 and -220 or 260),oy-140),false);h.unit:set_facing(0,0)
            end
            wait(3)
            local targets,casts={},{}
            for i=1,count do
                local h=sides[i]
                local p=h.unit:get_point()
                local nextp=p:get_point_offset_vector(h.unit:get_facing(),360)
                local x,y,tx,ty=p:get_x(),p:get_y(),nextp:get_x(),nextp:get_y()
                local dx,dy=(tx-x)/360,(ty-y)/360
                ctx.record('DICECHECK_POSE',('phase=%s source=%d x=%.3f y=%.3f tx=%.3f ty=%.3f'):format(phase,h.id,x,y,tx,ty))
                for _,v in ipairs({{'center',0,0},{'band130',0,130},{'band155',0,155},{'outside',0,192},{'under_roll',-190,0}}) do
                    local a=spawn(tx+dx*v[2]-dy*v[3],ty+dy*v[2]+dx*v[3],'EN_001',8000)
                    local pt=a.unit:get_point();targets[#targets+1]=a
                    ctx.record('DICECHECK_TARGET',('phase=%s lane=%d role=%s target=%d x=%.3f y=%.3f'):
                        format(phase,i,v[1],a.id,pt:get_x(),pt:get_y()))
                end
            end
            if phase=='low' then capture(ctx,wait,'idle') end
            for i=1,count do casts[i]=assert(c.cast_spell(sides[i],SPELL)) end
            local last=-1
            local expected={}
            await(function()
                local age=casts[1].age
                if age==last then return casts[1].ended~=nil end
                assert(age==last+1,'unobserved roll age');last=age
                for _,g in ipairs(casts) do
                    ctx.record('DICECHECK_PATH',('phase=%s cast=%d source=%d age=%d x=%.3f y=%.3f spin=%.3f height=%.3f face=%d stage=%s'):
                        format(phase,g.id,g.source.id,g.age,g.x,g.y,g.spin,g.height,g.face or 0,g.stage))
                end
                for _,a in ipairs(targets) do
                    ctx.record('DICECHECK_HP',('phase=%s age=%d target=%d hp=%.3f'):format(phase,age,a.id,a.unit:get_hp()))
                end
                if age==2 then
                    for i=1,count do
                        local h=sides[i];h.unit:set_facing(180,0)
                    end
                end
                if phase=='low' and age==4 then capture(ctx,wait,'rolling',casts[1]) end
                if age==11 then
                    y3.game.set_random_seed(seed)
                    for i=1,count+1 do expected[i]=GameAPI.get_random_int(1,6) end
                    y3.game.set_random_seed(seed)
                    ctx.record('DICECHECK_STREAM',('phase=%s seed=%d count=%d expected=%s'):format(phase,seed,count,table.concat(expected,',')))
                end
                if age==12 then
                    for i,g in ipairs(casts) do assert(g.face==expected[i],'face differs from independently replayed Y3 draw') end
                    local next_draw=GameAPI.get_random_int(1,6)
                    assert(next_draw==expected[count+1],'wrong number of Y3 draws at settlement')
                    ctx.record('DICECHECK_CURSOR',('phase=%s next_draw=%d'):format(phase,next_draw))
                    if phase=='low' then capture(ctx,wait,'face_low',casts[1])
                    elseif phase=='pair' then capture(ctx,wait,'face_high',casts[1]) end
                end
                if phase=='pair' and age==13 then capture(ctx,wait,'blast',casts[1]) end
                return casts[1].ended~=nil
            end,28,'die did not finish')
            for _,g in ipairs(casts) do assert(g.ended=='completed') end
            check('field_'..phase,#mod.instances()==0)
            if phase=='pair' then capture(ctx,wait,'expired',casts[1]) end
            clear()
        end
        rank(1);run('low',low,1)
        rank(2);run('pair',high,2);run('repeat',low,1)
        -- Both seats also own four-way runes. Move them off one another's firing lanes before enabling all autos.
        one.unit:stop();one.unit:set_point(ctx.point(ox-1200,oy+450),false)
        two.unit:stop();two.unit:set_point(ctx.point(ox+1200,oy-450),false)
        local start=ctx.tick();c.set_autocast(true)
        await(function()return #mod.instances()==2 end,90,'no ordinary casts')
        c.set_autocast(false)
        local auto=mod.instances()
        check('natural',auto[1].source~=auto[2].source,('waited=%d'):format(ctx.tick()-start))
        wait(4)
        y3.game.set_random_seed(high)
        c.finish_round();wait(12)
        local first=GameAPI.get_random_int(1,6)
        ctx.record('DICECHECK_CANCEL_RNG',('seed=%d first=%d'):format(high,first))
        y3.game.set_random_seed(saved)
        owners('finished',function()return #mod.instances()==0 and auto[1].ended=='round_ended' and auto[2].ended=='round_ended'
            and not auto[1].face and not auto[2].face and first==6 end)
    end)
end
return Check
