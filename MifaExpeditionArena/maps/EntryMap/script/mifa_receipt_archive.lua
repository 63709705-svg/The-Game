-- Inline pages reuse an existing receipt's key, even when Y3 has no spare key.
-- The first operation's ID is the key's suffix. Other entries carry their full IDs.
local json=require 'y3.tools.json'
local Archive={}
local journal={settle='M',buy='P',quest='Q',quest_migration='U'}
local kinds={M='settle',P='buy',Q='quest',U='quest_migration'}
local escapes={Z='ZZ',['_']='Zu',['.']='Zd',[':']='Zc',['-']='Zh'}
local unescapes={Z='Z',u='_',d='.',c=':',h='-'}
local max_bytes=128
local pressure=450

-- Y3's proxy __pairs performs one engine getter for every slot key. Use the
-- SDK's backing table only for key/format hints; actual data and publication
-- checks still go through the native getters.
local function key_view(slot)
    return y3.proxy and y3.proxy.raw(slot) or slot
end

function Archive.key(root,kind,id)
    return root..assert(journal[kind])..(id:gsub('[Z_.:%-]',escapes))
end
function Archive.valid_kind(kind) return journal[kind]~=nil end

local function identity(root,key)
    if type(key)~='string' or key:sub(1,#root)~=root then return end
    local kind=kinds[key:sub(#root+1,#root+1)]
    if kind then
        local id=key:sub(#root+2):gsub('Z(.)',unescapes)
        assert(#id>0 and #id<=160 and id:match('^[%w_.:%-]+$') and Archive.key(root,kind,id)==key,
            'invalid account receipt key')
        return kind,id
    end
end

local function pack(op)
    local r=op.receipt
    if op.kind=='settle' then
        local sig=op.signature:gsub('|win|boss_defeated|','|w|'):gsub('|loss|all_down|','|l|')
        return {sig,r.base,r.bonus,r.total,r.unlocked_now}
    elseif op.kind=='buy' then
        return {op.signature,r.cost,r.to_rank}
    else
        return {op.signature,r.advanced,r.completed,r.granted}
    end
end
local function unpack_op(kind,id,row)
    local sig,r=row[1]
    if kind=='settle' then
        sig=sig:gsub('|w|','|win|boss_defeated|'):gsub('|l|','|loss|all_down|')
        r={match_id=id,outcome=sig:match('^[^|]+|([^|]+)|'),base=row[2],bonus=row[3],total=row[4],
            seal_success=sig:sub(-2)=='|1',unlocked_now=row[5]}
    elseif kind=='buy' then
        local study,rank=sig:match('^([^|]+)|(%d+)$')
        r={id=id,study=study,from_rank=tonumber(rank),to_rank=row[3],cost=row[2]}
    else
        r={advanced=row[2],completed=row[3],granted=row[4]}
    end
    return {kind=kind,id=id,signature=sig,receipt=r}
end
local function encoded(rows,hash)
    local body=json.encode(rows)
    return 'R3'..hash(body)..':'..body
end
local function decoded(value,hash)
    local body=value:sub(12)
    assert(value:sub(1,2)=='R3' and value:sub(11,11)==':' and hash(body)==value:sub(3,10),
        'account archive checksum mismatch')
    local rows=json.decode(body)
    assert(type(rows)=='table' and #rows>0,'invalid account archive')
    return rows
end
local function visit(rows,kind,id,callback)
    callback(unpack_op(kind,id,rows[1]))
    for i=2,#rows do
        callback(unpack_op(kind,rows[i][1],rows[i][2]))
    end
end

local function compact_row(op,hash)
    local row=pack(op)
    if json.encode(unpack_op(op.kind,op.id,row))==json.encode(op) and #encoded({row},hash)<=max_bytes then
        return row
    end
end
local function append(rows,id,row,hash)
    rows[#rows+1]={id,row}
    local value=encoded(rows,hash)
    if #value<=max_bytes then return value end
    rows[#rows]=nil
end

-- Older v2 profiles can have their only victory in a compacted receipt.
function Archive.has_victory(slot,root,read,hash)
    local prefix=root..journal.settle
    for key in pairs(key_view(slot)) do
        if type(key)=='string' and key:sub(1,#prefix)==prefix then
            local kind,id=identity(root,key)
            local value=slot[key]
            if value:sub(1,2)=='R3' then
                local rows=decoded(value,hash)
                local won=false
                visit(rows,kind,id,function(op) won=won or op.receipt.outcome=='win' end)
                if won then return true end
            else
                local op=json.decode(read(key))
                if op.receipt and op.receipt.outcome=='win' then return true end
            end
        end
    end
    return false
end

-- A source index may coexist with its archived copy after a stopped cleanup.
function Archive.lookup(slot,root,kind,id,read,hash)
    local key=Archive.key(root,kind,id)
    local value=slot[key]
    if value~=nil then
        if value:sub(1,2)=='R3' then
            return json.encode(unpack_op(kind,id,decoded(value,hash)[1]))
        end
        return read(key)
    end
    local prefix=root..journal[kind]
    for k,hint in pairs(key_view(slot)) do
        if type(k)=='string' and k:sub(1,#prefix)==prefix then
            local legacy=type(hint)=='string' and (hint:sub(1,1)=='{' or hint:sub(1,2)=='W2')
            local raw=not legacy and slot[k] or nil
            if raw~=nil then
                assert(type(raw)=='string' and (raw:sub(1,1)=='{' or raw:sub(1,2)=='W2' or raw:sub(1,2)=='R3'),
                    'invalid account receipt index')
                if raw:sub(1,2)=='R3' then
                    local rows=decoded(raw,hash)
                    for i=2,#rows do
                        if rows[i][1]==id then return json.encode(unpack_op(kind,id,rows[i][2])) end
                    end
                end
            end
        end
    end
end

local function slot_keys(slot,exact)
    local keys={}
    for key in pairs(key_view(slot)) do
        if not exact or slot[key]~=nil then keys[#keys+1]=key end
    end
    return keys
end
local function maintenance_needed(slot,root,hash)
    local keys=key_view(slot)
    local count,pages,has_legacy=0,{},false
    for key,hint in pairs(keys) do
        count=count+1
        if count>=pressure then return true end
        local kind=identity(root,key)
        if kind and type(hint)=='string' and hint:sub(1,2)=='R3' then
            pages[#pages+1]=key
        elseif kind then
            has_legacy=true
        elseif type(key)=='string' then
            local base=key:match('^C[AB][1-9]%d*K(.+)$')
            if base and identity(root,base) then has_legacy=true end
        end
    end
    -- Finish interrupted cleanup even if enough keys were already removed to
    -- fall below the high-water mark.
    if #pages==0 or not has_legacy then return false end
    local archived={}
    for _,page in ipairs(pages) do
        local kind=identity(root,page)
        archived[page]=true
        local rows=decoded(keys[page],hash)
        for i=2,#rows do
            local key=Archive.key(root,kind,rows[i][1])
            if keys[key]~=nil then return true end
            archived[key]=true
        end
    end
    for key in pairs(keys) do
        local base=type(key)=='string' and key:match('^C[AB][1-9]%d*K(.+)$')
        if archived[base] then return true end
    end
    return false
end
function Archive.compact(slot,root,read,upload,hash,automatic)
    if automatic and not maintenance_needed(slot,root,hash) then return {receipts=0,removed=0} end
    local keys=slot_keys(slot,not automatic)
    local stats={keys_before=#keys,keys_after=#keys,receipts=0,removed=0}
    local indices={}
    for _,key in ipairs(keys) do
        if identity(root,key) then
            indices[#indices+1]=key
        end
    end
    stats.pressure=#keys>=pressure
    table.sort(indices)
    local pages,sources,archived,anchors={},{},{},{}
    local function remember(op)
        local key=Archive.key(root,op.kind,op.id)
        local canonical=json.encode(op)
        assert(not archived[key] or archived[key]==canonical,'conflicting archived receipt')
        archived[key]=canonical
    end
    for _,key in ipairs(indices) do
        local kind,id=identity(root,key)
        local original=slot[key]
        if original and original:sub(1,2)=='R3' then
            local rows=decoded(original,hash)
            visit(rows,kind,id,remember)
            anchors[key]=true
            pages[#pages+1]={key=key,kind=kind,rows=rows,original=original}
        elseif original then
            local op=json.decode(read(key))
            assert(op.kind==kind and op.id==id and type(op.signature)=='string' and type(op.receipt)=='table',
                'invalid account receipt index')
            sources[#sources+1]={key=key,op=op,original=original}
        end
    end
    for _,source in ipairs(sources) do
        local key,op=source.key,source.op
        local canonical=json.encode(op)
        if archived[key] then
            assert(archived[key]==canonical,'conflicting source receipt')
        else
            local row=compact_row(op,hash)
            -- Unknown fields and exceptionally large records keep their original,
            -- lossless representation. Never derive a receipt from current prices.
            if row then
                local appended=false
                for _,page in ipairs(pages) do
                    if page.kind==op.kind and append(page.rows,op.id,row,hash) then
                        page.changed=true
                        appended=true
                        break
                    end
                end
                if not appended then
                    anchors[key]=true
                    pages[#pages+1]={key=key,kind=op.kind,rows={row},original=source.original,changed=true}
                end
                remember(op)
                stats.receipts=stats.receipts+1
            end
        end
    end
    local remove={}
    for _,source in ipairs(sources) do
        if archived[source.key] and not anchors[source.key] then remove[#remove+1]=source.key end
    end
    -- A prior run may already have removed the source pointer. Its exact ID in
    -- the published page still proves which W2 chunks belong to that source.
    for _,key in ipairs(keys) do
        local base=type(key)=='string' and key:match('^C[AB][1-9]%d*K(.+)$')
        if base and archived[base] then remove[#remove+1]=key end
    end
    if stats.receipts==0 and #remove==0 then return stats end
    for _,page in ipairs(pages) do
        if page.changed then
            assert(slot[page.key]==page.original,'account archive source changed')
            local raw=encoded(page.rows,hash)
            slot[page.key]=raw
            assert(slot[page.key]==raw,'account archive write mismatch')
        end
    end
    -- Flush even on a retry with no changed pages: an earlier upload can have
    -- failed after all local setters succeeded.
    upload()
    for _,key in ipairs(remove) do
        slot[key]=nil
        assert(slot[key]==nil,'account archive cleanup mismatch')
    end
    if #remove>0 then upload() end
    stats.removed=#remove
    stats.keys_after=automatic and #keys-#remove or #slot_keys(slot,true)
    return stats
end

-- Under pressure, index the retiring head directly in its compact form. This
-- avoids needing several temporary W2 keys when a page has room for it already.
-- The caller keeps the old head published until this setter has been verified.
function Archive.store(slot,root,op,hash)
    local row=compact_row(op,hash)
    if not row then return false end
    local prefix=root..journal[op.kind]
    local candidates={}
    for key in pairs(key_view(slot)) do
        if type(key)=='string' and key:sub(1,#prefix)==prefix then candidates[#candidates+1]=key end
    end
    table.sort(candidates)
    local target,raw
    for _,key in ipairs(candidates) do
        local value=slot[key]
        if value and value:sub(1,2)=='R3' then
            raw=append(decoded(value,hash),op.id,row,hash)
            if raw then target=key;break end
        end
    end
    if not target then
        target=Archive.key(root,op.kind,op.id)
        assert(slot[target]==nil,'account archive source changed')
        raw=encoded({row},hash)
    end
    slot[target]=raw
    assert(slot[target]==raw,'account archive write mismatch')
    return true
end
return Archive
