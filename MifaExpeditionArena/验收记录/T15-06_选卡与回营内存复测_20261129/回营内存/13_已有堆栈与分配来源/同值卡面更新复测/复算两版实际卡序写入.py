"""Replay real level 24–26 options through the old and new choice widgets with the installed Y3 Lua 5.4."""
import ctypes as ct
import hashlib
import json
import os
from pathlib import Path
import re

OUT=Path(__file__).resolve().parent
PROJECT=next(p for p in OUT.parents if (p/'header.project').is_file())
SRC=PROJECT/'maps/EntryMap/script'
BASE=OUT.parent/'单局自然晚潮分配'
ROOM=BASE/'4e4a8365f49a480589e2c4cf7c2348de'

def lua_literal(source):
    assert ']========]' not in source
    return '[========['+source+']========]'

def decode(script,dll_path):
    runtime=ct.CDLL(str(dll_path))
    runtime.luaL_newstate.restype=ct.c_void_p
    runtime.luaL_openlibs.argtypes=[ct.c_void_p];runtime.lua_close.argtypes=[ct.c_void_p]
    runtime.luaL_loadbufferx.argtypes=[ct.c_void_p,ct.c_void_p,ct.c_size_t,ct.c_char_p,ct.c_char_p]
    runtime.lua_pcallk.argtypes=[ct.c_void_p,ct.c_int,ct.c_int,ct.c_int,ct.c_ssize_t,ct.c_void_p]
    runtime.lua_tolstring.argtypes=[ct.c_void_p,ct.c_int,ct.POINTER(ct.c_size_t)]
    runtime.lua_tolstring.restype=ct.c_void_p
    state=runtime.luaL_newstate();runtime.luaL_openlibs(state)
    try:
        code=("local ok,ret=xpcall(function() "+script+"\nend,debug.traceback);if not ok then error(ret) end;return ret").encode()
        rc=runtime.luaL_loadbufferx(state,code,len(code),b'choice_value_replay',None) or runtime.lua_pcallk(state,0,1,0,0,None)
        n=ct.c_size_t();ptr=runtime.lua_tolstring(state,-1,ct.byref(n))
        s=ct.string_at(ptr,n.value).decode() if ptr else ''
        if rc:raise ValueError(s)
        return s
    finally:runtime.lua_close(state)

