from pathlib import Path
from hashlib import sha256
import json,sys
import openpyxl as x
here=Path(__file__).resolve().parent
root=here.parents[3]
assets=root/'秘法远征_策划资料包_20261028'
art=json.loads((assets/'数据/art_requirements.json').read_text('utf-8-sig'))
world=json.loads((assets/'数据/world_catalog.json').read_text('utf-8-sig'))
raw=assets/'参考资料/原始美术资源表.xlsx'
sumbook=assets/'美术资源/秘法远征_策划与美术制作总表.xlsx'
wr=x.load_workbook(raw,read_only=True);ws=x.load_workbook(sumbook,read_only=True)
catalog={r['id']:r for r in world['records']}
ids=[f'MP_{i:03}' for i in range(1,5)]
source={}
for i,key in enumerate(['ART-175','ART-176'],182):
 row=list(wr['角色皮肤与场景'].values)[i-1]
 record=next(a for a in art['source_mapping'] if a['source_id']==key)
 assert list(row[:3])==[key,record['source_category'],record['source_name']] and record['source_row']==i and record['plan_ids']==ids
 source[key]={'row':i,'evidence':list(row[:9]),'plan_ids':ids}
gaps={}
for i,key in [(13,'GAP_006'),(18,'GAP_011')]:
 r=next(ws['差异待办'].iter_rows(min_row=i,max_row=i,values_only=True));assert r[0]==key;gaps[key]=list(r[:6])
req={}
for key in ids+['OB_008','OB_013']:
 a=next(x for x in art['requirements'] if x['content_id']==key)
 assert a['physical_file_count'] is None
 if key.startswith('MP'):assert set(('ART-175','ART-176'))<=set(a['source_ids'])
 else:assert a['source_ids']==[] and catalog[key]['unknowns'] and not a['actual_files']
 req[key]={k:a[k] for k in ('new_name','asset_family','source_ids','physical_file_count','deliverable','reuse')};req[key]['catalog']=catalog[key]['known_values']
paths=[raw,sumbook,assets/'数据/world_catalog.json',assets/'数据/art_requirements.json',assets/'策划正文/05_关卡事件与刷怪.md',root/'MifaExpeditionArena/maps/EntryMap/script/mifa_map_layout.lua',root/'MifaExpeditionArena/maps/EntryMap/script/mifa_frost_layout.lua']
m={'source_mapping':source,'source_gaps':gaps,'requirements':req,'approved_scope':'本地四图模块、布局、可破物复用；双生隙门和返照晶五状态设计，物理文件数待交付；落实规格见同目录说明。','source_sha256':{str(p.relative_to(root)):sha256(p.read_bytes()).hexdigest() for p in paths}}
(here/'场景来源快照.json').write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf-8')
# Validate native stream independently using the current verifier.
sys.path.insert(0,str(root/'MifaExpeditionArena/playtest_assets'))
from verify_stepmark import verify
room=root/'MifaExpeditionArena/验收记录/T16-02_行震印踩印与余震_20261130/8ece3f654ed24a1d9f3801aa4dec2ea6'
v=verify(room,2);assert v['matching_events_per_client']==292 and v['cases_per_client']==25
v['source_sha256']={p.name:sha256(p.read_bytes()).hexdigest() for p in sorted(room.glob('lua_player*.log'))}
(here/'行震印原房复算.json').write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
