-- Observe the real recorder without changing the clock, targets or combat callbacks.
local Combat = require 'mifa_combat'
local new = Combat.new
local instance = 0
local originals = {}
function Combat.new(ctx)
    instance = instance + 1
    local id, record = instance, originals[ctx.record] or ctx.record
    ctx.record = function(kind, detail)
        print(('EVENT\t%d\t%d\t%d\t%s\t%s'):format(id, ctx.round(), ctx.tick(), kind, detail))
        return record(kind, detail)
    end
    originals[ctx.record] = record
    return new(ctx)
end
local case = assert(os.getenv('MIFA_REPLAY_CASE'))
assert(case:match('^test_[a-z0-9_]+_offline$'))
dofile('playtest_assets/' .. case .. '.lua')
