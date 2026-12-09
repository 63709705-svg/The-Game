"""Reconstruct the three card labels and the single accepted native click. Verify the archived original screenshots."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from PIL import Image

parser=argparse.ArgumentParser()
parser.add_argument('room',type=Path)
parser.add_argument('--write',action='store_true')
parser.add_argument('--expected-size',choices=['1280x695','1280x720'],required=True)
options=parser.parse_args()
room=options.room.resolve()
assert re.fullmatch('[a-f0-9]{32}',room.name)
log,=room.glob('lua_player01*.log')
content=log.read_text(encoding='utf-8-sig')
assert '[error]' not in content.lower()
rows=[]
for line in content.splitlines():
    if '[MIFA] ' in line:
        row=dict(re.findall(r'(\w+)=(\S+)',line.split('[MIFA] ',1)[1]))
        assert row['run']==room.name and row['client']=='1'
        rows.append(row)
def one(event,**attrs):
    selected=[row for row in rows if row['event']==event and all(row.get(key)==s for key,s in attrs.items())]
    assert len(selected)==1, (event,attrs,len(selected))
    return selected[0]
one('READY',roster='1')
signed=one('RELICFACE_END',cases='8',failures='0',owners='1')
offer=one('CHOICE_OFFER',kind='relic',options='RL_004,RL_010,RL_015')
packet={k:offer[k] for k in ('batch','reward')}
chest=one('RELIC_POOL',source='natural',**packet)['chest']
one('CHEST_END',id=chest,outcome='opened',opener='1')
probe=one('CHOICE_NATIVE_PROBE',source='1',offer_kind='relic',**packet)
assert probe['button']==probe['resolved'] and probe['path'].startswith('GameHUD.')
one('CHOICE_INPUT_SENT',option='RL_015',origin='ui',**packet)
one('CHOICE_INPUT_SYNC',option='RL_015',origin='ui',accepted='1',**packet)
award=one('CHOICE_APPLIED',option='RL_015',origin='ui',player='1',**packet)
one('RELIC_ACQUIRED',option='RL_015',origin='choice',**packet)
assert sum(r['event']=='RELIC_ACQUIRED' for r in rows)==1
labels=[
    ('RL_004','履约甲','每完成一个目标，护甲 +10','已完成 0 个 · 护甲 +0'),
    ('RL_010','惊步','受到敌人伤害时加速，冷却7秒','移速 +30%，持续 2 秒'),
    ('RL_015','素炼','主动确认素品通用升级时提高自身暴伤','每张素品通用升级 · 暴伤 +1 个百分点')]
for slot,(item,name,note,value) in enumerate(labels,1):
    assert f'name=content_{item} pass=1 slot={slot} name={name} note={note} values={value} run={room.name}' in content
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
images={}
expected_size=tuple(map(int,options.expected_size.split('x')))
for tag in ('offer','picked'):
    path=room/f'relicface_{room.name}_{tag}.png'
    with Image.open(path) as img:
        assert img.size==expected_size
        img.verify()
    images[path.name]=sha(path)
cleanup=json.loads((room/'cleanup.json').read_bytes())
assert cleanup['run']==room.name and cleanup['remaining']==0
result={'run':room.name,'passed':True,'cases':int(signed['cases']),'native_clients':1,'natural_chest':chest,
        'cards':[dict(id=i,name=n,description=d,value=v) for i,n,d,v in labels],
        'click':dict(source=1,path=probe['path'],accepted=True,option=award['option'],message_id=award['message_id'],
                     matched_button_handle=probe['button'],acquisitions=1),
        'resolution':list(expected_size),'png_sha256':images,'original_log_sha256':sha(log),'remaining_game_processes':0}
if options.write:
    (room/'结果.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(room.name, 'PASS 8/8; six full labels and one sender-owned pick;', options.expected_size, 'original PNGs.')
