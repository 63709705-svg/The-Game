-- Version the selection rules independently of the room, the seed and the contents of a personal hand.
-- Bump VERSION when the authored priorities, rarity thresholds or sampling algorithm change.
local Log={VERSION='MIFA-CHOICE-1'}
local Offer={}
Offer.__index=Offer

local function list(values)
    return #values>0 and table.concat(values,',') or 'none'
end
local function keys(set)
    local ids={}
    for id,value in pairs(set or {}) do if value then ids[#ids+1]=id end end
    table.sort(ids)
    return list(ids)
end
local function seed()
    if y3 and y3.math and y3.math.get_random_seed then return y3.math.get_random_seed() end
    return 'unavailable'
end

function Log.new(world,options,build,common,relics)
    local config={Log.VERSION,list(options.general_options or build.order),list(build.spells),list(build.imprints),
        list(options.relic_pool or relics.order)}
    for _,id in ipairs(common.rotation) do
        local row=common.cards[id]
        config[#config+1]=('%s:%s:%s:%s:%s:%s:%s:%s:%s'):format(id,row.stat,row.unit,row.opening or '-',row.soft_cap or '-',
            row.values[1] or '-',row.values[2] or '-',row.values[3] or '-',row.values[4] or '-')
    end
    local hash=2166136261
    local text=table.concat(config,'|')
    for i=1,#text do hash=((hash ~ text:byte(i))*16777619) & 0xffffffff end
    local catalog=('%08x'):format(hash)
    local trace={seq=0}
    function trace.begin(hero,reward,phase,revision,excluded)
        local custom=reward.kind=='relic' and options.relic_pool or reward.kind~='relic' and options.general_options
        local mode=options.legacy_choices and 'legacy' or custom and 'custom' or hero.build and hero.build.expanded_spells and 'expanded' or 'standard'
        local arena=world.mode
        if type(arena)=='function' then arena=arena() end
        -- An injected generator has no contract to use or expose the engine's seed.
        local native=(reward.kind=='relic' and options.relic_roll==nil) or (reward.kind~='relic' and options.card_roll==nil)
        local base=('batch=%s reward=%s player=%d kind=%s phase=%s revision=%d level=%d pool_version=%s catalog=%s pool_mode=%s arena_mode=%s pace=%s rng_source=%s')
            :format(reward.batch_id,reward.id,hero.id,reward.kind,phase,revision,reward.level,Log.VERSION,catalog,mode,arena or 'unspecified',
                options.pace or 'short',native and 'engine' or 'injected')
        local draw=setmetatable({base=base,record=world.record,trace=trace,reward=reward,before=trace.seq,
            seed=native and seed() or 'unavailable',native=native,phase=phase,revision=revision,
            excluded=excluded,eligible={},seen={},slots={}},Offer)
        if phase=='pin' or phase=='banish' then
            for _,id in ipairs(reward.draw_eligible or {}) do
                if not (excluded and excluded[id]) then draw:consider(id) end
            end
        end
        return draw
    end
    return trace
end

function Offer:consider(id)
    if not self.seen[id] then
        self.seen[id]=true
        self.eligible[#self.eligible+1]=id
    end
end
function Offer:window(slot,cards)
    local ids={}
    for _,card in ipairs(cards) do ids[#ids+1]=card.id;self:consider(card.id) end
    self.slots[#self.slots+1]=slot..':'..(#ids>0 and table.concat(ids,'+') or 'none')
end
function Offer:roll(generator,channel,slot,low,high,pool)
    local starting_seed=self.native and seed() or 'unavailable'
    local raw=generator(low,high)
    self.trace.seq=self.trace.seq+1
    self.record('CHOICE_RNG',self.base..(' seq=%d channel=%s slot=%d low=%d high=%d raw=%d seed=%s pool=%s')
        :format(self.trace.seq,channel,slot,low,high,raw,tostring(starting_seed),pool and list(pool) or 'none'))
    return raw
end
function Offer:finish(cards,kind,status)
    local ids,tiers={},{}
    for _,card in ipairs(cards) do
        ids[#ids+1],tiers[#tiers+1]=card.id,card.tier or 0
        self:consider(card.id)
    end
    local pin=self.reward.pinned
    local after=self.trace.seq
    status=status or 'ready'
    if self.phase~='scroll' then self.reward.draw_eligible=self.eligible end
    self.record('CHOICE_POOL',self.base..(' seed=%s draw_before=%d draw_after=%d rng_calls=%d applied_revision=%d status=%s offer_kind=%s excluded=%s pinned=%s pin_slot=%d eligible=%s slot_pools=%s options=%s tiers=%s')
        :format(tostring(self.seed),self.before,after,after-self.before,status=='no_alternative' and self.revision-1 or self.revision,status,kind,keys(self.excluded),pin and pin.id or 'none',
            pin and pin.slot or 0,list(self.eligible),#self.slots>0 and table.concat(self.slots,'|') or 'none',list(ids),list(tiers)))
end
return Log
