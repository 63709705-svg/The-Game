local original,candidate,records=...
local function exercise(factory)
    local result={states={},arrows=0,removed=0,widgets=0,pos=0,scale=0,rotation=0,open={},all={}}
    local width,height,ox,oy,zoom,angle=1280,720,0,0,1,0
    local player={get_id=function() return 1 end}
    local game_round=1
    local widgets={}
    local function point(x,y)
        return {handle={x,y},get_x=function() return x end,get_y=function() return y end}
    end
    local function widget(parent,kind)
        local w={id=#widgets+1,kind=kind,visible=true}
        widgets[#widgets+1]=w
        function w:create_child(type) return widget(self,type) end
        function w:set_absolute_pos(x,y) self.px,self.py=x,y;result.pos=result.pos+1 end
        function w:set_widget_relative_scale(x,y) self.sx,self.sy=x,y;result.scale=result.scale+1 end
        function w:set_widget_relative_rotation(x) self.rot=x;result.rotation=result.rotation+1 end
        function w:set_visible(x) self.visible=x end
        function w:remove() self.deleted=true end
        function w:set_ui_size(x,y) self.w,self.h=x,y end
        for _,k in ipairs({'set_font_size','set_text_alignment','set_text_color','set_text','set_intercepts_operations','set_anchor'}) do
            w[k]=function() end
        end
        return w
    end
    local root=widget(nil,'root')
    GameAPI={get_ui_resolution_y=function() return 720 end,api_world_pos_to_camera_pos_2d=function(p)
        local x,y=p[1],p[2];return {width/2+ox+zoom*(x*math.cos(angle)-y*math.sin(angle)),
                    height/2+oy+zoom*(x*math.sin(angle)+y*math.cos(angle))}
    end}
    y3={player={with_local=function(f) f(player) end},
        point={get_by_handle=function(h) return point(h[1],h[2]) end},
        ui={get_window_width=function() return width end,get_window_height=function() return height end,get_ui=function() return root end},
        particle={create=function(args)
            assert(args.type==101743);result.arrows=result.arrows+1
            return {remove=function() result.removed=result.removed+1 end}
        end}}
    local function record(kind,s)
        if kind~='BOSS_HUD_WRITES' then return end
        local f={};for k,v in s:gmatch('([%w_]+)=(%d+)') do f[k]=tonumber(v) end
        for _,n in ipairs({'original','position','scale','rotation'}) do
            result.open[n]=(result.open[n] or 0)+f['open_'..n]
            result.all[n]=(result.all[n] or 0)+f[n]
        end
    end
    local view=factory.new({point=point,round=function() return game_round end,record=record})
    local function snapshot()
        local t={}
        for i,w in ipairs(widgets) do
            if not w.deleted then
                local numbers=string.pack('ddddddd',w.px or 0,w.py or 0,w.sx or 0,w.sy or 0,w.rot or 0,w.w or 0,w.h or 0)
                t[#t+1]=string.pack('I4B',i,w.visible and 1 or 0)..numbers
            end
        end
        result.states[#result.states+1]=table.concat(t)
    end
    for _,b in ipairs(records) do
        if game_round~=b.round then view.clear_warning_pool();game_round=b.round end
        for j=1,32 do view.prepare() end
        local active={}
        local unit={get_point=function() return point(3050,1700) end}
        for _,r in ipairs(b.rows) do
            local s={group=b.group,id=r[1],kind=r[2],x=r[3],y=r[4],dx=r[5],dy=r[6],radius=r[7],span=r[8],stage=r[9],target={unit=unit}}
            view.warning(s);active[#active+1]=s
        end
        snapshot()
        local prevw,prevh=width,height
        for step=1,7 do
            if step==2 then ox=ox+16;oy=oy-8 end
            if step==3 then angle=angle+.05 end
            if step==4 then zoom=zoom==1 and .75 or 1 end
            if step==5 then width,height=width==1280 and 1920 or 1280,height==720 and 1080 or 720 end
            if step==6 then width,height=prevw,prevh end
            for _,s in ipairs(active) do view.draw(s) end
            snapshot()
        end
        for _,s in ipairs(active) do view.release_warning(s) end
        snapshot()
    end
    view.clear_warning_pool()
    snapshot()
    for i=2,#widgets do assert(widgets[i].deleted) end
    result.widgets=#widgets-1
    return result
end
arg={lua_mifa_party_warm_sources='yes'}
local a,b=exercise(original),exercise(candidate)
assert(#a.states==#b.states and #b.states>100)
for i=1,#b.states do assert(a.states[i]==b.states[i],'different widget state at snapshot '..i) end
assert(a.arrows==b.arrows and a.removed==b.removed and a.arrows==a.removed and a.widgets==b.widgets)
for k,name in pairs({pos='position',scale='scale',rotation='rotation'}) do
    assert(a[k]-b[k]==b.all.original-b.all[name],k..' counters did not reconcile')
end
return string.format('{"snapshots":%d,"widgets":%d,"arrows":%d,"baseline":[%d,%d,%d],"candidate":[%d,%d,%d],"open_original_each":%d,"open_written":[%d,%d,%d],"whole_original_each":%d,"whole_written":[%d,%d,%d]}',
    #b.states,b.widgets,b.arrows,a.pos,a.scale,a.rotation,b.pos,b.scale,b.rotation,b.open.original,b.open.position,b.open.scale,b.open.rotation,
    b.all.original,b.all.position,b.all.scale,b.all.rotation)

