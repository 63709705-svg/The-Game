"""Audit MP_001's playable placeholder art, road surface and OB_009 state transitions."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from build_road_surface import PROJECT, build
from verify_map_layout import verify as verify_layout
from verify_roads import verify as verify_roads

sys.path.insert(0, str(PROJECT))
from verify_choices import events, one, read_native, require
from verify_seal import verify as verify_event


def packages():
    result = {}
    for name in ('mp_001', 'mp_001_props', 'stone_rail_100491', 'ob_009', 'area_spells'):
        path = PROJECT/'playtest_assets'/name/'manifest.json'
        spec = json.loads(path.read_text(encoding='utf-8'))
        for file, (expected, size) in spec['files'].items():
            data = (path.parent/file).read_bytes()
            require(len(data) == size and hashlib.md5(data).hexdigest() == expected,
                    f'Local game asset differs from {name}/{file}')
        result[name] = {'manifest':path.relative_to(PROJECT).as_posix(),
                        'verified_dependencies':len(spec['files']),
                        **{k:v for k,v in spec.items() if k.endswith('_id')}}
    return result


def audit_scene(roads, design):
    layout = verify_layout(PROJECT)
    road_mask = PROJECT/'maps/EntryMap/script/mifa_road_surface.lua'
    require(road_mask.read_text(encoding='utf-8') == build(PROJECT), 'Baked road lookup drift')
    replay = verify_roads(roads)
    req = json.loads((design/'数据/art_requirements.json').read_text(encoding='utf-8'))
    ids = ('MP_001', 'OB_001', 'OB_009', 'EV_002')
    inventory = []
    for key in ids:
        item, = (r for r in req['requirements'] if r['content_id'] == key)
        inventory.append({k:item[k] for k in ('content_id','requirement_id','new_name','asset_family',
                                              'status','actual_files','y3_id','validation_evidence')})
    return {'status':'占位场景、道路与封像联调。策划交付快照及美术资源目录未登记本项目定制正式资源。',
            'requirements':inventory,'design_art_directory':str(design/'美术资源'),
            'design_art_directory_media':[str(p.relative_to(design)) for p in (design/'美术资源').rglob('*')
                                          if p.is_file() and p.suffix.lower() not in ('.xlsx','.md')],
            'verified_local_art':packages(),'layout':layout,'road':replay,
            'road_source':'当前GMP主材质逐格与游戏掩码核对，按同地表版本复算第11步四端原生日志。',
            'road_native_logs':str(roads.resolve()),
            'presentation':{'intact':'OB_009 物编 201339863，使用原生模型 100065。',
                            'damaged':'同一实体和模型，设置受损色并更新原生单位名。',
                            'destroyed':'实体移除，原位置播放原生爆散特效 102702，最长保留16个战斗拍。'}}


def audit_states(log):
    event = verify_event(log)
    rows = read_native(log)
    actors = []
    for s in events(rows,'SEAL_SPAWN'):
        n, actor = s['round'], s['actor']
        turns = [r for r in rows if r['round'] == n]
        states = events(turns,'SEAL_ART_STATE',actor=actor)
        hits = events(turns,'DAMAGE_APPLIED',relation='objective',target=actor)
        removed = one(turns,'SEAL_REMOVED',target=actor)
        broken = removed['reason'] == 'destroyed'
        expected = ['intact'] + (['damaged'] if any(float(h['after']) > 0 for h in hits) else [])
        if broken:
            expected.append('destroyed')
        require([r['phase'] for r in states] == expected, f'Unexpected art states on {n}/{actor}')
        require(all(s[k] == r[k] for r in states for k in ('model','slot','x','y')), 'State changed identity')
        require(states[0]['tick'] == s['tick'] and float(states[0]['hp']) == 30, 'Intact state late')
        if 'damaged' in expected:
            first = states[1]
            require(first['tick'] == hits[0]['tick'] and abs(float(first['hp'])-float(hits[0]['after']))<.01,
                    'Damage appearance does not match first nonlethal contact')
        if broken:
            last = states[-1]
            receipt = one(turns,'SEAL_BREAK',actor=actor)
            require(last['fx']=='102702' and float(last['hp'])==0 and last['tick']==receipt['tick']==removed['tick']
                    and removed['_index']<last['_index']<receipt['_index'], 'Native destruction burst mismatch')
        actors.append({'round':int(n),'slot':int(s['slot']),'actor':int(actor),'xy':[int(s['x']),int(s['y'])],
                       'states':expected,'cleanup':removed['reason']})
    case_names = {r['name'] for r in events(rows,'SEAL_CASE') if r['pass']=='1'}
    require({'intact_art','damaged_art','destroyed_art','three_broken_success','interrupted_objects_removed',
             'timeout_at_110s','restart_ready'} <= case_names, 'Missing native UI/appearance checks')
    return {**event,'scenario':'单人三局训练专项，400拍激活、2200拍截止。实际远征另按导演时钟。',
            'native_state_transitions':actors,'destruction_effect':102702}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--roads',type=Path)
    group.add_argument('--seal-log',type=Path)
    parser.add_argument('--design',type=Path)
    parser.add_argument('--out',required=True,type=Path)
    args=parser.parse_args()
    if args.roads and not args.design:
        parser.error('--roads requires the --design source directory')
    report=audit_states(args.seal_log) if args.seal_log else audit_scene(args.roads,args.design)
    args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(args.out)
