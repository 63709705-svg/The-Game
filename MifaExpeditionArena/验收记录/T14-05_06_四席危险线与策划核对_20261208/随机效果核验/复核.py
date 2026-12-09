"""Replay both production drop conditions and independently validate raw rolls and native examples."""
import argparse
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def potion_roll(seed, round_id, enemy, life):
    mask = 2**32 - 1
    h = (seed ^ (round_id * 0x9e3779b9) ^ (enemy * 0x85ebca6b) ^ life) & mask
    h = ((h ^ (h >> 16)) * 0x7feb352d) & mask
    h = ((h ^ (h >> 15)) * 0x846ca68b) & mask
    return ((h ^ (h >> 16)) % 1000) + 1


def wilson(hits, count):
    z = 1.959963984540054
    p = hits / count
    center = p + z*z/(2*count)
    radius = z * math.sqrt(p*(1-p)/count + z*z/(4*count**2))
    return [round(100*(center + sign*radius)/(1+z*z/count), 4) for sign in (-1, 1)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dll', type=Path)
    dll = parser.parse_args().dll.resolve(strict=True)
    evidence = Path(__file__).resolve().parent
    project = evidence.parents[2]
    runner = project / '验收记录/T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py'
    src = project / 'maps/EntryMap/script/mifa_potions.lua'
    history = project / '验收记录/生命药水与三件铭物_20261207/双人/085732d649964078b29cc19380e5859b'
    logs = sorted(history.glob('lua_player*.log'))
    def native(path):
        rows = []
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            if 'event=POTION_ROLL ' not in line:
                continue
            data = dict(re.findall(r'(\w+)=([^\s]+)', line))
            r, e, life = map(int, re.fullmatch(r'r(\d+)\.e(\d+)\.l(\d+)\.potion', data['id']).groups())
            seen = {k:int(data[k]) for k in ['seed','roll','chance','hit']}
            assert potion_roll(seen['seed'], r, e, life) == seen['roll']
            assert seen['hit'] == (seen['roll'] <= seen['chance'])
            rows.append(dict(id=data['id'], **seen))
        return rows
    historical = native(logs[0])
    assert len(logs) == 2 and historical and native(logs[1]) == historical
    assert {(55,1),(56,0)} <= {(r['roll'],r['hit']) for r in historical}
    # An index is hashed directly. No draws are selected on the basis of their outcome.
    tag = 'mifa-potion-verify013-v1:'
    seeds = [int.from_bytes(hashlib.sha256((tag+str(i)).encode('ascii')).digest()[:4],'big') & 0x7fffffff
             for i in range(32768)]
    with tempfile.TemporaryDirectory(dir=project, prefix='mifa_prob_') as tmp:
        d = Path(tmp)
        shutil.copy(evidence / '掉落抽样.lua', d/'sample.lua')
        (d/'seeds.txt').write_text(''.join(f'{s}\n' for s in seeds),encoding='ascii')
        data = []
        for n in range(2):
            out = d/f'result{n}.csv'
            env = dict(os.environ, PYTHONIOENCODING='utf-8',
                       MIFA_SAMPLE_SEEDS=(d/'seeds.txt').relative_to(project).as_posix(),
                       MIFA_SAMPLE_RESULTS=out.relative_to(project).as_posix())
            subprocess.run([sys.executable,'-B',str(runner),str(project),'sample',str(dll),
                            '--external',str(d/'sample.lua')],env=env,check=True)
            data.append(out.read_bytes().replace(b'\r\n',b'\n'))
    assert data[0] == data[1]
    draws = [list(map(int,line)) for line in csv.reader(io.StringIO(data[0].decode('ascii')))]
    assert [r[0] for r in draws] == seeds
    for seed, roll, normal, changed in draws:
        assert roll == potion_roll(seed,1,10,1)
        assert normal == (roll <= 55) and changed == (roll <= 66)
    groups = []
    for col, nominal in [(2,55),(3,66)]:
        hits = sum(r[col] for r in draws)
        groups.append(dict(threshold=nominal, n=len(draws), hits=hits,
                           observed_pct=round(100*hits/len(draws),4),wilson_95_pct=wilson(hits,len(draws)),
                           eight_blocks=[sum(r[col] for r in draws[start:start+4096])
                                         for start in range(0,len(draws),4096)]))
    boundaries = {str(b):next(r for r in draws if r[1]==b) for b in [1,54,55,56,65,66,67,1000]}
    csv_bytes = b'seed,roll,default_55,offline_66\n' + data[0]
    with zipfile.ZipFile(evidence/'逐次抽样.zip','w',compression=zipfile.ZIP_DEFLATED) as output:
        output.writestr('samples.csv',csv_bytes)
    result = dict(seed_tag=tag, seed_count=len(seeds), distinct_seed_count=len(set(seeds)),
                  rows_compared_in_two_fresh_lua_vms=len(draws),
                  matched_additional_drops=sum(r[3]-r[2] for r in draws),
                  mismatches=0, boundary_rows=boundaries, conditions=groups,
                  csv_sha256=digest(csv_bytes),lua_dll_sha256=digest(dll.read_bytes()),
                  source_sha256={name:digest((src.parent/name).read_bytes()) for name in
                                 ('mifa_potions.lua','mifa_progression.lua','mifa_relics.lua','mifa_health_receipt.lua',
                                  'mifa_map_layout.lua','mifa_roles.lua','mifa_combat.lua','mifa_spell_build.lua')},
                  fixture_sha256=digest((project/'playtest_assets/test_piercing_missile_offline.lua').read_bytes()),
                  probe_sha256=digest((evidence/'掉落抽样.lua').read_bytes()),
                  historical_native_pair=dict(room=history.name,identical_rows=historical,
                                              logs={path.name:digest(path.read_bytes()) for path in logs}))
    (evidence/'抽样结果.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(groups),result['matched_additional_drops'],len(historical))


if __name__ == '__main__':
    main()
