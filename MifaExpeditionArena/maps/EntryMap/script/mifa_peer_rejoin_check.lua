-- Two newly started editor clients read the same private account namespace.
-- The reader never supplies a result payload to the production recovery code.
local Check={}
function Check.start(ctx)
    local writer=arg.lua_mifa_peer_rejoin
    local total=tonumber(arg.lua_mifa_peer_total)
    assert(ctx.meta_test=='second' and type(writer)=='string' and #writer==32 and writer:match('^[0-9a-f]+$')
        and writer~=ctx.run and arg.lua_mifa_meta_profile=='T'..writer and (total==40 or total==100))
    ctx.expected_players=2
    require('mifa_native_scenario').start(ctx,'REJOIN',100,function(wait,await,check,owners)
        y3.player.with_local(function(owner)
            local id=owner:get_id()
            local ok,status,p=require('mifa_account').open(owner,nil,'T'..writer).load()
            ctx.record('REJOIN_INITIAL_OWNER',('seat=%d match=%s status=%s balance=%s revision=%s')
                :format(id,writer..'.r1',tostring(status),tostring(ok and p.balance),tostring(ok and p.revision)))
        end)
        await(function()
            local seat=ctx.account.snapshot(2)
            return ctx.training.phase()=='prepare' and #ctx.roster()==2
                and seat and seat.status=='ready' and seat.profile and seat.profile.balance==total
        end,1300,'waiting_for_production_recovery')
        owners('both_owner_ledgers',function(id)
            local owner=y3.player.get_by_id(id)
            local store=require('mifa_account').open(owner,nil,'T'..writer)
            local ok,code,p=store.load()
            local last=p and p.last
            ctx.record('REJOIN_OWNER',('seat=%d match=%s status=%s total=%s balance=%s revision=%s reason=%s')
                :format(id,last and last.match_id or 'none',tostring(code),tostring(last and last.total),
                    tostring(p and p.balance),tostring(p and p.revision),tostring(last and last.outcome)))
            return ok and code=='loaded' and last and last.match_id==writer..'.r1' and last.total==total
                and last.seal_success==(total==100) and last.outcome=='loss'
                and p.balance==total and p.revision==1 and ctx.round_view.inspect().visible
        end)
        check('prepare_without_new_match',ctx.round()==1 and ctx.training.phase()=='prepare')
    end)
end
return Check
