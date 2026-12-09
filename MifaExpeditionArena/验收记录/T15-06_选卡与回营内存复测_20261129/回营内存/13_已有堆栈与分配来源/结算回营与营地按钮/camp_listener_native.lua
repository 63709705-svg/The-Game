-- Only the diagnostic copy uses this counter. Weak values do not own native listeners.
local Probe={bindings=0,deliveries=0}
local callbacks=setmetatable({}, {__mode='v'})
local function clock()
    return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp()))))
end
function Probe.timed(label,fn,...)
    local first=clock()
    local result=table.pack(fn(...))
    local last=clock()
    if Probe.record then Probe.record('CAMP_NATIVE_CALL',('name=%s first_ns=%d last_ns=%d'):format(label,first,last)) end
    return table.unpack(result,1,result.n)
end
function Probe.bind(button,action,callback)
    local function counted(player)
        Probe.deliveries=Probe.deliveries+1
        return callback(player)
    end
    Probe.bindings=Probe.bindings+1
    callbacks[Probe.bindings]=counted
    Probe.timed('bind_'..action,button.add_local_event,button,'左键-点击',counted)
end
function Probe.live()
    collectgarbage('collect')
    collectgarbage('collect')
    local ids={}
    for id=1,Probe.bindings do
        if callbacks[id] then ids[#ids+1]=id end
    end
    return #ids,table.concat(ids,',')
end
return Probe
