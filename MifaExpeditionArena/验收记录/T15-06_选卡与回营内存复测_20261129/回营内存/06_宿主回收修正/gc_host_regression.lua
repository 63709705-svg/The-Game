function require(name)
    if package.loaded[name] then return package.loaded[name] end
    local mod=assert(package.preload[name], 'unknown fixture module '..name)(name)
    package.loaded[name]=mod or true
    return package.loaded[name]
end
y3 = {class = require 'y3.tools.class'}
Class, New, Extends, IsValid, Type, Delete = y3.class.declare, y3.class.new, y3.class.extends,
    y3.class.isValid, y3.class.type, y3.class.delete
log = {error=function(err) error(err) end}
y3.util = require 'y3.tools.utility'
y3.linked_table = require 'y3.tools.linked-table'
require 'y3.util.event'
require 'y3.util.event_manager'
y3.trigger = require 'y3.util.trigger'
local api=require 'y3.tools.gc'
require 'y3.game.core_object_event'
require 'y3.util.ref'
Class 'Storage'; Class 'CustomEvent'; Class 'KV'
local noop=function() end
y3.py_converter={register_py_to_lua=noop,register_lua_to_py=noop}
y3.py_event_sub={convert_py_params=function(_,data) return data end}
local handles={}
GameAPI={get_unit_by_id=function(id) return handles[id] end}
y3.config={ref={}}
y3.unit=require 'y3.object.editable_object.unit'
local next_handle=0
local function new_unit()
    next_handle=next_handle+1
    local id=next_handle
    local handle={id=id,api_get_id=function(self) return self.id end}
    function handle:api_delete()
        assert(handles[id]==self)
        handles[id]=nil
        notify_entity_destroyed(2,id,false)
    end
    handles[id]=handle
    return y3.unit.get_by_handle(handle)
end
local callbacks,seq,unregs={},0,0
function regist_object_event(handle,key,cb)
    assert(handles[handle.id]==handle and key=='ET_UNIT_DIE')
    seq=seq+1
    callbacks[seq]={handle=handle,cb=cb}
    return seq
end
function unregist_object_event(n)
    assert(callbacks[n], 'unregister must be unique')
    callbacks[n]=nil; unregs=unregs+1
end
local function deliveries(handle,n)
    local fired=0
    for _,rec in pairs(callbacks) do
        if rec.handle==handle then rec.cb({index=n}); fired=fired+1 end
    end
    return fired
end
local function count(t)
    local n=0
    for _ in pairs(t) do n=n+1 end
    return n
end
local out={}
for _,n in ipairs({16,48,192}) do
    local u=new_unit()
    local weak=setmetatable({}, {__mode='v'})
    local payloads=setmetatable({}, {__mode='v'})
    local un0=unregs
    for i=1,n do
        local bag={val=i,calls=0}
        local t=u:event('单位-死亡',function(_,d)
            assert(d.index==bag.val)
            bag.calls=bag.calls+1
        end)
        weak[i],payloads[i]=t,bag
        assert(deliveries(u.handle,i)==1 and bag.calls==1)
        t:remove(); t:remove()
        assert(deliveries(u.handle,i)==0)
    end
    collectgarbage('collect')
    local slots=#u._gccontainer.objects
    local uniq,payload=count(weak),count(payloads)
    assert(uniq==payload and unregs-un0==n)
    u._gccontainer:zip()
    collectgarbage('collect')
    local after=#u._gccontainer.objects
    local after_handles=count(weak)
    if FIXED then assert(after==0 and after_handles==0 and slots<=10) end
    local uid=u.id
    u:remove()
    assert(not IsValid(u) and not y3.unit.ref_manager:fetch(uid))
    u=nil
    collectgarbage('collect')
    assert(count(weak)==0 and count(payloads)==0 and next(callbacks)==nil)
    out[#out+1]=('binds=%d pre_slots=%d pre_unique=%d pre_payloads=%d post_zip_slots=%d post_zip_unique=%d after_host_drop=0 unregs=%d'):format(n,slots,uniq,payload,after,after_handles,unregs-un0)
end
local function mixed()
   local h=new_unit()
   local sequence={}
   local t1=h:event('单位-死亡',function() sequence[#sequence+1]='a' end)
   local dead=h:event('单位-死亡',function() error('retired fired') end)
   local t2=h:event('单位-死亡',function() sequence[#sequence+1]='b' end)
   dead:remove()
   h:bindGC(t2);h:bindGC(t1)
   local objects=h._gccontainer.objects
   h._gccontainer:zip()
   assert(deliveries(h.handle,77)==2 and #sequence==2)
   local compact=(#objects==2 and objects[1]==t1 and objects[2]==t2)
   if FIXED then assert(compact,'valid objects must be stored once, in original order') end
   local u0=unregs
   h:remove()
   assert(unregs-u0==2 and next(callbacks)==nil and not IsValid(t1) and not IsValid(t2))
   return compact
end
out[#out+1]='mixed_stable_distinct='..tostring(mixed())
if FIXED then
    local seen={}
    local function node(i) return api.node(function() seen[#seen+1]=i end) end
    local host=api.host()
    local a,b=node(1),node(2)
    host:bindGC(a); host:bindGC(b)
    host._gccontainer:zip()
    host._gccontainer:zip()
    assert(#host._gccontainer.objects==2)
    host:bindGC(a)
    host:bindGC(b)
    local c=node(3)
    host:bindGC(c)
    Delete(b)
    host._gccontainer:zip()
    assert(#host._gccontainer.objects==2 and host._gccontainer.objects[1]==a and host._gccontainer.objects[2]==c)
    Delete(host); Delete(host)
    assert(table.concat(seen,',')=='2,1,3')
    local empty=New 'GC' ()
    empty:zip(); empty:zip()
    assert(#empty.objects==0 and empty.max==10)
    out[#out+1]='empty_and_repeated_zip=pass gcnode_host_destructor_order_exactly_once=pass'
end
return table.concat(out,'\n')

