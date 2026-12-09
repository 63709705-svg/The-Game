-- The native editor and the local launcher must agree on this seat's test options.
local Access={}

local function hex_id(value)
    return type(value)=='string' and #value==32 and value:match('^[0-9a-f]+$')~=nil
end

local function read_option(raw,key)
    local ok,value=pcall(function() return raw[key] end)
    if ok then return value end
end

local function read_grant(run,token)
    -- Use the same native role accessor as the Y3 logger, already available
    -- at bootstrap before the game's initialization event.
    local role=GameAPI.get_client_role()
    local seat=role and role:get_role_id_num()
    if math.type(seat)~='integer' or seat<1 or seat>4 then return nil,'seat_unavailable' end
    local root=script_path:match('^(.-)%?')
    local file=root..'/.log/'..run..'/editor-access-'..token..'-p'..seat..'.txt'
    local handle=io.open(file,'rb')
    if not handle then return nil,'no_ticket' end
    local data=handle:read('a')
    handle:close()
    -- Retire this seat's ticket before returning its options to the map.
    if type(os.remove)=='function' then
        local ok,removed=pcall(os.remove,file)
        if ok and removed then return data end
    end
    -- Some Y3 distributions expose only read/write file handles to map Lua.
    -- Invalidate the contents now; the issuing process removes the empty file.
    local consumed=io.open(file,'wb')
    if not consumed then return nil,'ticket_unclaimed' end
    consumed:close()
    return data
end

local function authorized(raw,run,token,read,now)
    local data,reason=read(run,token)
    if type(data)~='string' or #data>16384 then return nil,reason end
    local header,expires,body=data:match('^(MIFA_EDITOR_V1)\n(%d+)\n(.*)$')
    if not header then return end
    local remaining=tonumber(expires)-now()
    if remaining<0 or remaining>300 then return nil,'ticket_expired' end
    if body:sub(-1)~='\n' then return end
    local values={}
    for line in body:gmatch('([^\n]+)\n') do
        local key,value=line:match('^(lua_mifa_[%w_]+)=([%w_.-]+)$')
        if not key or key=='lua_mifa_access' or values[key] or read_option(raw,key)~=value then return end
        values[key]=value
    end
    if values.lua_mifa_run==run then return values end
end

function Access.resolve(raw,get_mode,read,now)
    -- Y3 supplies an indexable Python argument object. It need not be a Lua
    -- table or expose its keys to pairs. Only named map options are ever read.
    local args=setmetatable({}, {__index=function(_,key)
        if type(key)~='string' or key:sub(1,9)~='lua_mifa_' then return read_option(raw,key) end
    end})
    local ok,mode=pcall(get_mode or GameAPI.api_get_start_mode)
    if not ok or mode~=1 then return args,'ordinary','platform_or_unknown' end
    local run,token=read_option(raw,'lua_mifa_run'),read_option(raw,'lua_mifa_access')
    -- Ordinary editor play supports visual controls and expansion spells.
    if hex_id(run) then args.lua_mifa_run=run end
    if read_option(raw,'lua_mifa_camera')=='developer' then args.lua_mifa_camera='developer' end
    if read_option(raw,'lua_mifa_expanded_spells')=='yes' then args.lua_mifa_expanded_spells='yes' end
    if args.lua_mifa_run and read_option(raw,'lua_mifa_capture')=='yes' then args.lua_mifa_capture='yes' end
    if not hex_id(run) or not hex_id(token) then return args,'ordinary','no_test_request' end
    local checked,values,reason=pcall(authorized,raw,run,token,read or read_grant,now or os.time)
    if not checked then
        local line=tostring(values):match('mifa_launch_access%.lua:(%d+):')
        return args,'ordinary','ticket_io_error_line_'..(line or 'external')
    end
    if not values then return args,'ordinary',reason or 'invalid_ticket' end
    for key,value in pairs(values) do args[key]=value end
    return args,'test','editor_ticket'
end

return Access
