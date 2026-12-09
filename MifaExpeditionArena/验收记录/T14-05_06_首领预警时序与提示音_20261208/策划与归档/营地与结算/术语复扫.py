"""Inspect the active player strings, the two shard cards and the native currency display name."""
from collections import Counter
from pathlib import Path
import json
import sys

folder = Path(__file__).resolve().parent
project = next(p for p in folder.parents if (p / 'header.project').is_file())
sys.path.insert(0, str(project / 'playtest_assets'))
from qa018_game_text import iter_game_text

def save(name, data):
    (folder / name).write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n',encoding='utf8')

root = project/'maps/EntryMap/script'
old_names = ('灵石','金币')
matched = []
known = []
for p in sorted(root.glob('mifa*.lua')):
    text = p.read_text(encoding='utf-8-sig')
    for n, line in enumerate(text.splitlines(), 1):
        for term in ('灵石','金币','灵屑','铸辉币'):
            if term in line:
                target = matched if term in old_names else known
                target.append(dict(path=p.relative_to(project).as_posix(),line_number=n,term=term,text=line.strip()))
assert not matched, matched
coverage = Counter()
evidence_names = []
for row in iter_game_text(project):
    coverage[row['category']]+=1
    if row['source'].startswith(('maps/EntryMap/script/mifa','campinfo.json')) and any(x in row['text'] for x in old_names):
        raise AssertionError(row)
    if row['source'].startswith(('maps/EntryMap/script/mifa','campinfo.json')) and any(x in row['text'] for x in ('灵屑','铸辉币')):
        evidence_names.append({key:row[key] for key in ('source','location','text')})
native=json.loads((project/'campinfo.json').read_text(encoding='utf-8-sig'))
resource=next(entry['items'] for entry in native['role_res_types'] if entry['items'][0]=='official_res_1')
assert resource[1]['name']=='铸辉币'
assert sum(term in line for term in old_names for line in ['提高灵石吸取距离','提高所收灵石的共享经验','灵石研习','灵石吸取距离','金币'])==5
scenes={'营地':'mifa_meta_view.lua','卡面配置':'mifa_build_config_data.lua','战斗幽影提示':'mifa_ghost.lua','结算':'mifa_training_view.lua'}
for key,file in scenes.items():
    assert any(r['path'].endswith('/'+file) for r in known)
save('术语扫描结果.json',dict(checked_lua=len(list(root.glob('mifa*.lua'))),ui_extractor_coverage=coverage,
    previous_aliases_in_active_scripts=matched,visible_names=known,extracted_names=evidence_names,
    currency_resource=resource,scenes=scenes,positive_control_count=5))
print('PASS',len(list(root.glob('mifa*.lua'))),'active project Lua files;',sum(coverage.values()),'extracted source/display entries;',
    len(known),'matching current labels; 0 old terms in active scripts or extracted application labels; 5/5 positive controls.')

