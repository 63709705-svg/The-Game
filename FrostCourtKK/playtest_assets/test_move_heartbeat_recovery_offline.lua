-- Run through the normal Lua 5.4 offline runner. The keyboard latch and transport can fail independently.
local Movement = require 'mifa_movement'
local function session()
    local f={tick=0,round=1,orders=0,stops=0,held={},events={},packets={},buttons={},guide=0,cancel=0}
    local hero,owner={},{}
    function hero:is_alive() return true end
    function hero:get_attr(name) assert(name=='移动速度');return f.speed or 200 end
    function hero:get_point() return {get_x=function() return 0 end,get_y=function() return 0 end} end
    function hero:move_to_pos(p) f.orders=f.orders+1; f.position=p end
    function hero:stop() f.stops=f.stops+1 end
    function owner:get_id() return 1 end
    function owner:is_alive() return true end
    function owner:is_key_pressed(key) return f.held[key]==true end
    y3={point={create=function(x,y)return {x=x,y=y}end},config={sync={}},
        player={with_local=function(fn) fn(owner) end},
        ctimer={loop=function(_,fn) f.heartbeat=fn end},
        game={event=function(_,ev,key,fn) if fn then f.buttons[ev..key]=fn end end},
        sync={onSync=function(_,fn) f.receive=function(p) fn(p,owner) end end,
            send=function(_,p)
                f.packets[#f.packets+1]=p
                if not f.delay then f.receive(p) end
            end}}
    f.move=Movement.new{hero=function(seat) if seat==1 then return hero end end,
        roster=function()return {1}end, round=function()return f.round end, mode=function()return 'manual'end,
        tick=function()return f.tick end, camera={ground_direction=function(x,y)return x,y end},test=true,
        drop_test_move_heartbeat=function(id) return id==1 and f.block end,
        record=function(event) f.events[event]=(f.events[event] or 0)+1 end,
        on_hardware_move_intent=function(id,unit)assert(id==1 and unit==hero);f.guide=f.guide+1 end,
        cancel_move_guide_intent=function(id)assert(id==1);f.cancel=f.cancel+1 end}
    function f:key(key,held)
        self.held[key]=held
        self.buttons[(held and '本地-键盘-按下' or '本地-键盘-抬起')..key]()
    end
    function f:advance(ticks)
        for _=1,ticks do
            self.tick=self.tick+1
            if self.tick%4==0 then self.heartbeat() end
            self.move.step()
        end
    end
    function f:expire()
        self:key('W',true)
        self.block=true
        self:advance(24)
        assert(self.stops==1 and self.events.INPUT_TIMEOUT==1)
        self.block=false
    end
    return f
end

local f=session()
f:key('W',true)
f:advance(40)
assert(f.stops==0 and f.guide==1 and f.orders==9,'ordinary heartbeats must maintain the held order')
f:key('W',false)
assert(f.stops==1 and f.cancel==1)
f:advance(32)
assert(f.orders==9,'release must hold position')

f=session()
f:expire()
local old=f.packets[1]
local stale_refresh=f.packets[#f.packets]
local stopped=f.orders
f.receive(old)
f.receive(stale_refresh)
-- This edge was sent while the original press was still active; it never observed the stop.
f.receive{round=1,epoch=0,seq=2,mask=9,heading=45,source='hardware'}
f.receive{round=1,epoch=0,seq=2,mask=0,heading=0,source='hardware'}
assert(f.orders==stopped and f.cancel==1,'old packets must not bypass the stop')
f:advance(4)
assert(f.orders==stopped+1 and f.events.INPUT_RECOVER==1)
local ack=f.packets[#f.packets]
assert(ack.timeout_tick==24 and ack.seq>old.seq and not ack.refresh and ack.mask==1)
f.receive(ack)
f.receive(old)
assert(f.orders==stopped+1 and f.events.INPUT_RECOVER==1 and f.guide==2,'recover exactly once')
f.block=true
f:advance(24)
assert(f.stops==2)
f.block=false
local forged={}
for k,v in pairs(ack) do forged[k]=v end
forged.seq=ack.seq+1
f.receive(forged)
assert(f.events.INPUT_RECOVER==1,'proof of the first stop cannot release the second')
f:advance(4)
assert(f.events.INPUT_RECOVER==2 and f.packets[#f.packets].timeout_tick==52)
print('MEASURE held_key timeout_ticks=24 recovered_tick=28 second_timeout=52 second_recovery=56')

f=session()
f:expire()
stopped=f.orders
-- A key-up was lost by the input event stream, but the engine reports the true physical latch.
f.held.W=false
f:advance(28)
assert(f.orders==stopped and not f.events.INPUT_RECOVER,'released physical key must not restart movement')

for _,focus in ipairs({'TAB','LALT','ENTER'}) do
    f=session()
    f:expire()
    stopped=f.orders
    f.buttons['本地-键盘-按下'..focus]()
    f:advance(28)
    assert(f.orders==stopped and not f.events.INPUT_RECOVER,'focus change must disarm movement')
end

f=session()
f:expire()
stopped=f.orders
f.delay=true
f:advance(4)
local prior_epoch=f.packets[#f.packets]
f.move.set_paused(true)
f.receive(prior_epoch)
f.move.set_paused(false)
f.receive(prior_epoch)
f:advance(8)
assert(f.orders==stopped and not f.events.INPUT_RECOVER)
f.round=2
f.move.reset()
f.receive(prior_epoch)
f:advance(8)
assert(f.orders==stopped,'old round must not move the new actor')

f=session()
f:expire()
f.delay=true
f:advance(4)
local pending=f.packets[#f.packets]
f:key('W',false)
local release=f.packets[#f.packets]
assert(release.timeout_tick==pending.timeout_tick and release.seq>pending.seq)
f.receive(pending)
f.receive(release)
stopped=f.orders
f:advance(15)
f.receive(pending)
assert(f.stops==2 and f.orders==stopped,'release while recovery is in flight must stop the actor')

f=session()
f:key('W',true)
f:key('D',true)
f.block=true
f:advance(24)
f.block=false
stopped=f.orders
f.held.W=false
f:advance(4)
assert(f.orders==stopped,'do not replay a partially released chord')
f:advance(4)
assert(f.events.INPUT_RECOVER==1 and f.packets[#f.packets].mask==8 and f.position.x>95 and math.abs(f.position.y)<.001)
print('PASS movement heartbeat: continuous press, physical release, old packets, second timeout, focus keys, pause, new round, in-flight release and partial chord')
