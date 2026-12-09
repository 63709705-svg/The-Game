-- Audio and visual density are local presentation settings. Gameplay never reads them.
local Feedback={}
-- Durations are 20 Hz controller frames. Ordinary impacts are short accents in a two-voice group.
local cues={
    orb_cast={134299892,'ordinary',18,12,4},hit={134299893,'ordinary',24,8,3},
    hurt={134299895,'ordinary',32,10,6},pickup={134299900,'ordinary',17,6,6},
    mark_cast={134299894,'ordinary',18,14,5},mark_fire={134299895,'ordinary',28,16,4},
    vortex={134299896,'loop',15,0,0},
    rescue_wait={134299897,'rescue',100,16,0},rescue_done={134299898,'rescue',88,40,0},
    barrage={134299890,'boss',80,24,0},tracking={134299891,'boss',82,34,0},
    choice_open={134299899,'ui',48,30,0},choice_confirm={134299900,'ui',54,18,0},
    result_win={134299901,'ui',68,68,0},result_loss={134299902,'ui',64,40,0},
    event_success={134299901,'ui',59,28,0},event_failed={134299902,'ui',54,24,0},
}
local function diagnostic(ok,value)
    if ok then return value==nil and 'nil' or tostring(value):gsub('%s+','_') end
    return 'error_'..tostring(value):gsub('%s+','_'):sub(1,100)
end
-- Explicit immediate retirement for project-owned voices. Keep the SDK object untouched.
function Feedback.stop_native(owner,sound)
    return GameAPI.stop_sound(owner.handle,sound.handle,true)
end
function Feedback.stop_voice(owner,sound)
    if sound.handle then return Feedback.stop_native(owner,sound) end
    return sound:stop(owner,true) -- diagnostic proxy can cancel a pending playback
end
function Feedback.play_native(owner,key,point,volume,loop,centered)
    local a,h
    -- Everyone needs these team signals, including a spectator far from their source.
    -- Use one local voice per event. Keep a positional fallback if the mixer rejects it.
    local team_signal=centered or key==cues.rescue_wait[1] or key==cues.barrage[1]
    local b,g
    if team_signal then
        b,g=pcall(GameAPI.play_sound_for_player,owner.handle,key,loop,0,0,volume)
        if b and g then return y3.sound.get_by_handle(g),'2d','unused','ok' end
    end
    if point then
        -- A retired background vortex must not be started later from the 3D voice queue.
        local ensure_play=not (loop and key==cues.vortex[1])
        a,h=pcall(GameAPI.play_3d_sound_for_player,owner.handle,key,point.handle,30,0,0,ensure_play,loop,volume)
        if a and h then return y3.sound.get_by_handle(h),'3d','ok',team_signal and diagnostic(b,g) or 'unused' end
    end
    if not team_signal then b,g=pcall(GameAPI.play_sound_for_player,owner.handle,key,loop,0,0,volume) end
    if b and g then return y3.sound.get_by_handle(g),'2d',point and diagnostic(a,h) or 'unused','ok' end
    return nil,'none',point and diagnostic(a,h) or 'unused',diagnostic(b,g)
end

