-- A double-client range with prescribed new-spell identities. Normal slot gates, XP,
-- attribute offers, native buttons, reward submission and spell execution remain active.
local Build=require 'mifa_spell_build'
local Check={save_backend=require('mifa_piercing_check').save_backend}
local route={[3]='SP_007',[13]='SP_011',[22]='SP_010'}
local models={
    SP_007={suffix='SIZE',stat='radius',unit='厘米',tier=2,percent=17,preview='170 → 198.9 厘米'},
    SP_011={suffix='RANGE',stat='cast_range',unit='厘米',tier=1,percent=10,preview='900 → 990 厘米'},
    SP_010={suffix='LIFE',stat='duration',unit='秒',tier=2,percent=15,preview='4.4 → 5.05 秒'},
}
function Check.reward_combat(combat)
    return setmetatable({preview_upgrade=function(hero,id,tier,level)
        local card=combat.preview_upgrade(hero,id,tier,level)
        if card and card.category=='new_spell' and id~=route[level] then return nil end
        return card
    end},{__index=combat})
end

local function close(a,b) return a~=nil and b~=nil and math.abs(a-b)<.001 end
local fields={'damage','radius','cast_range','duration','frequency','spell_level'}
local function clear_enemies(combat)
    for _,enemy in ipairs(combat.enemies()) do combat.remove(enemy,'spell_attributes_range') end
end

local function check_range(ctx,spell,spawn,await,check)
    local combat=ctx.combat
    clear_enemies(combat)
    -- Repeat both casts on the same lane so obstacles and native target placement agree.
    for _,seat in ipairs({2,1}) do
        local h=combat.hero(seat)
        h.unit:set_point(ctx.point(0,0),false)
        local origin=h.unit:get_point()
        local ox,oy=origin:get_x(),origin:get_y()
        local value=combat.spell_stats(h,spell)[models[spell].stat]
        local function target(x,y) return spawn(x,y,'EN_001',8000) end
        local function hits(a,count)
            return a.hits==count and close(a.unit:get_hp(),8000-count*combat.spell_stats(h,spell).damage)
        end
        local detail
        if spell=='SP_007' then
            local area=assert(combat.cast_spell(h,spell))
            local edge=target(area.x+185,area.y)
            local outside=target(area.x+210,area.y)
            local trigger=target(area.x,area.y)
            await(function()return area.ended~=nil end,48,'mark did not fire')
            assert(area.ended=='contact' and close(area.radius,value) and hits(trigger,1)
                and hits(edge,seat==1 and 1 or 0) and hits(outside,0))
            detail=('radius=%.3f distance=185 edge=%d outer=210 outside=%d core=%d edge_hp=%.3f')
                :format(area.radius,edge.hits,outside.hits,trigger.hits,edge.unit:get_hp())
        elseif spell=='SP_011' then
            local near=target(ox+160,oy)
            local edge=target(ox+950,oy)
            local outside=target(ox+1070,oy)
            assert(not combat.cast_spell(h,spell,outside))
            local shot=combat.cast_spell(h,spell,edge)
            if seat==2 then assert(not shot);shot=assert(combat.cast_spell(h,spell,near)) else assert(shot) end
            await(function()return shot.cancel_reason~=nil end,26,'missile did not end')
            local traveled=math.sqrt((shot.x-ox)^2+(shot.y-oy)^2)
            assert(shot.cancel_reason=='range' and close(traveled,value) and hits(near,1)
                and hits(edge,seat==1 and 1 or 0) and hits(outside,0))
            detail=('reach=%.3f traveled=%.3f distance=950 edge=%d outer=1070 outside=%d core=%d edge_hp=%.3f')
                :format(value,traveled,edge.hits,outside.hits,near.hits,edge.unit:get_hp())
        else
            local enemy=target(ox+110,oy)
            local pet=assert(combat.cast_spell(h,spell))
            await(function()return pet.ended~=nil end,110,'familiar did not expire')
            assert(pet.ended=='expired' and close(pet.age/Build.hz,value) and not pet.body
                and pet.hits==(seat==1 and 5 or 4) and hits(enemy,pet.hits))
            detail=('duration=%.3f ticks=%d attacks=%d target_hits=%d target_hp=%.3f')
                :format(value,pet.age,pet.hits,enemy.hits,enemy.unit:get_hp())
        end
        ctx.record('ATTRIBUTE_COMBAT',('spell=%s seat=%d %s'):format(spell,seat,detail))
        check(spell..'_combat_'..seat,true)
        clear_enemies(combat)
        if seat==2 then h.unit:set_point(ctx.point(-610,380),false) end
    end
end

