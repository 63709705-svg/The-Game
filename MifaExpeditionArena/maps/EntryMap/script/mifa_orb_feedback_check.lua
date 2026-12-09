-- P1 sees full effects and hears the ordinary mix. P2 sees low density and receives zero-volume sounds.
-- Both execute the identical, real two-seat combat simulation.
local Check={}
function Check.run(ctx,wait,await,check,owners,place,mob)
    local combat,feedback=ctx.combat,ctx.feedback
    local p1,p2=combat.hero(1),combat.hero(2)
    local saved={}
    for _,h in ipairs({p1,p2}) do saved[h.id]=h.unit:get_point() end
    place(p1,-350,0)
    place(p2,380,310)
    local original_create,original_remove,original_cue=y3.particle.create,y3.particle.remove,feedback.cue
    local audio=require 'mifa_feedback'
    local original_play=audio.play_native
    local cues,fades,made,watched={},{},{},{}
    local volume_by_key={}
    local last_effect
    y3.particle.create=function(options)
        local fx=original_create(options)
        if options.type==102724 then fades[#fades+1]=fx end
        if options.height==80 or options.type==102724 then
            last_effect={fx=fx,kind=options.type,scale=options.scale,x=options.target:get_x(),y=options.target:get_y(),born=ctx.tick()}
        end
        return fx
    end
    y3.particle.remove=function(fx)
        local removed,existed=original_remove(fx)
        local mark=watched[fx]
        if mark then
            watched[fx]=nil
            ctx.record('ORB_FEEDBACK_RETIRE',('case=%s key=%s born=%d age=%d native_alive_before=%s retired=%d')
                :format(mark.case,mark.key,mark.born,ctx.tick()-mark.born,tostring(existed),IsValid(fx) and 0 or 1))
        end
        return removed,existed
    end
    audio.play_native=function(owner,key,point,volume,loop)
        local actual=owner:get_id()==2 and 0 or volume
        volume_by_key[key]=actual
        return original_play(owner,key,point,actual,loop)
    end
    feedback.cue=function(kind,point,source,token)
        if kind=='hit' then cues[token]=(cues[token] or 0)+1 end
        return original_cue(kind,point,source,token)
    end
    y3.player.with_local(function(p) feedback.set_density(p:get_id()==1 and 'full' or 'low') end)
    local function observe(name,shot,expected_fx,hp)
        local created=assert(last_effect)
        local effect=created.fx
        watched[effect]={case=name,key=shot.key,born=created.born}
        ctx.record('ORB_FEEDBACK_CASE',('case=%s key=%s source=%d cast=%d reason=%s hp=%.2f fades=%d sound_requests=%d')
            :format(name,shot.key,shot.source.id,shot.id,shot.cancel_reason or 'hit',hp,#fades,cues[shot.key] or 0))
        owners('orb_feedback_'..name,function(id)
            if (created.kind==102724)~=expected_fx or not effect.handle or not GameAPI.sfx_is_exist(effect.handle) then return false end
            local volume=volume_by_key[134299893]
            if volume==nil or (id==2)~=(volume==0) then return false end
            local density=feedback.inspect().density
            if density~=(id==1 and 'full' or 'low') then return false end
            ctx.record('ORB_FEEDBACK_VIEW',('seat=%d case=%s key=%s fx=%d x=%.3f y=%.3f scale=%.3f density=%s hit_volume=%d native_live=1')
                :format(id,name,shot.key,created.kind,created.x,created.y,created.scale,density,volume))
            if arg.lua_mifa_capture=='yes' then
                local stem=('build_%s_p%d_orb_%s'):format(ctx.run,id,name)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',stem,1600,900)
            end
            return true
        end)
        made[#made+1]=effect
    end
    wait(30)
    local victim=mob('EN_001',380,0,40)
    local normal=assert(combat.cast(p1,victim))
    await(function() return normal.resolved end,30,'normal_orb_contact')
    check('orb_hit_costs_ten',victim.hits==1 and victim.unit:get_hp()==30 and #fades==0 and cues[normal.key]==1)
    observe('hit',normal,false,victim.unit:get_hp())
    combat.remove(victim,'feedback_fixture')
    wait(26)
    victim=mob('EN_001',380,0,10)
    local lost=assert(combat.cast(p1,victim))
    local finishing=assert(combat.cast(p2,victim))
    await(function() return lost.cancel_reason end,22,'orb_did_not_lose_target')
    check('orb_teammate_finishes_once',finishing.resolved and victim.deaths==1 and victim.hits==1
        and lost.cancel_reason=='target_dead' and #fades==1 and not cues[lost.key] and cues[finishing.key]==1)
    observe('lost',lost,true,0)
    ctx.growth.clear_drops('orb_feedback_fixture')
    wait(26)
    victim=mob('EN_001',380,0,40)
    local expiry=assert(combat.cast(p1,victim))
    -- Keep a legitimate target on the far side of the shot until its real 60-tick lifetime elapses.
    -- Crossing only at the ends leaves the expiry in both players' camera frames.
    local right=true
    for _=1,62 do
        if expiry.cancel_reason then break end
        if right and expiry.x>=120 then right=false;place(victim,-900,0)
        elseif not right and expiry.x<=-200 then right=true;place(victim,750,0) end
        wait(1)
    end
    check('orb_expiry_no_hit',expiry.cancel_reason=='expired' and victim.unit:get_hp()==40 and victim.hits==0
        and #fades==2 and not cues[expiry.key] and #combat.projectiles()==0)
    observe('expired',expiry,true,victim.unit:get_hp())
    wait(26)
    check('orb_feedback_objects_retired',not IsValid(made[1]) and not IsValid(made[2]) and not IsValid(made[3]))
    combat.remove(victim,'feedback_fixture')
    y3.particle.create,y3.particle.remove=original_create,original_remove
    feedback.cue,audio.play_native=original_cue,original_play
    y3.player.with_local(function() feedback.set_density('full') end)
    for _,h in ipairs({p1,p2}) do h.unit:set_point(saved[h.id],false) end
end
return Check