function Feedback.new(world)
    local api={}
    local stop_study=arg and arg.lua_mifa_natural_party=='yes' and arg.lua_mifa_choice_stop=='yes'
        and require('mifa_choice_stop_study').new(world.record)
    local audio_study=arg and arg.lua_mifa_natural_party=='yes' and arg.lua_mifa_choice_audio=='yes'
        and require('mifa_choice_audio_study').new(world.record,Feedback.play_native)
    local clock,paused,density,quiet_until=0,false,'full',0
    -- The audio device does not catch up when several battle ticks run in one render frame.
    -- Allow the observed ~0.63 s dispatch lag plus the 0.767 s rescue alert.
    local rescue_hold_until_ns=0
    local pending_tracking
    local function rescue_playing()
        return rescue_hold_until_ns>0 and python.debug_ns_timestamp()<rescue_hold_until_ns
    end
    local voices,demand,recent,next_at,counts={}, {}, {}, {}, {}
    local badges,badge_count={},0
    local trace_badges=arg and arg.lua_mifa_party_soak=='yes'
    local team_colors={{126,235,221},{241,198,129},{171,194,248},{237,174,196}}
    local visuals=setmetatable({},{__mode='k'})
    local played,skipped,preempted,peak_normal,low_hidden=0,0,0,0,0
    local function count(bus)
        local n=0
        for _,v in ipairs(voices) do if not bus or v.bus==bus then n=n+1 end end
        return n
    end
    local function stop(owner,index,reason)
        local v=table.remove(voices,index)
        if v.kind=='rescue_wait' then rescue_hold_until_ns=0 end
        local ok,err
        if v.kind=='vortex' and v.sound.handle then
            -- Silence this owned instance before its immediate stop, including on preemption.
            local muted,mute_error=pcall(GameAPI.set_sound_volume,owner.handle,v.sound.handle,0)
            if not muted or (arg and arg.lua_mifa_capture=='yes') then
                world.record('FEEDBACK_VORTEX_MUTE',('viewer=%d token=%s reason=%s muted=%d detail=%s')
                    :format(owner:get_id(),v.token,reason,muted and 1 or 0,diagnostic(muted,mute_error)))
            end
        elseif v.bus=='boss' and (reason=='pause' or reason=='clear') and v.sound.handle then
            local muted,detail=pcall(GameAPI.set_sound_volume,owner.handle,v.sound.handle,0)
            world.record('FEEDBACK_BOSS_MUTE',('viewer=%d kind=%s token=%s reason=%s applied=%d detail=%s')
                :format(owner:get_id(),v.kind,v.token,reason,muted and 1 or 0,diagnostic(muted,detail)))
        end
        if stop_study and reason=='pause' and v.bus=='ordinary' then
            ok=stop_study.retire(owner,v,clock)
        else
            ok,err=pcall(Feedback.stop_voice,owner,v.sound)
        end
        if not ok then world.record('FEEDBACK_STOP_ERROR',('viewer=%d kind=%s reason=%s detail=%s'):format(
            owner:get_id(),v.kind,reason,diagnostic(ok,err))) end
        if reason=='priority' then preempted=preempted+1 end
        if v.bus=='loop' or v.kind=='rescue_wait' or reason=='priority' or reason=='clear' or (v.bus=='boss' and reason=='pause') then
            world.record('FEEDBACK_STOP',('viewer=%d kind=%s bus=%s token=%s reason=%s frame=%d'):format(owner:get_id(),v.kind,v.bus,v.token,reason,clock))
        end
    end
    local function prune(owner)
        for i=#voices,1,-1 do
            local v=voices[i]
            if v.expires and clock>=v.expires and (v.kind~='rescue_wait' or not rescue_playing()) then
                stop(owner,i,'finished')
            end
        end
    end
    local function started_on(kind,frame,token)
        for _,v in ipairs(voices) do
            if v.started==frame and v.kind==kind and (not token or v.token==token) then return true end
        end
    end
    -- A paired tracking cue is committed after rescue processing on the same battle tick.
    function api.queue_paired_tracking(token,submit)
        if not started_on('barrage',clock,token) then return false end
        if pending_tracking and pending_tracking.token==token then return true end
        pending_tracking={token=token,frame=clock,now=python.debug_ns_timestamp(),submit=submit}
        world.record('FEEDBACK_TRACK_REQUEST',('kind=tracking token=%s frame=%d'):format(token,clock))
        return true
    end
    function api.flush_tracking()
        local p=pending_tracking
        if not p then return end
        if not p.due then
            p.triple=started_on('rescue_wait',p.frame)
            p.due=p.now+(p.triple and 240000000 or 0)
        end
        if python.debug_ns_timestamp()<p.due and clock-p.frame<6 then return end
        pending_tracking=nil
        p.submit(p.triple,p.frame)
    end
    function api.cancel_pending_tracking(token)
        if not token or (pending_tracking and pending_tracking.token==token) then pending_tracking=nil end
    end
    local function play(owner,kind,point,source,token,triple,pair_frame)
        local c=cues[kind]
        local key,bus,volume,duration,interval=table.unpack(c)
        if bus=='boss' and pending_tracking and token~=pending_tracking.token then pending_tracking=nil end
        prune(owner)
        if bus=='ordinary' and (paused or clock<quiet_until or rescue_playing() or clock<(next_at[kind] or 0) or count(bus)>=2) then
            skipped=skipped+1
            return nil,'suppressed','unused','unused'
        end
        if bus=='loop' and (paused or clock<quiet_until or rescue_playing() or count('loop')>0) then return nil,'suppressed','unused','unused' end
        if paused and bus~='ui' then return nil,'paused','unused','unused' end
        if bus=='boss' or bus=='rescue' or bus=='ui' then
            quiet_until=math.max(quiet_until,clock+math.min(duration,22))
            for i=#voices,1,-1 do
                local v=voices[i]
                -- One phase-three attack group can announce two different dangers on the same tick.
                local paired_boss=bus=='boss' and v.bus=='boss' and v.token==token
                    and v.started==(pair_frame or clock) and v.kind~=kind
                if v.bus=='ordinary' or v.bus=='loop' or (v.bus==bus and not paired_boss) then
                    stop(owner,i,'priority')
                end
            end
        end
        local sound,path,r3,r2
        if audio_study and kind=='choice_open' then
            sound,path,r3,r2=audio_study.play(owner,key,volume,token)
        else
            sound,path,r3,r2=Feedback.play_native(owner,key,point,triple and 100 or volume,bus=='loop',triple)
        end
        if sound then
            if kind=='rescue_wait' then rescue_hold_until_ns=python.debug_ns_timestamp()+1450000000 end
            voices[#voices+1]={kind=kind,bus=bus,sound=sound,started=clock,
                expires=duration>0 and clock+duration or nil,token=token}
            counts[kind]=(counts[kind] or 0)+1
            next_at[kind]=clock+interval;played=played+1;peak_normal=math.max(peak_normal,count('ordinary'))
        end
        world.record('FEEDBACK_AUDIO',('viewer=%d kind=%s bus=%s sound=%d native=%d path=%s source=%s token=%s ordinary=%d loops=%d frame=%d dropped=%d'):format(
            owner:get_id(),kind,bus,key,sound and path~='study_deferred' and 1 or 0,path,tostring(source or 0),token,count('ordinary'),count('loop'),clock,skipped))
        return sound,path,r3,r2
    end
    function api.cue(kind,point,source,token,triple,pair_frame)
        if not cues[kind] or not token then return nil,'unknown','unused','unused' end
        local identity=kind..':'..tostring(token)
        if recent[identity] then return nil,'duplicate','unused','unused' end
        recent[identity]=clock+160
        local sound,path,r3,r2
        y3.player.with_local(function(owner) sound,path,r3,r2=play(owner,kind,point,source,tostring(token),triple,pair_frame) end)
        return sound,path,r3,r2
    end
    local function maintain_loop(owner)
        if paused or clock<quiet_until or #demand==0 or rescue_playing() or count('loop')>0 then return end
        local d=demand[1]
        if clock<(d.retry or 0) then return end
        d.retry=clock+20
        play(owner,'vortex',d.point,d.source,d.token)
    end
    function api.loop_start(token,point,source)
        for _,d in ipairs(demand) do if d.token==token then return end end
        demand[#demand+1]={token=token,point=point,source=source}
        y3.player.with_local(maintain_loop)
    end
    function api.loop_end(token,reason)
        for i=#demand,1,-1 do if demand[i].token==token then table.remove(demand,i) end end
        y3.player.with_local(function(owner)
            for i=#voices,1,-1 do if voices[i].bus=='loop' and voices[i].token==token then stop(owner,i,reason or 'area_end') end end
            maintain_loop(owner)
        end)
    end
    local function badge_text(owner,text,size,width,color,depth)
        local w=y3.ui.get_ui(owner,'GameHUD'):create_child('TextLabel')
        w:set_anchor(.5,.5);w:set_ui_size(width,math.max(40,size*2));w:set_font_size(size)
        w:set_text_alignment('中','中');w:set_text_color(table.unpack(color));w:set_text(text)
        w:set_intercepts_operations(false);w:set_z_order(depth)
        return w
    end
    local function new_badge(owner,id)
        local own=owner:get_id()==id
        local text=own and ('P%d·我'):format(id) or ('P%d'):format(id)
        local width=own and 82 or 44
        local dark={14,25,33}
        local b={caption=text,widgets={}}
        b.plate=badge_text(owner,'■',24,40,dark,16)
        b.plate:set_widget_relative_scale(width/11.7,29/11.7)
        b.label=badge_text(owner,text,24,120,team_colors[id],17)
        b.widgets={b.plate,b.label}
        if own then
            b.ring=badge_text(owner,'○',100,170,team_colors[id],13)
            b.ring:set_widget_relative_scale(1.13,.72)
            b.arrow_shadow=badge_text(owner,'▶',34,70,dark,14)
            b.arrow=badge_text(owner,'▶',27,70,team_colors[id],15)
            b.widgets[3],b.widgets[4],b.widgets[5]=b.ring,b.arrow_shadow,b.arrow
        end
        return b
    end
    local function mark_seats(owner)
        local heroes=world.expedition and world.expedition.living_heroes() or (world.heroes and world.heroes() or {})
        local draw=world.roster and #world.roster()>1 and not paused and not (world.round_ended and world.round_ended())
        local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
        local scale=height/GameAPI.get_ui_resolution_y()
        local positions={}
        for _,h in ipairs(heroes) do
            if draw and h.id<=4 then
                local foot=h.unit:get_point()
                local p=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(foot.handle))
                local x,y=p:get_x(),p:get_y()
                if x>45*scale and x<width-45*scale and y>32*scale and y<height-32*scale then
                    local label_y=y+117*scale
                    if label_y>height-110*scale then label_y=y-62*scale end
                    for _,pos in ipairs(positions) do
                        if math.abs(x-pos.x)<69*scale and math.abs(label_y-pos.label_y)<34*scale then
                            label_y=pos.label_y+35*scale
                        end
                    end
                    positions[#positions+1]={id=h.id,unit=h.unit,foot=foot,x=x,y=y,label_y=label_y}
                end
            end
        end
        badge_count=#positions
        local used={}
        for _,p in ipairs(positions) do
            local b=badges[p.id]
            if not b then b=new_badge(owner,p.id);badges[p.id]=b end
            used[p.id]=true
            b.unit=p.unit:get_id()
            b.plate:set_absolute_pos(p.x,p.label_y+29*.30*scale);b.label:set_absolute_pos(p.x,p.label_y)
            if b.ring then
                local ahead=p.foot:get_point_offset_vector(p.unit:get_facing(),130)
                local facing=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(ahead.handle))
                local angle=math.atan(facing:get_y()-p.y,facing:get_x()-p.x)
                local ax,ay=p.x+57*scale*math.cos(angle),p.y+57*scale*math.sin(angle)
                b.ring:set_absolute_pos(p.x,p.y)
                b.arrow_shadow:set_absolute_pos(ax,ay);b.arrow:set_absolute_pos(ax,ay)
                b.arrow_shadow:set_widget_relative_rotation(-math.deg(angle))
                b.arrow:set_widget_relative_rotation(-math.deg(angle))
            end
            if not b.shown then for _,w in ipairs(b.widgets) do w:set_visible(true) end;b.shown=true end
        end
        for id,b in pairs(badges) do
            if not used[id] and b.shown then for _,w in ipairs(b.widgets) do w:set_visible(false) end;b.shown=false end
        end
    end
    -- Native widget state is read only when inspecting the local presentation.
    function api.inspect_seat(id)
        local b=badges[id]
        if not b or not b.unit then return end
        local function state(w)
            if w then return {visible=w:is_visible(),x=w:get_absolute_x(),y=w:get_absolute_y()} end
        end
        return {unit=b.unit,caption=b.caption,label=state(b.label),plate=state(b.plate),ring=state(b.ring),
            arrow=state(b.arrow),rotation=b.arrow and b.arrow:get_relative_rotation() or 0}
    end
    function api.step()
        clock=clock+1
        if pending_tracking and pending_tracking.due then api.flush_tracking() end
        if clock%20==0 then for k,until_frame in pairs(recent) do if clock>=until_frame then recent[k]=nil end end end
        y3.player.with_local(function(owner)
            prune(owner)
            if stop_study then stop_study.step(owner) end
            if audio_study then audio_study.step(owner) end
            maintain_loop(owner)
            mark_seats(owner)
        end)
    end
    function api.set_paused(value)
        if paused==value then return end
        paused=value
        if paused then pending_tracking=nil end
        y3.player.with_local(function(owner)
            if paused then
                if stop_study then stop_study.open(owner,count('ordinary')) end
                for i=#voices,1,-1 do if voices[i].bus~='ui' then stop(owner,i,'pause') end end
            else
                if stop_study then stop_study.close(owner) end
                maintain_loop(owner)
            end
        end)
    end
    function api.clear(reason)
        pending_tracking=nil
        y3.player.with_local(function(owner)
            if stop_study then stop_study.step(owner,'clear') end
            for i=#voices,1,-1 do stop(owner,i,'clear') end
            -- Badge contents and ownership depend only on the viewing seat and marked seat.
            -- End the binding to the old hero, and reuse this seat's controls next time.
            local bound,widgets=0,0
            for _,b in pairs(badges) do
                if b.unit then bound=bound+1 end
                widgets=widgets+#b.widgets
                if b.shown then
                    for _,w in ipairs(b.widgets) do w:set_visible(false) end
                end
                b.shown,b.unit=false,nil
            end
            badge_count=0
            if trace_badges then
                world.record('FEEDBACK_BADGE_CACHE',('viewer=%d reason=%s released_bindings=%d cached_widgets=%d')
                    :format(owner:get_id(),tostring(reason),bound,widgets))
            end
            world.record('FEEDBACK_CLEAR',('viewer=%d reason=%s voices=%d loops=0 dropped=%d peak_normal=%d'):format(
                owner:get_id(),tostring(reason or 'reset'),#voices,skipped,peak_normal))
        end)
        demand,recent,next_at={}, {}, {};quiet_until=clock;paused=false
        visuals=setmetatable({},{__mode='k'})
    end
    local function apply(fx,v)
        local show=density=='full' or v.role=='essential' or v.role=='split' and v.owner==v.viewer
        if show~=v.show then
            fx:set_visible(show);v.show=show
            if not show then low_hidden=low_hidden+1 end
        end
    end
    function api.visual(fx,role,source)
        if not fx then return end
        y3.player.with_local(function(viewer)
            local v={role=role,owner=source,viewer=viewer:get_id(),show=true}
            visuals[fx]=v;apply(fx,v)
        end)
        return fx
    end
    function api.projectile(fx,source,generation)
        return api.visual(fx,generation>0 and 'split' or 'essential',source)
    end
    function api.set_density(level)
        if level~='full' and level~='low' then return false end
        density=level
        y3.player.with_local(function(viewer)
            for fx,v in pairs(visuals) do
                if IsValid(fx) then apply(fx,v) else visuals[fx]=nil end
            end
            world.record('FEEDBACK_DENSITY',('viewer=%d level=%s hidden=%d'):format(viewer:get_id(),density,low_hidden))
        end)
        return true
    end
    function api.inspect()
        return {density=density,active=count(),ordinary=count('ordinary'),loops=count('loop'),demands=#demand,paused=paused,by_kind=counts,badges=badge_count,
            peak_normal=peak_normal,played=played,suppressed=skipped,preempted=preempted,hidden=low_hidden}
    end
    return api
end
return Feedback
