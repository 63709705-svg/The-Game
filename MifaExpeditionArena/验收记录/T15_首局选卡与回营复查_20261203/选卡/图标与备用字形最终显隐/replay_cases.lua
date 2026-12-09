    local function capture(tag)
        local visibility={}
        for i,w in ipairs(nodes) do
            visibility[i]=w:is_visible() and '1' or '0'
        end
        outputs[#outputs+1]=table.concat({tag,table.concat(visibility),serial(view.inspect()),
            table.concat(changes,'|'),tostring(#send),serial(send[#send]),tostring(visible_marks)},' / ')
        changes={}
    end
    for _=1,prep do view.prepare_step() end
    capture('camp')
    local cycle,hero,offers,expected=0,nil,0,0
    for line in io.lines(label..'_offers.tsv') do
        local r,s,batch,reward,mode,ids,picked,spell,node,level=line:match('^(%d+)\t(%d+)\t([^\t]+)\t([^\t]+)\t([^\t]+)\t([^\t]+)\t([^\t]+)\t([^\t]+)\t(%d+)\t(%d+)$')
        assert(r,line)
        if tonumber(s)==seat then
            if limit>0 and offers>=limit then break end
            if tonumber(r)~=cycle then
                hero=Build.new(0,true,'CH_001')
                cycle=tonumber(r)
            end
            node,level=tonumber(node),tonumber(level)
            local kind,offer=mode:match('^(%a+)/(%a+)/')
            local choices,index={},nil
            for id in ids:gmatch('[^,]+') do
                local c
                if kind=='attune' then c=Build.preview_attune(hero,spell,node,id) else c=Build.preview(hero,id) end
                choices[#choices+1]=assert(c,batch..' '..id..' '..seat)
                if id==picked then index=#choices end
            end
            state={active=true,round=cycle,batch_id=batch,reward_id=reward,revision=1,level=level,
                   kind=kind,offer_kind=offer,choices=choices,submitted=false,seconds=20,
                   spell_id=spell~='-' and spell or nil,node=node~=0 and node or nil,
                   members={{seat=1},{seat=2},{seat=3},{seat=4}}}
            view.step();capture('shown '..batch)
            offers=offers+1;expected=expected+2*#choices
            if probe then
                assert(view.test_visibility(player,2,false))
                assert(not view.test_native_click(index))
                capture('hidden by probe')
                assert(view.test_visibility(player,0,true))
                capture('restored by probe')
                if batch=='r1.level5' then
                    width,height=1280,720
                    view.step();capture('resize during display')
                elseif batch=='r1.level7' then
                    state.revision=2
                    view.step();capture('same offer revised')
                    expected=expected+2*#choices
                end
            end
            state.seconds=19;state.members[seat%4+1].submitted=true
            view.step();capture('stable display')
            assert(view.test_native_click(index) and send[#send].option==picked and send[#send].origin=='ui')
            assert(not view.test_repeat() or send[#send].option==picked)
            state.submitted,state.selected,state.members[seat].submitted=true,picked,true
            view.step();capture('waiting')
            assert(not view.test_native_click(index))
            state={active=false};view.step();capture('closed')
            assert(not view.test_native_click(index))
            if kind=='attune' then assert(Build.attune(hero,spell,node,picked)) else assert(Build.apply(hero,picked)) end
        end
    end
    return outputs,counters,#nodes,offers,expected
end
for seat=1,4 do
    local a,x,n,count,want=run('../mifa_choice_view.lua',seat,replay_label,replay_prep,replay_probe,replay_limit)
    local b,y,m,count2,want2=run('mifa_choice_view.lua',seat,replay_label,replay_prep,replay_probe,replay_limit)
    assert(n==m and count==count2 and want==want2 and #a==#b)
    for i in ipairs(a) do assert(a[i]==b[i],replay_label..' P'..seat..' snapshot '..i) end
    for k,v in pairs(x) do
        if k=='set_visible' then assert(v-y[k]==want,k..' '..v..' '..y[k]..' '..want)
        else assert(v==y[k],k) end
    end
    print(('room=%s prep=%d probe=%s P%d offers=%d equal_snapshots=%d nodes=%d visibility=%d=>%d saved=%d'):format(
        replay_label,replay_prep,tostring(replay_probe),seat,count,#a,n,x.set_visible,y.set_visible,want))
end
