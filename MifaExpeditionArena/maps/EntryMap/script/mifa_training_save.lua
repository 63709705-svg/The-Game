-- One test-slot field grants one match's training points. Total earnings are
-- the sum of these immutable receipts; there is no separately updated balance.
local TestSave = require 'mifa_test_save'
local Training = {native=TestSave.native, slot=TestSave.slot}
local rewards = {win=1, loss=0}
local reasons = {win={survived=true,boss_defeated=true}, loss={all_down=true}}

function Training.reward(outcome)
    return rewards[outcome]
end

local function key_for(match, seat)
    if type(match) ~= 'string' or math.type(seat) ~= 'integer' or seat < 1 or seat > 4 then return end
    local run, round = match:match('^([A-Za-z0-9_.%-]+)%.r([1-9][0-9]*)$')
    if not run then return end
    -- Y3 archive keys are alphanumeric. Escape delimiters without merging
    -- names such as a-b and a_b. The final r<round>p<seat> suffix is unique.
    local base = run:gsub('[Z_.%-]', {Z='ZZ', ['_']='Zu', ['.']='Zd', ['-']='Zh'})
    return 't' .. base .. 'r' .. round .. 'p' .. seat
end

local function digest(text)
    local hash = 2166136261
    for i = 1, #text do
        hash = ((hash ~ text:byte(i)) * 16777619) & 0xffffffff
    end
    return ('%08x'):format(hash)
end

local function encode(p)
    if type(p) ~= 'table' or not key_for(p.match_id, p.player_id)
        or not Training.reward(p.outcome) or not reasons[p.outcome][p.reason] then return end
    for _, name in ipairs({'ticks', 'kills', 'personal_kills', 'level', 'xp', 'total_xp', 'reward'}) do
        if math.type(p[name]) ~= 'integer' or p[name] < 0 then return end
    end
    if p.level < 1 or p.personal_kills > p.kills or p.xp > p.total_xp or p.reward ~= Training.reward(p.outcome) then return end
    -- v1: base points, bonus points and task delta. These are training points
    -- only. All fields, including their digest, participate in conflict checks.
    local text = table.concat({'v1', p.match_id, p.player_id, p.outcome, p.reason, p.ticks, p.kills, p.personal_kills,
        p.level, p.xp, p.total_xp, p.reward, 0, 'none'}, '|')
    return text .. '|' .. digest(text)
end

function Training.decode(receipt)
    if type(receipt) ~= 'string' then return end
    local f = {}
    for v in receipt:gmatch('[^|]+') do f[#f+1] = v end
    if #f ~= 15 then return end
    local p = {match_id=f[2], player_id=tonumber(f[3]), outcome=f[4], reason=f[5], ticks=tonumber(f[6]),
        kills=tonumber(f[7]), personal_kills=tonumber(f[8]), level=tonumber(f[9]), xp=tonumber(f[10]),
        total_xp=tonumber(f[11]), reward=tonumber(f[12])}
    if encode(p) == receipt then return p end
end

-- Call from synchronized game logic. Native upload returns no durable receipt.
-- "submitted" and "already_present" both mean that an upload was requested.
function Training.submit(player, payload, backend)
    if not player or type(payload) ~= 'table' or player:get_id() ~= payload.player_id then
        return false, 'invalid', 'player'
    end
    local receipt = encode(payload)
    if not receipt then return false, 'invalid', 'payload' end
    local key = key_for(payload.match_id, payload.player_id)
    local store = TestSave.open(player, backend, function(candidate) return candidate == key end)
    local ok, status, detail = store.submit(key, receipt)
    if not ok then return false, status, detail end
    return true, status, receipt
end

-- Read-only. A second native session uses this path to establish persistence.
function Training.read(player, match_id, backend, original_seat)
    if not player then return false, 'invalid', 'player' end
    -- A returning owner may occupy a different room seat. The native archive
    -- handle stays the owner's; only the historical receipt key uses the old seat.
    local seat = original_seat or player:get_id()
    local key = key_for(match_id, seat)
    if not key then return false, 'invalid', 'match' end
    local ok, receipt, detail = TestSave.open(player, backend).read(key)
    if not ok or receipt == nil then return ok, receipt, detail end
    local p = Training.decode(receipt)
    if not p or p.match_id ~= match_id or p.player_id ~= seat then
        return false, 'invalid_receipt', 'identity_or_payload'
    end
    return true, receipt
end

return Training
