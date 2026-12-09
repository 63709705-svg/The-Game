"""Replay all local seat/roster states through the two actual choice views in the installed Y3 Lua runtime."""
import hashlib
import json
import os
from pathlib import Path
import runpy
from PIL import ImageFont

OUT=Path(__file__).resolve().parent
FIX=OUT.parent
PRE=FIX.parent/'单局自然晚潮分配'
PROJECT=next(p for p in OUT.parents if (p/'header.project').is_file())
SRC=PROJECT/'maps/EntryMap/script'
old=FIX/'修后实测版本/mifa_choice_view.lua'
new=OUT/'mifa_choice_view.lua'
util=runpy.run_path(str(FIX/'复算两版实际卡序写入.py'))
quote=util['lua_literal']
decode=util['decode']
reference=json.loads(next(PRE.glob('*/performance/solo-heap.json')).read_text('utf8'))
engine,=[mod for mod in reference['modules_before'] if mod['name']=='Game_x64h.exe']
dll=Path(engine['path']).with_name('lua54.dll')
font_path=Path(os.environ['WINDIR'])/'Fonts/msyh.ttc'
font=ImageFont.truetype(str(font_path),20)
mock=r"""
local cache={}
function require(name)
    if not cache[name] then cache[name]=assert(package.preload[name])() end
    return cache[name]
end
local widgets,meth={},{}
function meth:create_child(kind)
    local w=setmetatable({kind=kind,shown=true},{__index=meth});widgets[#widgets+1]=w;return w
end
for _,name in ipairs{'set_anchor','set_z_order','set_font_size','set_text_alignment','set_intercepts_operations',
                     'set_widget_relative_scale','set_button_enable','add_local_event'} do meth[name]=function() end end
function meth:set_ui_size(w,h) self.width,self.height=w,h end
function meth:set_visible(v) self.shown=v end
function meth:is_visible() return self.shown end
function meth:set_absolute_pos(x,y) self.x,self.y=x,y end
function meth:get_absolute_x() return self.x end
function meth:get_absolute_y() return self.y end
function meth:set_text(v) self.text=v end
function meth:set_text_color() end
function meth:set_image(v) self.image=v end
local hud=setmetatable({}, {__index=meth})
local myseat=1
local viewer={get_id=function() return myseat end}
y3={sync={onSync=function() end},player={with_local=function(cb) cb(viewer) end},
    ui={get_ui=function() return hud end,get_window_width=function() return 1902 end,get_window_height=function() return 1033 end}}
GameAPI={get_ui_resolution_y=function() return 1080 end};arg={}
local s
local view=assert(load(VIEW))().new({snapshot=function() return s end})
local Build=require('mifa_spell_build')
local build=Build.new(0,true)
local picks={assert(Build.preview(build,'SP_007')),assert(Build.preview(build,'SP_013')),assert(Build.preview(build,'UG_006'))}
local members,lines={},{}
local function run(kind,subkind,submitted,level,n,me,code)
    local id=tostring(#lines+1)
    s=nil;view.step()
    members={}
    local mask=code
    for i=1,n do
        local state=mask%3;mask=mask//3
        members[i]={seat=i,submitted=state==1,left=state==2}
    end
    myseat=me
    s={active=true,kind=kind,offer_kind=subkind,level=level,round=1,batch_id='r.'..id,reward_id='q.'..id,
       choices=picks,revision=1,seconds=20,members=members,spell_id='SP_013',node=14,submitted=submitted,selected='SP_013'}
    view.step()
    local v=view.inspect()
    assert(v.visible and (submitted and v.visible_button_count==0 or not submitted and v.visible_button_count==3))
    local sub,mem
    for _,w in ipairs(widgets) do
        if w.shown and w.text==v.subtitle then sub=w end
        if w.shown and w.text==v.members then mem=w end
    end
    assert(sub and mem and sub.height==42 and mem.height==42)
    lines[#lines+1]=table.concat({kind,subkind,tostring(submitted),level,n,me,code,sub.text,sub.width,mem.text,mem.width,sub.x,sub.y,mem.x,mem.y},'\t')
end
for n=1,4 do
    for me=1,n do for mask=0,3^n-1 do run('level','level',false,26,n,me,mask) end end
end
for _,variant in ipairs{{'event','generic'},{'event','imprint'},{'attune','attune'},{'level','level'}} do
    for _,waiting in ipairs{false,true} do run(variant[1],variant[2],waiting,99999,4,4,43) end
end
return table.concat(lines,'\n')
"""
common="package.preload.mifa_spell_build=assert(load("+quote((SRC/'mifa_spell_build.lua').read_text('utf8'))+"));\n"
common+="package.preload.mifa_spell_icons=assert(load("+quote((SRC/'mifa_spell_icons.lua').read_text('utf8'))+"));\n"
results=[]
for file in (old,new):
    raw=decode(common+'local VIEW='+quote(file.read_text('utf8'))+'\n'+mock,dll)
    results.append([line.split('\t') for line in raw.splitlines()])
checks=[]
for a,b in zip(*results,strict=True):
    assert len(a)==len(b)==15
    assert a[:8]==b[:8] and a[9]==b[9] and a[11:]==b[11:]
    for index,text in [(8,b[7]),(10,b[9])]:
        assert float(b[index])<=float(a[index])
        if b[2]=='true':assert a[index]==b[index]
        assert font.getlength(text)+8<=float(b[index]),(text,b[index])
    checks.append(dict(kind=b[0],offer=b[1],waiting=b[2]=='true',level=int(b[3]),n=int(b[4]),viewer=int(b[5]),
                       roster_code=int(b[6]),subtitle=b[7],subtitle_BeforeAfter=[int(a[8]),int(b[8])],
                       members=b[9],members_BeforeAfter=[int(a[10]),int(b[10])],
                       reference_font_20px_widths=[round(font.getlength(b[7]),2),round(font.getlength(b[9]),2)]))
assert len(checks)==sum(n*3**n for n in range(1,5))+8
summary=dict(before_sha256=hashlib.sha256(old.read_bytes()).hexdigest(),after_sha256=hashlib.sha256(new.read_bytes()).hexdigest(),
             source_font=font_path.name,states=len(checks),native_lua=dll.name,
             minimum_reference_font_spare_design_width=min(
                 min(r['subtitle_BeforeAfter'][1]-r['reference_font_20px_widths'][0],
                     r['members_BeforeAfter'][1]-r['reference_font_20px_widths'][1]) for r in checks),
             members_width_ranges_by_seat_count={n:[
                 min(r['members_BeforeAfter'][1] for r in checks if r['n']==n and not r['waiting']),
                 max(r['members_BeforeAfter'][1] for r in checks if r['n']==n and not r['waiting'])]
                 for n in range(1,5)},
             samples=[next(r for r in checks if r['n']==n and r['roster_code']==0) for n in range(1,5)]+checks[-8:])
(OUT/'成员状态与极限文案回放.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n','utf8')
print(summary['states'],[(r['n'],r['members_BeforeAfter']) for r in summary['samples'][:4]])

