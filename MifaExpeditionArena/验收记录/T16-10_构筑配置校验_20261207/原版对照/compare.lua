local function interpreter(dir)
    local modules={}
    local env=setmetatable({},{__index=_G})
    function env.require(name)
        if not modules[name] then modules[name]=assert(loadfile(dir..name..'.lua','t',env))() end
        return modules[name]
    end
    return env.require
end
local old=interpreter('baseline/')
local new=interpreter('../../../maps/EntryMap/script/')
local B,N=old('mifa_spell_build'),new('mifa_spell_build')
local C,U=old('mifa_common_upgrades'),new('mifa_common_upgrades')
local R,T=old('mifa_roles'),new('mifa_roles')
local cfg=new('mifa_build_config')
local comparisons=0
local function same(a,b,path,allows_row_id)
    assert(type(a)==type(b),path..': different types '..type(a)..'/'..type(b))
    if type(a)=='table' then
        for k,v in pairs(a) do same(v,b[k],path..'.'..tostring(k)) end
        for k,_ in pairs(b) do assert(a[k]~=nil or (allows_row_id and k=='id'),path..': extra field '..tostring(k)) end
    elseif type(a)~='function' then
        assert(a==b,path..': values differ '..tostring(a)..'/'..tostring(b))
    end
    comparisons=comparisons+1
end
local function capture(fn,name)
    for i=1,200 do local k,v=debug.getupvalue(fn,i);if not k then break end;if k==name then return v end end
    error('Cannot independently read original table '..name)
end
local old_spells=capture(B.spell_base_damage,'spells')
same(B.spells,N.spells,'spell_order')
same(C.rotation,U.rotation,'upgrade_order')
same(R.order,T.order,'role_order')
same(R.default,T.default,'default_role')
for _,id in ipairs(B.spells) do
    assert(cfg.spells[id].id==id)
    same(old_spells[id],cfg.spells[id],id,true)
end
for _,id in ipairs(C.rotation) do assert(U.cards[id].id==id);same(C.cards[id],U.cards[id],id,true) end
for _,id in ipairs(R.order) do assert(T.catalog[id].id==id);same(R.catalog[id],T.catalog[id],id,true) end
assert(N.cardinal==cfg.spells.SP_006 and N.missile==cfg.spells.SP_011)
same(B.cardinal,N.cardinal,'cardinal',true);same(B.missile,N.missile,'missile',true)
local orig_cards=capture(B.name,'cards')
local orig_expanded=capture(B.name,'expanded_imprints')
local cards=capture(N.name,'cards')
local expanded=capture(N.name,'expanded_imprints')
same(orig_cards,cards,'cards');same(orig_expanded,expanded,'expanded_imprints')
for k,v in pairs(B) do
    if k~='cardinal' and k~='missile' and type(v)~='function' then same(v,N[k],'Build.'..k) end
end
local counts={states=0,stats=0,generic=0,spell_options=0,imprints=0,draws=0}
local attrs={'DAMAGE','RATE','SIZE','RANGE','LIFE'}
for _,role in ipairs({false,'CH_001','CH_002'}) do
    for _,spell in ipairs(B.spells) do
        local sa,sb=B.new(0,true,role or nil),N.new(0,true,role or nil)
        same(sa,sb,'new')
        sa.slots,sb.slots={spell},{spell}
        sa[spell],sb[spell]=1,1
        same(B.stats(sa,spell),N.stats(sb,spell),'stats.initial.'..spell);counts.stats=counts.stats+1
        same(B.spell_upgrade_options(sa,spell),N.spell_upgrade_options(sb,spell),'spell_options.'..spell)
        for _,attr in ipairs(attrs) do
            local id=spell..'_'..attr
            same(B.preview(sa,id),N.preview(sb,id),'preview.'..id)
            same(table.pack(B.apply(sa,id)),table.pack(N.apply(sb,id)),'apply.'..id)
            counts.spell_options=counts.spell_options+1
        end
        for _,upgrade in ipairs(C.rotation) do
            for tier=1,4 do
                same(B.preview(sa,upgrade,tier),N.preview(sb,upgrade,tier),'preview.'..upgrade)
                same(table.pack(B.apply(sa,upgrade,tier)),table.pack(N.apply(sb,upgrade,tier)),'apply.'..upgrade)
                counts.generic=counts.generic+1
            end
        end
        for _,pool in ipairs({orig_cards,orig_expanded}) do
            for id in pairs(pool) do
                if id:sub(1,3)=='AU_' then
                    same(B.preview(sa,id),N.preview(sb,id),'preview.'..id)
                    same(table.pack(B.apply(sa,id)),table.pack(N.apply(sb,id)),'apply.'..id)
                    counts.imprints=counts.imprints+1
                end
            end
        end
        same(sa,sb,'post_apply_state')
        same(B.stats(sa,spell),N.stats(sb,spell),'stats.after.'..spell)
        counts.states=counts.states+1;counts.stats=counts.stats+1
    end
end
for _,luck in ipairs({0,1,5,24,25,30}) do for roll=0,1000 do
    same(C.tier(luck,roll),U.tier(luck,roll),'tier');counts.draws=counts.draws+1
end end
print(('old/new identical; spells=%d upgrades=%d roles=%d, legacy fields including sparse tiers, orders and aliases preserved.'):format(#B.spells,#C.rotation,#R.order))
print(('build states=%d stats=%d spell attribute preview/apply=%d upgrade tier preview/apply=%d imprint preview/apply=%d tier draws=%d recursive checks=%d'):format(counts.states,counts.stats,counts.spell_options,counts.generic,counts.imprints,counts.draws,comparisons))
