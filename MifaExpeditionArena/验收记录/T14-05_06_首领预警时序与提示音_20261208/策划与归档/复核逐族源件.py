"""Reconcile current source objects and payload bytes against the existing per-family asset registry."""
from pathlib import Path
import json
import hashlib
import re
import os

here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'header.project').is_file())
archive=project/'验收记录/第14步美术与音画联调_20261126'
def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))
def item(path):
    raw=path.read_bytes()
    return {'file':os.path.relpath(path,here).replace('\\','/'),'size_bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
catalog=read(archive/'逐族占位与正式交付索引.json')['资产族登记']
rows={row['内容ID']:row for row in catalog}
for identity,rid,family in [('BS_001','REQ_BS_001','AF_BS_001'),('UI_HUD','REQ_UI_HUD','AF_UI_COMMON'),('D_ART_AUDIO','REQ_D_ART_AUDIO','AF_AUDIO'),('SP_013','REQ_SP_013','AF_SP_013')]:
    assert rows[identity]['需求ID']==rid and rows[identity]['资产族']==family
original=read(archive/'术式界面与声音清单.json')['声音源与实际项目播放键']
script=project/'maps/EntryMap/script'
sound_src=(script/'mifa_feedback.lua').read_text(encoding='utf8')
sounds={}
for key in ('barrage','tracking','rescue_wait','rescue_done','hit','vortex'):
    prior=original[key]
    packet=item(project/prior['已打包文件'])
    assert packet['sha256']==prior['sha256']
    table=read(project/prior['编辑器对象'])
    call=re.search(r"\b"+key+r"=\{(\d+),'(\w+)',(\d+),(\d+),(\d+)\}",sound_src)
    assert call and int(call[1])==table['key']==prior['播放编号']
    assert prior['源声音编号']==table['sound_id']==table['sound_id_list'][0]['sound_id']
    sounds[key]={'播放编号':table['key'],'源音编号':table['sound_id'],'总线':call[2],'音量':int(call[3]),
                 '保留拍':int(call[4]),'间隔拍':int(call[5]),'源音':packet,'声音对象':item(project/prior['编辑器对象'])}
prior=read(project/'验收记录/T14-05_06_整扇与端帽_20261208/官方白图与色线原件复核.json')
texture=project/'playtest_assets/spell_icons'/prior['file']
assert item(texture)['sha256']==prior['sha256'] and prior['icon_id']==106329
assert 'set_image(106329)' in (script/'mifa_boss_attacks_view.lua').read_text(encoding='utf8')
assert 'model=100786,template=201339863' in (script/'mifa_boss.lua').read_text(encoding='utf8')
registry={i:{'需求':rows[i]['需求ID'],'资产族':rows[i]['资产族']} for i in ('BS_001','UI_HUD','D_ART_AUDIO','SP_013')}
payload={'状态':'玩法占位。本批未交付正式声画或美术终审。',
    '现有族':registry,'声音':sounds,'矩形白纹理':{'图像编号':106329,'原件':item(texture),'原件索引':item(project/'验收记录/T14-05_06_整扇与端帽_20261208/官方白图与色线原件复核.json')},
    '首领':{'模型编号':100786,'单位模板':201339863,'对象':item(project/'maps/EntryMap/editor_table/editorunit/201339863.json')},
    '源码':[item(script/f) for f in ('mifa_boss.lua','mifa_boss_attacks.lua','mifa_boss_attacks_view.lua','mifa_rescue_view.lua','mifa_feedback.lua')],
    '既有登记':[item(archive/'逐族占位与正式交付索引.json'),item(archive/'术式界面与声音清单.json')]}
(here/'声音与预警源件.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print('PASS 4 family IDs, 6 current Y3 sound objects with matching archived OGG bytes, boss template and white texture SHA-256, 5 source modules.')

