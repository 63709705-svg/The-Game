-- Two owners in the tuned expansion field. Only enemy placement, ordinary kills and button input are driven.
local Check={}
-- This short field fixture stops in battle. An unexpected settlement must never reach native player storage.
local function no_storage() error('piercing_fixture_cannot_access_player_storage',0) end
Check.save_backend={read=no_storage,write=no_storage,upload=no_storage}
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'PIERCING',130,function(wait,await,check,owners)
        assert(ctx.expected_players==2 and ctx.expedition and ctx.pace_profile=='tuned' and ctx.expanded_spells)
        local combat=ctx.combat
        owners('prepare',function() return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6)
        owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'normal expedition did not open')
        local hero,origin,ox,oy,spawn,_,level_up=require('mifa_cardinal_check').field_targets_and_cards(ctx,wait,await,owners,'piercing')
        local partner=combat.hero(2)
        local function pick(first,second) return function(id) return id==1 and first or second or first end end
        level_up(2,pick('UG_008'))
        level_up(3,pick('SP_006'))
        level_up(4,pick('UG_008'))
        level_up(5,pick('SP_006','SP_003'))
        level_up(6,pick('SP_011','SP_003'))
        local function owned(rank)
            local stats=combat.spell_stats(hero,'SP_011')
            assert(stats.spell_level==rank and combat.spell_stats(partner,'SP_011').spell_level==0)
            assert(combat.spell_stats(hero,'SP_006').spell_level==2 and combat.spell_stats(partner,'SP_006').spell_level==1)
            owners('owner_hud_'..rank,function(id)
                local text=ctx.growth_view.inspect().build_text or ''
                if id==1 then return text:find('贯烛矢 '..rank..'级',1,true)~=nil and text:find('四向契石 2级',1,true)~=nil end
                return text:find('四向契石 1级',1,true)~=nil and text:find('贯烛矢',1,true)==nil
            end)
        end
        owned(1)
        local far,near,middle,off=spawn(ox+390,oy),spawn(ox+100,oy),spawn(ox+235,oy),spawn(ox+230,oy+160)
        assert(not combat.cast_spell(partner,'SP_011',far))
        local function actual_line(rank,before,damage)
            local shot=assert(combat.cast_spell(hero,'SP_011',far))
            assert(shot.effect and shot.snapshot.spell_level==rank and math.abs(shot.damage-damage)<.001)
            await(function()return near.hits==rank end,8,'first target missed')
            -- The already-hit mob is put on the path again in front of the moving arrow.
            near.unit:set_point(ctx.point(ox+600,oy),false)
            await(function()return shot.cancel_reason~=nil end,20,'projectile outlived its range')
            assert(shot.cancel_reason=='range' and not shot.effect and #combat.projectiles()==0 and off.hits==0)
            local after=before-damage
            for _,target in ipairs({near,middle,far}) do
                assert(target.hits==rank and math.abs(target.unit:get_hp()-after)<.02)
            end
            check('piercing_line_'..rank,true,
                ('key=%s near=%d middle=%d far=%d off=%d damage=%.3f actual=%.2f range=%.3f'):format(
                    shot.key,near.id,middle.id,far.id,off.id,damage,after,math.sqrt((shot.x-ox)^2+(shot.y-oy)^2)))
            near.unit:set_point(ctx.point(ox+100,oy),false)
        end
        actual_line(1,800,140)
        level_up(7,pick('SP_011','SP_007'))
        owned(2)
        actual_line(2,660,154)
        for _,target in ipairs({near,middle,far,off}) do combat.remove(target,'piercing_fixture_cleanup') end
        hero.unit:set_point(origin,false)
        owners('finished',function()return #combat.projectiles()==0 end)
    end)
end
return Check