function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'ATTRIBUTE',300,function(wait,await,check,owners)
        local combat,growth=ctx.combat,ctx.growth
        assert(ctx.expected_players==2 and ctx.expanded_spells and ctx.expedition)
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6)
        owners('start',function(seat)return seat==2 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,100,'battle start')
        local h,_,ox,oy,spawn=require('mifa_cardinal_check').field_targets_and_cards(ctx,wait,await,owners,'spellattributes')
        local function click(seat,id)
            local state,ui=growth.choice_state(seat),ctx.choice_view.inspect()
            if not ui.visible or ui.reward_id~=state.reward_id then return false end
            for i,card in ipairs(state.choices) do
                if card.id==id and ui.buttons[i].id==id then return ctx.choice_view.test_native_click(i) end
            end
            return false
        end
        local function ordinary(state,required)
            local generic,owned
            for _,card in ipairs(state.choices) do
                if required and card.id==required then return card.id end
                if card.id=='UG_006' or card.id=='UG_008' then generic=generic or card end
                if card.category=='spell_level' and (not owned or owned.before>card.before) then owned=card end
            end
            assert(not required,'missing new spell '..tostring(required))
            local card=assert(generic or owned or state.choices[1])
            assert(card.id~='UG_007','unexpected global radius upgrade')
            return card.id
        end
        local function attribute(spell)
            local spec=models[spell]
            local wanted=spell..'_'..spec.suffix
            local before={}
            owners('view_'..spell,function(seat)
                local s,ui=growth.choice_state(seat),ctx.choice_view.inspect()
                if s.kind~='spell_upgrade' or s.spell_id~=spell or not ui.visible or ui.reward_id~=s.reward_id then return false end
                for i,c in ipairs(s.choices) do
                    if c.id==wanted then
                        local b=ui.buttons[i]
                        if not b or not b.visible or b.id~=c.id or b.values~=spec.preview or c.unit~=spec.unit
                            or c.tier~=spec.tier or c.delta~=spec.percent or not b.description:find('+'..spec.percent..'%',1,true) then return false end
                        ctx.record('ATTRIBUTE_PANEL',('seat=%d spell=%s option=%s before=%.3f after=%.3f tier=%d percent=%d preview=%s')
                            :format(seat,spell,c.id,c.before,c.after,c.tier,c.delta,b.values:gsub(' ','_')))
                        if arg.lua_mifa_capture=='yes' then GameAPI.screenshot_func_for_lua('MifaArenaCaptures',
                            ('attribute_%s_p%d_%s'):format(ctx.run,seat,spell),1280,720) end
                        return true
                    end
                end
                return false
            end)
            for seat=1,2 do
                local hero=combat.hero(seat)
                before[seat]={}
                for _,id in ipairs(hero.build.slots) do before[seat][id]=combat.spell_stats(hero,id) end
            end
            wait(5)
            owners('select_'..spell,function(seat)return click(seat,seat==1 and wanted or spell..'_RATE') end)
            await(function()return not growth.paused() end,100,'attribute unconfirmed')
            for seat=1,2 do
                local hero=combat.hero(seat)
                local changed=seat==1 and spec.stat or 'frequency'
                local comparisons=0
                for _,id in ipairs(hero.build.slots) do
                    local now=combat.spell_stats(hero,id)
                    for _,field in ipairs(fields) do
                        local old=before[seat][id][field]
                        if id==spell and field==changed then assert(now[field]>old)
                        else
                            assert(now[field]==old,'other stat changed '..id..' '..field)
                            if old~=nil then comparisons=comparisons+1 end
                        end
                    end
                end
                ctx.record('ATTRIBUTE_ISOLATION',('seat=%d spell=%s selected=%s old=%.3f current=%.3f unchanged=%d')
                    :format(seat,spell,changed,before[seat][spell][spec.stat],combat.spell_stats(hero,spell)[spec.stat],comparisons))
            end
            check_range(ctx,spell,spawn,await,check)
        end
        for level=2,22 do
            local s=growth.state()
            assert(s.level==level-1)
            for _=1,math.ceil((s.threshold-s.xp)/6) do spawn(ox,oy,'EN_005',10).unit:kill_by(h.unit) end
            await(function()return growth.choice_state(1).kind=='level' and growth.state().level==level end,100,'XP level '..level)
            wait(5)
            local spell=route[level]
            local batch=growth.choice_state(1).batch_id
            local ids={}
            for seat=1,2 do ids[seat]=ordinary(growth.choice_state(seat),spell) end
            owners('level_'..level,function(seat)return click(seat,ids[seat]) end)
            if spell then attribute(spell) else
                await(function()return growth.choice_state(1).batch_id~=batch end,100,'level still pending')
                while growth.paused() do
                    wait(5)
                    local queued=growth.choice_state(1).batch_id
                    owners('queued_'..queued,function(seat)
                        local current=growth.choice_state(seat)
                        return not current.reward_id or click(seat,current.choices[1].id)
                    end)
                    await(function()return growth.choice_state(1).batch_id~=queued end,100,'queued level')
                end
            end
        end
        owners('finished',function()return not growth.paused() and #combat.projectiles()==0 and #combat.familiar.instances()==0 end)
    end)
end
return Check
