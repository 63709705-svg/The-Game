-- Add approved permanent relic routes here. An unmapped relic keeps its normal expedition eligibility.
local Quests={definitions={}}
local limit=9007199254740991

local function id_ok(id)
    return type(id)=='string' and #id<=160 and id:match('^[%w_.:%-]+$')~=nil
end

local function positive(n)
    return math.type(n)=='integer' and n>0 and n<=limit
end

function Quests.compile(definitions)
    local rules={by_event={},gated={},with_migrations={}}
    local seen={}
    for _,d in ipairs(definitions or Quests.definitions) do
        assert(id_ok(d.id) and not seen[d.id] and id_ok(d.event) and positive(d.version) and positive(d.target)
            and type(d.relic)=='string' and require('mifa_relics').cards[d.relic],'invalid permanent relic quest')
        seen[d.id]=true
        if d.migrations then
            for from,rule in pairs(d.migrations) do
                assert(positive(from) and from<d.version and type(rule)=='table'
                    and (rule.mode=='inherit' or (rule.mode=='scale' and positive(rule.numerator)
                    and positive(rule.denominator))),'invalid permanent quest migration')
            end
            rules.with_migrations[#rules.with_migrations+1]=d
        end
        rules.gated[d.relic]=true
        local routes=rules.by_event[d.event] or {}
        rules.by_event[d.event]=routes
        routes[#routes+1]=d
    end
    return rules
end

function Quests.valid_state(s)
    if s.relic_unlocks~=nil then
        if type(s.relic_unlocks)~='table' then return false end
        for id,owned in pairs(s.relic_unlocks) do
            if type(id)~='string' or not id:match('^RL_%d%d%d$') or owned~=true then return false end
        end
    end
    if s.relic_quests~=nil then
        if type(s.relic_quests)~='table' then return false end
        for id,q in pairs(s.relic_quests) do
            if not id_ok(id) or type(q)~='table' or not positive(q.version)
                or not (positive(q.progress) or (q.progress==0 and not q.completed))
                or type(q.completed)~='boolean' then return false end
        end
    end
    return true
end

-- Compute min(cap, floor(value*n/d)) without overflowing a 64-bit Lua integer.
local function scale(value,n,d,cap)
    if value<=math.maxinteger//n then return math.min(cap,(value*n)//d) end
    local units,remainder=value//d,value%d
    local total,fraction=0,0
    while n>0 do
        if n&1==1 then
            fraction=fraction+remainder
            total=total+units+fraction//d
            if total>=cap then return cap end
            fraction=fraction%d
        end
        units=math.min(cap,2*units+(2*remainder)//d)
        remainder=(2*remainder)%d
        n=n//2
    end
    return total
end

function Quests.migrate(s,rules)
    if not s.relic_quests then return nil end
    local receipt={advanced={},completed={},granted={}}
    local unlocked=s.relic_unlocks or {}
    for _,route in ipairs(rules.with_migrations) do
        local q=s.relic_quests[route.id]
        local policy=q and not q.completed and route.migrations[q.version]
        if policy then
            local progress=math.min(q.progress,route.target)
            if policy.mode=='scale' then
                progress=scale(q.progress,policy.numerator,policy.denominator,route.target)
            end
            q.version,q.progress,q.completed=route.version,progress,progress==route.target
            receipt.advanced[#receipt.advanced+1]=route.id
            if q.completed then
                receipt.completed[#receipt.completed+1]=route.id
                if not unlocked[route.relic] then
                    unlocked[route.relic]=true
                    receipt.granted[#receipt.granted+1]=route.relic
                end
            end
        end
    end
    if #receipt.advanced==0 then return nil end
    s.relic_unlocks=unlocked
    return receipt
end

-- A physical fact can have several matching names, e.g. an objective and its specific event ID.
-- Canonicalize the names so duplicate delivery in a different order replays the same receipt.
function Quests.names(names)
    if type(names)~='table' then return nil end
    local seen,ordered={},{}
    for k,event in pairs(names) do
        if not positive(k) or k>#names or not id_ok(event) then return nil end
    end
    for i=1,#names do
        local event=names[i]
        if not event then return nil end
        if not seen[event] then
            seen[event]=true
            ordered[#ordered+1]=event
        end
    end
    if #ordered==0 then return nil end
    table.sort(ordered)
    return ordered
end

function Quests.match(rules,names)
    local ordered=Quests.names(names)
    if not ordered then return nil end
    local routes={}
    for _,event in ipairs(ordered) do
        for _,route in ipairs(rules.by_event[event] or {}) do routes[#routes+1]=route end
    end
    return table.concat(ordered,'|'),routes
end

function Quests.locked(rules,unlocks)
    local locked={}
    for id in pairs(rules.gated) do
        if not (unlocks and unlocks[id]) then locked[id]=true end
    end
    return next(locked) and locked or nil
end

function Quests.apply(s,routes)
    local quests=s.relic_quests or {}
    local unlocked=s.relic_unlocks or {}
    local receipt={advanced={},completed={},granted={}}
    for _,route in ipairs(routes) do
        local q=quests[route.id]
        if not q or not q.completed then
            -- A content update must explicitly migrate in-progress semantics before counting new facts.
            if q and q.version~=route.version then return nil,'quest_version_conflict' end
            local progress=(q and q.progress or 0)+1
            local completed=progress>=route.target
            quests[route.id]={version=route.version,progress=progress,completed=completed}
            receipt.advanced[#receipt.advanced+1]=route.id
            if completed then
                receipt.completed[#receipt.completed+1]=route.id
                if not unlocked[route.relic] then
                    unlocked[route.relic]=true
                    receipt.granted[#receipt.granted+1]=route.relic
                end
            end
        end
    end
    s.relic_quests,s.relic_unlocks=quests,unlocked
    return receipt
end
return Quests
