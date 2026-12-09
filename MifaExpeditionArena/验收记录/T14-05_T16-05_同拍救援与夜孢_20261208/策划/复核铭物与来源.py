"""Read the shipped source snapshots and archived Y3 log originals. Run from the workspace root."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import re
import subprocess

import openpyxl

here = Path(__file__).resolve().parent
root = here.parents[3]
arena = root / 'MifaExpeditionArena'
pack = root / '秘法远征_策划资料包_20261028'
data = pack / '数据'
script = arena / 'maps/EntryMap/script'
audit = arena / '验收记录'
raw_path = pack / '参考资料/原始美术资源表.xlsx'
merged_path = pack / '美术资源/秘法远征_策划与美术制作总表.xlsx'
read = lambda p: p.read_text(encoding='utf-8-sig')
digest = lambda p: sha256(p.read_bytes()).hexdigest()
rel = lambda p: p.relative_to(root).as_posix()
sources = json.loads(read(data/'art_requirements.json'))
catalog = {item['id']:item for item in json.loads(read(data/'combat_catalog.json'))['items']}
req = {r['content_id']:r for r in sources['requirements']}
mapping = {r['source_id']:r for r in sources['source_mapping']}
issues = {r['id']:r for r in sources['issues']}
raw = openpyxl.load_workbook(raw_path, read_only=True, data_only=True)
merged = openpyxl.load_workbook(merged_path, read_only=True, data_only=True)
merged_req = {r[1]:r for r in list(merged['制作需求'].values)[7:] if r[1]}
merged_map = {r[0]:r for r in list(merged['内容映射'].values)[7:] if r[0]}
merged_issues = {r[0]:r for r in list(merged['差异待办'].values)[7:] if r[0]}
chap = next((pack/'策划正文').glob('07*'))
page_rows = [l for l in read(chap).splitlines() if l.startswith('| UI_')]
assert len(page_rows)==12
caps = {}
for key in ('GAP_002','GAP_007','GAP_012','GAP_018'):
    assert merged_issues[key][3]==issues[key]['action']
    caps[key]={'action':issues[key]['action'],'source_issue':merged_issues[key][1]}
for key in ('GAP_002','GAP_012'):
    ids = issues[key]['content_ids']
    assert len(ids)==(5 if key=='GAP_002' else 6)
    rows = {}
    for id in ids:
        r = req[id]
        assert r['source_ids']==[] and not any(id in m['plan_ids'] for m in mapping.values())
        m = merged_req[id]
        assert (m[0],m[3],m[6],m[7])==(r['requirement_id'],r['new_name'],r['deliverable'],r['asset_family'])
        row = {'name':r['new_name'],'family':r['asset_family'],'source_ids':r['source_ids'],'deliverable':r['deliverable']}
        if key=='GAP_002':row['reference_stat']=catalog[id]['source_name']
        else:row['page_spec']=next(l for l in page_rows if l.startswith('| '+id+' |'))
        rows[id]=row
    caps[key]['checked']=rows
marks={}
retired=['FX-147','FX-148','FX-149']
for key in ['ART-178',*retired]:
    m=mapping[key]
    rng=list(raw[m['source_sheet']].iter_rows(min_row=m['source_row'],max_row=m['source_row'],values_only=True))[0]
    assert rng[0]==m['source_id'] and rng[2]==m['source_name'] and rng[5:9]==tuple(m['source_values'][5:9])
    assert merged_map[key][2]==m['source_name'] and not m['plan_ids'] and not m['requirement_ids']
    assert not any(key in entry['source_ids'] for entry in req.values())
    marks[key]={'name':m['source_name'],'sheet':m['source_sheet'],'row':m['source_row'],'raw_values':rng[5:9],
                'rationale':m['reason'],'source_url':m['source_url'],'direct_content':[]}
caps['GAP_007']['checked']=marks['ART-178']
sp=['SP_023','SP_024','SP_025']
au={k:v for k,v in catalog.items() if k.startswith('AU_')}
assert len(au)==77 and not [v for v in au.values() if v['known_values'].get('spell_id') in sp]
caps['GAP_018']['unknowns']={k:next(txt for txt in catalog[k]['unknowns'] if '4个刻印' in txt and '未披露' in txt) for k in sp}
caps['GAP_018']['existing']={k:au[k]['known_values']['spell_id'] for k in ('AU_075','AU_076','AU_077')}
assert set(caps['GAP_018']['existing'].values())=={'SP_009'}
for id in ('AU_075','AU_076','AU_077'):
    rs=au[id]['art_source']; m=mapping[rs['source_id']]
    assert id in m['plan_ids'] and m['source_row']==rs['row']
runtime='\n'.join(read(p) for p in script.glob('mifa*.lua'))
assert all(key not in runtime for key in ['ART-178','Halloween Pumpkins','节日南瓜',*[marks[k]['name'] for k in retired]])
pages={'营地':'mifa_meta_view.lua','选卡及领取提示':'mifa_choice_view.lua','战斗HUD':'mifa_growth_view.lua','结果':'mifa_training_view.lua'}
scan={}
for place,file in pages.items():
    vk=script/file; content=read(vk)
    text_values=[(i,l.strip()) for i,l in enumerate(content.splitlines(),1) if any(t in l for t in ('铭物','铭物匣','已获续铭'))]
    legacy=[(i,l.strip()) for i,l in enumerate(content.splitlines(),1) if re.search(r'["\x27][^"\x27\n]*(?:Scrolls|Artifacts|Relics)[^"\x27\n]*["\x27]',l) and 'require ' not in l]
    assert not legacy,(file,legacy)
    scan[place]={'file':rel(vk),'localized_terms':text_values}
cards=re.findall(r"^[ ]+(RL_\d+)=[{]name='([^']+)',icon='([^']+)'",read(script/'mifa_relics.lua'),re.M)
assert len(cards)==24 and len(set(c[0] for c in cards))==24
card_ids={c[0] for c in cards}
assert '已获得铭物' in read(script/'mifa_choice_view.lua') and '本局铭物' in read(script/'mifa_training_view.lua')
rooms={}
logs_root=audit/'素炼与铭物资格核对_20261207'
for seats,label in enumerate(['单人','双人','三人'],1):
    fs=sorted((logs_root/label).rglob('lua_player*.log'));assert len(fs)==seats
    sets=[]
    for f in fs:
        entries=[]
        for l in read(f).splitlines():
            if 'event=RELIC_POOL ' not in l:continue
            e=dict(re.findall(r'(\w+)=([^\s]+)',l.split('event=RELIC_POOL ',1)[1]))
            pool=set(e['pool'].split(',')); hand=set(e['options'].split(','))
            assert len(pool)==len(e['pool'].split(',')) and hand<=pool<=card_ids and all(marks[k]['name'] not in l for k in retired)
            if seats==1: assert not pool.intersection({'RL_007','RL_011','RL_017','RL_021'})
            entries.append((e.get('reward'),e['source'],e['pool'],e['options']))
        assert entries
        sets.append(entries)
    assert all(x==sets[0] for x in sets)
    rooms[fs[0].parent.name]={'seats':seats,'shared_pools':len(sets[0]),'counts':[len(x[2].split(',')) for x in sets[0]],'logs':{rel(f):digest(f) for f in fs}}
old=root/'MifaExpeditionArena/playtest_assets/audit_relic_legacy_eligibility.lua'
runner=audit/'T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py'
dll=Path('D:/Program Files/y3/games/2.0/game/Engine/Binaries/Win64/lua54.dll')
cases={}
for code in [old,here/'结算铭物与旧档.lua']:
    run=subprocess.run([str(root/'tools/python/python.exe'),'-B','-X','utf8',str(runner),str(arena),'relic_audit',str(dll),'--external',str(code)],capture_output=True,check=True)
    lines=run.stdout.decode('utf-8-sig').splitlines(); assert lines and all(l.startswith('PASS') for l in lines)
    cases[rel(code)]={'sha256':digest(code),'passed':lines}
files=[raw_path,merged_path,data/'art_requirements.json',data/'combat_catalog.json',chap,*[script/f for f in ('mifa_progression.lua','mifa_training.lua','mifa_training_view.lua','mifa_choice_view.lua','mifa_relics.lua')]]
report={'source_snapshot':sources['as_of'],'source_fingerprints':{rel(p):digest(p) for p in files},'source_gaps':caps,'retired':{k:marks[k] for k in retired},'visible_vocabulary':scan,'current_cards':cards,'native_originals':rooms,'current_lua':cases}
(here/'铭物与来源回执.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('PASS',len(caps),'source gaps,',len(cards),'glyph+name pairs,',sum(r['seats'] for r in rooms.values()),'original logs,',sum(len(v['passed']) for v in cases.values()),'gameplay and view cases')