def main():
    script_files=(BASE/'实测版本'/'mifa_choice_view.lua',SRC/'mifa_choice_view.lua')
    meta=json.loads((ROOM/'performance/solo-heap.json').read_text('utf8'))
    game,=[r for r in meta['modules_before'] if r['name'].lower()=='game_x64h.exe']
    dll=Path(game['path']).with_name('lua54.dll')
    events=[]
    for ln in next(ROOM.glob('lua_player*.log')).read_text('utf8').splitlines():
        if ' event=CHOICE_APPLIED ' not in ln and ' event=CHOICE_OFFER ' not in ln:continue
        r=dict(re.findall(r'(\w+)=([^\s]+)',ln.split('[MIFA] ',1)[1]))
        if r['round']!='1':continue
        level=re.fullmatch(r'r1\.level(\d+)',r['batch'])
        if r['event']=='CHOICE_OFFER':
            if level and int(level[1]) in (24,25,26):
                ids=r['options'].split(',')
                assert all(re.fullmatch('[A-Z]+_[0-9]+',v) for v in ids)
                events.append('offer('+level[1]+', {'+','.join(json.dumps(v) for v in ids)+'})')
        else:
            element=re.fullmatch(r'r1\.attune\d+\.(7|14)',r['batch'])
            assert re.fullmatch('[A-Z]+_[0-9]+',r['option'])
            events.append(f"pick('{r['option']}',{r['before']},{r['after']},{element[1] if element else 'nil'})")
            if level and int(level[1])==26:break
    runtime=r"""
    local loaded={}
    function require(name)
        if not loaded[name] then loaded[name]=assert(package.preload[name])() end
        return loaded[name]
    end
    local Build=require('mifa_spell_build')
    local widgets, wmethods, counts={}, {}, {}
    function wmethods:create_child(kind)
        local w=setmetatable({kind=kind,handle=tostring(#widgets+1),shown=true}, {__index=wmethods})
        widgets[#widgets+1]=w
        return w
    end
    for _,name in ipairs{'set_anchor','set_ui_size','set_z_order','set_font_size','set_text_alignment','set_intercepts_operations',
                          'set_widget_relative_scale','set_button_enable','add_local_event'} do
        wmethods[name]=function() end
    end
    local function count(name) counts[name]=(counts[name] or 0)+1 end
    function wmethods:set_visible(v) self.shown=v;count('visible') end
    function wmethods:is_visible() return self.shown end
    function wmethods:set_absolute_pos(x,y) self.x=x;self.y=y;count('position') end
    function wmethods:get_absolute_x() return self.x end
    function wmethods:get_absolute_y() return self.y end
    function wmethods:set_text(v) self.text=v;count('text') end
    function wmethods:set_text_color(r,g,b) self.color=table.concat({r,g,b},',');count('color') end
    function wmethods:set_image(v) self.image=v;count('image') end
    local hud=setmetatable({}, {__index=wmethods})
    local viewer={get_id=function() return 1 end}
    y3={sync={onSync=function() end},player={with_local=function(cb) cb(viewer) end},
        ui={get_ui=function() return hud end,get_window_width=function() return 1280 end,get_window_height=function() return 720 end}}
    GameAPI={get_ui_resolution_y=function() return 720 end}
    arg={}
    local s=nil
    local view=load(VIEW)().new({snapshot=function() return s end})
    local state=Build.new(0,false)
    local lines={}
    function pick(id,before,after,node)
        local ok,change
        if node then ok,change=Build.attune(state,'SP_003',node,id) else ok,change=Build.apply(state,id) end
        assert(ok and math.abs(before-change.before)<.0001 and math.abs(after-change.after)<.0001,id)
    end
    function offer(level,ids)
        s=nil;view.step()
        counts={}
        local choices={}
        for _,id in ipairs(ids) do choices[#choices+1]=assert(Build.preview(state,id)) end
        s={active=true,kind='level',offer_kind='level',level=level,round=1,batch_id='r1.level'..level,reward_id='local'..level,
            choices=choices,revision=1,seconds=20,members={{seat=1}}}
        view.step()
        local snap=view.inspect()
        assert(snap.visible and snap.visible_button_count==#ids)
        for i,b in ipairs(snap.buttons) do assert(b.id==ids[i] and b.visible) end
        if level<25 then return end
        local vals={}
        for _,w in ipairs(widgets) do vals[#vals+1]=table.concat({w.kind,w.handle,tostring(w.shown),tostring(w.text),tostring(w.color),tostring(w.image),tostring(w.x),tostring(w.y)},'|') end
        lines[#lines+1]=table.concat({level,counts.text or 0,counts.color or 0,counts.image or 0,counts.visible or 0,counts.position or 0,table.concat(vals,';')},'\t')
    end
    """
    common="package.preload.mifa_spell_build=assert(load("+lua_literal((SRC/'mifa_spell_build.lua').read_text('utf8'))+"));\n" + "package.preload.mifa_spell_icons=assert(load("+lua_literal((SRC/'mifa_spell_icons.lua').read_text('utf8'))+"));\n"
    results=[]
    for version,p in zip(('before','after'),script_files):
        code=common+"local VIEW="+lua_literal(p.read_text('utf8'))+"\n"+runtime+"\n"+'\n'.join(events)+"\nreturn table.concat(lines,'\\n')"
        lines=decode(code,dll).splitlines()
        for raw in lines:
            a=raw.split('\t')
            assert len(a)==7,(len(a),raw[:90])
            results.append(dict(version=version,view_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),level=int(a[0]),set_text=int(a[1]),
                set_text_color=int(a[2]),set_image=int(a[3]),set_visible=int(a[4]),set_absolute_pos=int(a[5]),presentation_sha256=hashlib.sha256(a[6].encode()).hexdigest()))
    assert len(results)==4 and all(results[i]['presentation_sha256']==results[i+2]['presentation_sha256'] for i in (0,1))
    (OUT/'两版实际卡序重放写入次数.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n','utf8')
    print([(r['version'],r['level'],r['set_text'],r['set_text_color']) for r in results])
if __name__=='__main__':main()
