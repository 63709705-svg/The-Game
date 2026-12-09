package.path='maps/EntryMap/script/?.lua;'..package.path
local Feedback=require 'mifa_feedback'
local device_ns=0
python={debug_ns_timestamp=function() return device_ns end}
local owner={handle='P1',get_id=function() return 1 end}
local events={}
local function play(role,key,point,height,fade_in,fade_out,ensure,loop,volume)
    assert(role=='P1' and point=='target' and volume>0)
    local v={key=key,ensure=ensure,loop=loop,volume=volume}
    events[#events+1]=v
    return v
end
GameAPI={
    play_3d_sound_for_player=play,
    set_sound_volume=function(role,voice,level)
        assert(role=='P1' and not voice.stopped and
               (level==0 and (voice.key==134299896 or voice.key==134299890 or voice.key==134299891)))
        voice.volume=level
    end,
    stop_sound=function(role,voice,immediate)
        assert(role=='P1' and immediate and not voice.stopped)
        assert(voice.key~=134299896 or voice.volume==0,'vortex stopped before muting its own handle')
        voice.stopped=true
    end,
}
y3={player={with_local=function(fn) fn(owner) end},sound={get_by_handle=function(v) return {handle=v} end}}
local mix=Feedback.new({record=function(_,message)
    assert(not message:find('detail=error_',1,true),message)
end})
local point={handle='target'}
mix.loop_start('a',point,1)
mix.loop_start('b',point,2)
assert(#events==1 and events[1].loop and not events[1].ensure)
mix.loop_end('a')
assert(events[1].stopped and #events==2 and not events[2].stopped)
mix.cue('barrage',point,0,'one')
assert(events[2].stopped and #events==3 and events[3].ensure and not events[3].loop)
mix.clear('round_ended')
assert(events[3].stopped and mix.inspect().loops==0 and mix.inspect().demands==0)
mix.loop_start('next_round',point,1)
assert(#events==4 and not events[4].ensure and not events[4].stopped)
mix.clear('reset')
assert(events[4].stopped and events[4].volume==0)
print('Vortex retirement: each owned instance muted then stopped; no forced requeue; boss cue and next round passed')

-- The two team warnings keep their positional fallback (exercised above for barrage).
-- With the local route available, neither cue should also create a positional voice.
local team_plays={}
GameAPI.play_sound_for_player=function(role,key,loop,fade_in,fade_out,volume)
    assert(role==owner.handle and not loop and fade_in==0 and fade_out==0)
    team_plays[#team_plays+1]={key=key,volume=volume}
    return {key=key}
end
local positional_before=#events
local _,rescue_route=mix.cue('rescue_wait',point,4,'down')
local _,volley_route=mix.cue('barrage',point,0,'volley')
local _,duplicate=mix.cue('barrage',point,0,'volley')
assert(rescue_route=='2d' and volley_route=='2d' and duplicate=='duplicate')
assert(#team_plays==2 and #events==positional_before)
assert(team_plays[1].key==134299897 and team_plays[1].volume==100)
assert(team_plays[2].key==134299890 and team_plays[2].volume==80)
local _,tracking_route=mix.cue('tracking',point,0,'track')
assert(tracking_route=='3d' and #team_plays==2 and #events==positional_before+1)
print('Each rescue-start and barrage warning has one local voice at its configured level; tracking remains positional')

-- Nineteen presentation ticks once elapsed in only 175 ms on a loaded client.
-- Keep the finite cue and its quiet interval until its real-time playback budget is up.
y3.ui={get_window_width=function() return 100 end,get_window_height=function() return 100 end}
GameAPI.get_ui_resolution_y=function() return 100 end
mix.clear('reset')
local rescue=mix.cue('rescue_wait',point,4,'catchup')
mix.loop_start('during_rescue',point,1)
device_ns=175000000
for i=1,19 do mix.step() end
local _,hit=mix.cue('hit',point,1,'early_hit')
assert(not rescue.handle.stopped and hit=='suppressed' and mix.inspect().loops==0)
device_ns=1449999999
mix.step()
assert(not rescue.handle.stopped)
device_ns=1450000000
mix.step()
assert(rescue.handle.stopped and mix.inspect().loops==1)
local active=mix.cue('rescue_wait',point,4,'next_life')
mix.clear('fresh_camp')
assert(active.handle.stopped and mix.inspect().active==0)
print('Rescue sound and ordinary/loop suppression survive catch-up; release at 1.45 s, clear immediately on reset')

local fan=mix.cue('barrage',point,0,'r1.boss.5')
local seeker=mix.cue('tracking',point,0,'r1.boss.5')
assert(not fan.handle.stopped and not seeker.handle.stopped and mix.inspect().active==2,
    'the two hazards announced together must both remain audible')
local _,duplicate_fan=mix.cue('barrage',point,0,'r1.boss.5')
assert(duplicate_fan=='duplicate' and mix.inspect().active==2)
local next_seeker=mix.cue('tracking',point,0,'r1.boss.6')
assert(fan.handle.stopped and seeker.handle.stopped and not next_seeker.handle.stopped)
local next_fan=mix.cue('barrage',point,0,'r1.boss.6')
assert(not next_seeker.handle.stopped and not next_fan.handle.stopped)
mix.set_paused(true)
assert(next_seeker.handle.stopped and next_fan.handle.stopped and mix.inspect().active==0)
mix.set_paused(false)
local lone=mix.cue('barrage',point,0,'r1.boss.7')
mix.step()
local later=mix.cue('tracking',point,0,'r1.boss.7')
assert(lone.handle.stopped and not later.handle.stopped and mix.inspect().active==1)
mix.clear('round_ended')
assert(later.handle.stopped and mix.inspect().active==0)
print('Simultaneous boss warning pair retained; duplicate, next group, pause, different tick and clear checked')

-- A group is armed by the world scheduler; rescue and boss gameplay resolve on the same frame.
local function schedule_group(token)
    local volley=mix.cue('barrage',point,0,token)
    local fired={}
    assert(mix.queue_paired_tracking(token,function(triple,frame)
        fired.sound,fired.route=mix.cue('tracking',point,0,token,triple,frame)
    end))
    return volley,fired
end
local normal,normal_track=schedule_group('normal_pair')
mix.flush_tracking()
assert(normal_track.route=='3d' and normal_track.sound.handle.volume==82 and not normal.handle.stopped)
mix.clear('reset')
local volley,seeker=schedule_group('triple')
local down=mix.cue('rescue_wait',point,3,'triple_down')
mix.flush_tracking()
assert(not seeker.sound and not volley.handle.stopped and not down.handle.stopped)
device_ns=device_ns+239000000
mix.step()
assert(not seeker.sound)
device_ns=device_ns+1000000
mix.step()
assert(seeker.route=='2d' and team_plays[#team_plays].volume==100 and not volley.handle.stopped and mix.inspect().active==3)
mix.set_paused(true)
assert(volley.handle.volume==0 and seeker.sound.handle.volume==0 and volley.handle.stopped and seeker.sound.handle.stopped)
mix.clear('reset')
for _,why in ipairs({'pause','clear','phase'}) do
    local _,pending=schedule_group('pending_'..why)
    mix.cue('rescue_wait',point,3,'down_'..why)
    mix.flush_tracking()
    if why=='pause' then mix.set_paused(true) elseif why=='phase' then mix.cancel_pending_tracking() else mix.clear('reset') end
    device_ns=device_ns+250000000
    mix.step()
    assert(not pending.sound)
    mix.clear('reset')
end
local _,caught=schedule_group('catch_up')
mix.cue('rescue_wait',point,3,'catch_up_down')
mix.flush_tracking()
for i=1,6 do mix.step() end
assert(caught.route=='2d','catch-up must not exhaust the warning budget')
mix.clear('reset')
local lone_tracker=mix.cue('tracking',point,0,'single')
assert(lone_tracker.handle.volume==82)
print('Paired cue commits on the same frame; only a triple offsets the centered tracking source; pause/clear/phase cancel pending work and mute live boss voices.')
