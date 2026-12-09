-- Y3 widgets and transport below are isolated adapters; progression, round and view are production modules.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression,Relics=require 'mifa_progression',require 'mifa_relics'
local Training,View=require 'mifa_training',require 'mifa_training_view'
local Account=require 'mifa_account'
local f=fixture(false)
local h1,h2=f:hero(1,0,0),f:hero(2,100,0)
local growth=Progression.new(f.world,f.c,{relic_roll=function(lo,hi)return hi end})
local stale={'Savior Focus','Steady Hand','Resilient Revival','FX-147','FX-148','FX-149'}
assert(growth.on_chest_open{round=f.r,tick=f.t,id='ordinary',opener=1,source='natural'})
growth.activate_pending()
for id=1,2 do
    local choice=growth.choice_state(id)
    for _,old in ipairs(stale) do
        assert(not growth.submit(id,choice.round,choice.batch_id,choice.reward_id,old,'ui',choice.revision))
    end
    assert(growth.submit(id,choice.round,choice.batch_id,choice.reward_id,choice.choices[1].id,'ui',choice.revision))
    local snap=growth.state(id).result_relics
    assert(#snap.ids>=1 and growth.has_relic(id,choice.choices[1].id))
end
print('PASS two formal chest choices: six retired aliases rejected for each seat; current card accepted and present in inventory.')
local people={{get_id=function()return 1 end},{get_id=function()return 2 end}}
local ns='T'..('f'):rep(32)..'RL'
local storage=require('mifa_natural_party_check').room_accounts()
local a=Account.open(people[1],storage,ns)
local oldProfile={balance=186,rank=2,hunt_unlocked=true,paid={['old.r4']=true},retired_scrolls=stale}
assert(Account.seed_legacy(people[1],ns,oldProfile,storage))
local original=storage.read(people[1],a.key)
assert(original:find('Savior Focus',1,true))
local ok,why,v=a.load()
assert(ok and why=='migrated' and v.balance==186 and v.rank==2 and v.hunt_unlocked)
assert(storage.read(people[1],a.backup_key)==original)
local function payload(match)
    return {match_id=match,player_id=1,outcome='loss',reason='all_down',ticks=32,kills=0,personal_kills=0,level=1,xp=0,total_xp=0,seal_success=false}
end
ok,why,v=a.settle(payload('old.r4'));assert(ok and why=='already_present' and v.balance==186)
ok,why,v=a.settle(payload('test.r5'));assert(ok and why=='submitted' and v.balance==226)
ok,why,v=a.settle(payload('test.r5'));assert(ok and why=='already_present' and v.balance==226)
assert(storage.read(people[1],a.backup_key)==original)
print('PASS synthetic v1 carried extinct references: same backup bytes, 186 balance/2 rank preserved, settled old match adds 0, new match +40 exactly once.')
local function noop() end
local Widget={}
function Widget:create_child(kind)
    local w=setmetatable({kind=kind,visible=true,parent=self,owner=self.owner},{__index=Widget})
    table.insert(self.owner,w);return w
end
function Widget:add_local_event(_,cb) self.click=cb end
function Widget:set_button_enable(b) self.enabled=b end
function Widget:set_visible(b) self.visible=b end
function Widget:is_visible() return self.visible end
function Widget:remove() self.visible=false end
function Widget:set_text(t) self.text=t end
function Widget:set_absolute_pos(x,y) self.x,self.y=x,y end
function Widget:get_absolute_x() return self.x or 0 end
function Widget:get_absolute_y() return self.y or 0 end
for _,k in ipairs({'set_anchor','set_ui_size','set_font_size','set_text_alignment','set_text_color','set_intercepts_operations',
    'set_show_room_background_color','set_widget_relative_scale','set_image'}) do Widget[k]=noop end
local clients,handlers,active,net={}, {},1,0
for id=1,2 do local ws={};clients[id]={list=ws,root=setmetatable({owner=ws},{__index=Widget})} end
y3={ui={get_ui=function(p)return clients[p:get_id()].root end,get_window_width=function()return 1280 end,get_window_height=function()return 720 end},
    player={with_local=function(cb)cb(people[active])end},
    sync={onSync=function(name,cb)handlers[name]=cb end,send=function(name,val)net=net+1;handlers[name](val,people[active])end}}
GameAPI={get_ui_resolution_y=function()return 1080 end}
local round,submits=0,0
local function visible(w) while w do if not w.visible and w.parent then return false end;w=w.parent end;return true end
local function lookup(id,prefix)
    for _,w in ipairs(clients[id].list) do if visible(w) and w.text and w.text:sub(1,#prefix)==prefix then return w end end
end
local function no(id,prefix) assert(not lookup(id,prefix),'unexpected visible '..prefix) end
local function yes(id,prefix) return assert(lookup(id,prefix),'not visible '..prefix) end
local function click(id,prefix) active=id;local w=yes(id,prefix);assert(w.parent.click);w.parent.click(people[id]) end
local backend={ready=function()return true end,prepare=noop,depart=noop,step=noop,attach=noop,
    settle=function(id)submits=submits+1;return true,'submitted' end}
local training=Training.new{run='relicbook',round=function()return round end,tick=function()return 100 end,
    online=function(id)return id<=2 end,paused=function()return false end,growth=growth.state,
    prepare=function()round=round+1 end,start=noop,clean=function() h1.build.relics={};h2.build.relics={} end,lock_scene=noop,
    end_field=noop,enter_boss=noop,boss_defeated=function()return false end,
    expedition={limit=9600,state=function()return {stage=1} end},account=backend,record=noop}
training.initialize()
local views={}
for id=1,2 do active=id;views[id]=View.new{snapshot=training.state,record=noop,submit=training.request} end
local function draw(id) active=id;views[id].step() end
for n in ipairs({1,2,3,4,5}) do
    local count=({0,1,3,4,24})[n]
    for id=1,2 do draw(id);no(id,'本局铭物') end
    assert(training.request(1,round,'start'));draw(1);no(1,'本局铭物')
    h1.build.relics={};h2.build.relics={RL_008=true}
    for i=1,count do h1.build.relics[Relics.order[i]]=true end
    h1.build.relic_objectives=3;h1.build.saved_luck=4;h1.build.still_stride_stacks=5
    h1.build.relic_level=7;h1.build.common_refine_stacks=6
    assert(training.finish('loss') and #training.state(1).result_relics.ids==count)
    assert(next(h1.build.relics)==nil and #training.state(2).result_relics.ids==1)
    for id=1,2 do draw(id);no(id,'收起铭物') end
    local before=net;local before_submits=submits
    local toggle=yes(1,'本局铭物（'..count..'）').parent
    toggle.click(people[2]);no(1,'收起铭物')
    click(1,'本局铭物');yes(2,'本局铭物（1）')
    if count==0 then yes(1,'本局未获得铭物') end
    local pages=math.max(1,math.ceil(count/3))
    for page=1,pages do
        if count>0 then yes(1,('本席铭物　%d 件　%d / %d 页'):format(count,page,pages)) end
        for i=1,3 do
            local id=Relics.order[(page-1)*3+i];local card=id and Relics.cards[id]
            if (page-1)*3+i<=count then
                local l=yes(1,'['..card.icon..']  '..card.name..'　1 件').text
                local tails={RL_004='完成目标 3 次',RL_005='队伍 7 级',RL_006='蓄运 +4 幸运',RL_012='完成目标 3 次',
                    RL_015='素炼 6 层',RL_022='疾行 5 层'}
                if tails[id] then assert(l:find(tails[id],1,true)) end
            elseif card then no(1,'['..card.icon..']') end
        end
        if page==1 then no(1,'上一页') end
        if page<pages then click(1,'下一页') else no(1,'下一页') end
    end
    for page=pages,2,-1 do click(1,'上一页') end
    no(1,'上一页');click(2,'本局铭物');yes(2,'[露]  余露　1 件');no(2,'[甲]')
    click(1,'收起铭物');yes(2,'收起铭物')
    assert(net==before and submits==before_submits)
    -- Deliver valid acknowledgements as each owner's own transport, then exercise the existing return button.
    active=1;training.control_step();training.control_step()
    handlers.mifa_training_save_ack({match=training.state(2).match_id,attempt=1,status='submitted'},people[2])
    training.control_step();assert(training.phase()=='result')
    draw(1);draw(2);no(2,'返回准备页');click(1,'返回准备页')
    assert(training.phase()=='prepare');draw(1);draw(2);no(2,'收起铭物')
    print(('PASS locked inventory %d / 1, %d pages: glyphs/counts/order, owner isolation, no writes or sync on paging, post-clean snapshot, normal return and reset.'):format(count,pages))
end
