-- Owner-private participation tickets and locked results from the same room.
-- No network message supplies a reward, a seat to credit, or a settlement payload.
local json=require 'y3.tools.json'
local Handoff={}
local LIMIT=64
-- Each W2 native string chunk holds 112 bytes. Two 20-KiB banks consume at
-- most 368 indices incl. the pointer, below the 500-index native table limit.
local MAX_BYTES=20*1024
local TERMINAL_HEADROOM=3072
local fields={'match_id','player_id','outcome','reason','ticks','kills','personal_kills','level','xp','total_xp','seal_success'}
local function seat_key(id) return 'p'..id end
local function frozen(p)
    local result={}
    for _,k in ipairs(fields) do result[k]=p[k] end
    return result
end
local function identity(player)
    if player.get_platform_id then
        local ok,aid=pcall(player.get_platform_id,player)
        if ok and math.type(aid)=='integer' and aid>0 then return tostring(aid) end
    end
end
local function same(a,b) return json.encode(a)==json.encode(b) end
local function digest(grants)
    local h=2166136261
    local raw=json.encode(grants)
    for i=1,#raw do h=((h~raw:byte(i))*16777619)&0xffffffff end
    return ('%08x'):format(h)
end
function Handoff.new(ctx)
    local api={}
    local dirty={}
    local provisional={}
    local function read(id)
        local raw=ctx.read(id)
        if raw==nil then return {version=1,matches={}},nil end
        local state=json.decode(raw)
        assert(type(state)=='table' and state.version==1 and type(state.matches)=='table','invalid handoff archive')
        return state,raw
    end
    local function update(id,change)
        local state,old=read(id)
        local ok,code=change(state.matches)
        if not ok then return false,code end
        if code=='unchanged' then
            if dirty[id] then ctx.upload(id);dirty[id]=nil end
            return true,code
        end
        local raw=json.encode(state)
        if #raw>MAX_BYTES then return false,'handoff_full' end
        if ctx.read(id)~=old then return false,'handoff_conflict' end
        dirty[id]=true
        ctx.write(id,raw)
        if ctx.read(id)~=raw then return false,'readback_mismatch' end
        ctx.upload(id)
        dirty[id]=nil
        return true,code
    end
    local function online(action,fn)
        for id=1,4 do
            if ctx.online(id) then
                local called,ok,code=pcall(fn,id)
                if not called or not ok then
                    local status=called and code or 'handoff_io'
                    ctx.log(action,id,status)
                    return false,status
                end
            end
        end
        return true
    end
    local function owner_matches(id,row)
        local aid=row.party[seat_key(row.seat)]
        return aid and (aid=='private' or aid=='self' or aid==identity(ctx.player(id)))
    end
    function api.reserve(match)
        local party={}
        local staged=provisional[match] or {}
        provisional[match]=staged
        for id=1,4 do
            if ctx.online(id) then
                local aid=identity(ctx.player(id))
                -- Editor rooms get a launcher-generated GUID. The private ticket
                -- belongs to the actual native account, never to the current seat.
                if not aid then
                    local guid=match:match('^([%da-f]+)%.r[1-9]%d*$')
                    aid=guid and #guid==32 and 'private' or 'self'
                end
                party[seat_key(id)]=aid
            end
        end
        local success,status=online('reserve',function(id)
            local ok,code=update(id,function(rows)
                local old=rows[match]
                if old then
                    if old.seat~=id or old.grants then return false,'handoff_conflict' end
                    if same(old.party,party) then return true,'unchanged' end
                    -- This in-memory reservation never reached battle. Only the
                    -- exact ticket issued in this same prepare page may change.
                    if not staged[id] or not same(old.party,staged[id]) then return false,'handoff_conflict' end
                else
                    local count=0;for _ in pairs(rows) do count=count+1 end
                    if count>=LIMIT or #json.encode(rows)>MAX_BYTES-TERMINAL_HEADROOM then return false,'handoff_full' end
                end
                staged[id]=party
                rows[match]={seat=id,party=party}
                return true,'reserved'
            end)
            if ok then ctx.log('reserve',id,code,match,id) end
            return ok,code
        end)
        if success then provisional[match]=nil end
        return success,status
    end
    function api.seal(match,results)
        local grants={}
        for id,p in pairs(results) do
            if p.match_id~=match or p.player_id~=id then return false,'invalid' end
            grants[seat_key(id)]=frozen(p)
        end
        local sealed,any={},false
        local function seal(id)
            return update(id,function(rows)
                local row=rows[match]
                if not row or not owner_matches(id,row) then return false,'missing_ticket' end
                -- An explicit leave has no result. Keep the terminal decision
                -- until its private participation ticket can be retired.
                for key in pairs(row.party) do
                    if grants[key]==nil then grants[key]=false end
                end
                local sum=digest(grants)
                if row.terminal then
                    if row.terminal~=sum then return false,'handoff_conflict' end
                    return true,'unchanged'
                end
                row.terminal,row.grants=sum,grants
                return true,'sealed'
            end)
        end
        for id=1,4 do
            if ctx.online(id) then
                local called,ok,code=pcall(seal,id)
                if called and ok then sealed[id],any=true,true end
                ctx.log('seal',id,called and code or 'handoff_io',match,id)
            end
        end
        return any,any and 'sealed' or 'no_witness',sealed
    end
    -- An acknowledged original owner may retire its entry from every accessible
    -- witness. Never prune another match or another owner's grant.
    local function acknowledge(match,origin,party,claimant)
        local function prune(id)
            local ok,code=update(id,function(rows)
                local row=rows[match]
                if not row or party and not same(party,row.party) then return true,'unchanged' end
                if not row.grants then
                    if row.seat==origin then rows[match]=nil;return true,'cleared' end
                    return true,'unchanged'
                end
                if row.grants[seat_key(origin)]==nil then return true,'unchanged' end
                row.grants[seat_key(origin)]=nil
                if not next(row.grants) then rows[match]=nil end
                return true,'cleared'
            end)
            if ok and code~='unchanged' then ctx.log('ack',id,code,match,origin) end
            return ok,code
        end
        local ok,code=online('ack',function(id)
            if id==claimant then return true end
            return prune(id)
        end)
        if not ok or not claimant then return ok,code end
        local called,done,status=pcall(prune,claimant)
        if not called then return false,'handoff_io' end
        return done,status
    end
    api.ack=acknowledge
    function api.ack_claim(claimant,match,origin,party)
        local ok,state=pcall(read,claimant)
        local row=ok and state.matches[match]
        if not row or row.seat~=origin or not same(row.party,party) or not owner_matches(claimant,row)
            or not row.grants or row.grants[seat_key(origin)]==nil then return false,'missing_ticket' end
        return acknowledge(match,origin,party,claimant)
    end
    function api.recover()
        local states={}
        local ok,code=online('read',function(id) states[id]=read(id);return true end)
        if not ok then return false,code end
        return online('recover',function(id)
            -- Native archive iteration has no cross-client ordering guarantee.
            local matches={}
            for match in pairs(states[id].matches) do matches[#matches+1]=match end
            table.sort(matches)
            for _,match in ipairs(matches) do
                local row=states[id].matches[match]
                if not owner_matches(id,row) then return false,'identity_mismatch' end
                local key=seat_key(row.seat)
                if not row.grants or row.grants[key]~=nil then
                    local payload,found
                    for peer=1,4 do
                        local witness=states[peer] and states[peer].matches[match]
                        if witness and (peer==id or (row.party[key]~='self' and witness.party[seat_key(witness.seat)]~='self'))
                            and owner_matches(peer,witness) and same(witness.party,row.party) then
                            local candidate=witness.grants and witness.grants[key]
                            if candidate~=nil then
                                if candidate~=false and (candidate.match_id~=match or candidate.player_id~=row.seat) or
                                    found and not same(payload,candidate) then return false,'handoff_conflict' end
                                found,payload=true,candidate
                            end
                        end
                    end
                    if found then
                        -- The claimant must possess the terminal decision before a
                        -- peer can retire its last witness, including after a crash.
                        if not row.grants then
                            local saved,why=update(id,function(rows)
                                local current=rows[match]
                                if not current or not owner_matches(id,current) or not same(current.party,row.party) then
                                    return false,'handoff_conflict'
                                end
                                current.grants={[key]=payload}
                                return true,'transferred'
                            end)
                            if not saved then return false,why end
                        end
                        if payload then
                            local paid,status=ctx.credit(id,payload,row.seat)
                            ctx.log('recover',id,status,match,row.seat)
                            if not paid then return false,status end
                        else ctx.log('recover',id,'left_without_reward',match,row.seat) end
                        ctx.request_ack(id,match,row.seat,row.party)
                    elseif next(row.party)==key and next(row.party,key)==nil then
                        -- The sole participant cold-opened an unfinished run.
                        -- No other account could hold a later terminal result.
                        local removed,why=update(id,function(rows) rows[match]=nil;return true,'solo_unfinished' end)
                        if not removed then return false,why end
                        ctx.log('recover',id,'solo_unfinished',match,row.seat)
                    else ctx.log('recover',id,'awaiting_witness',match,row.seat) end
                end
            end
            return true
        end)
    end
    return api
end
return Handoff
