"""Replay each seat's archived barrage geometry through both real Lua view modules and a recording UI adapter."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import runpy
import sys

here=Path(__file__).resolve().parent
proj=next(p for p in here.parents if (p/'header.project').exists())
base=proj/'maps/EntryMap/script/mifa_boss_attacks_view.lua'
frozen=here/'原始弹幕视图.lua'
if frozen.is_file():
    base=frozen
candidate=here/'mifa_boss_attacks_view.lua'
driver=here/'逐控件回放.lua'
room=Path(sys.argv[1])
dest=Path(sys.argv[2])
lib=Path(r'D:\Program Files\y3\games\2.0\game\Package\ExternalResource\mock_mls\lua54.dll')
lua=runpy.run_path(str(here.parent/'回营/用真实四局回放HUD.py'))['lua']
result={}
for seat in range(1,5):
    events=defaultdict(list)
    path=room/f'lua_player0{seat}_test_account{seat}.log'
    for line in path.read_bytes().splitlines():
        if b' event=BOSS_WARN ' not in line:continue
        f={k.decode():v.decode() for k,v in re.findall(rb'\b(\w+)=([^\s]+)',line)}
        assert f['run']==room.name and int(f['client'])==seat
        fields=[f['id'],json.dumps(f['kind']),*(f[k] for k in ('x','y','dx','dy','radius','span','stage'))]
        events[int(f['round']),int(f['source']),int(f['group'])].append('{'+','.join(fields)+'}')
    data='{'+','.join('{round=%d,group=%d,rows={%s}}'%(r,g,','.join(ls)) for (r,_,g),ls in events.items())+'}'
    def module(p):
        return '(function()\n'+p.read_text('utf-8-sig')+'\nend)()'
    code='local a,b='+module(base)+','+module(candidate)+'\nlocal data='+data+'\nreturn (function(...)\n'+driver.read_text('utf-8')+'\nend)(a,b,data)'
    result[seat]=json.loads(lua(lib,code.encode('utf-8')))
hashes={k:hashlib.sha256(p.read_bytes()).hexdigest() for k,p in [('baseline',base),('candidate',candidate),('lua54',lib)]}
dest.write_text(json.dumps(dict(room=room.name,hashes=hashes,seats=result),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(result[1])

