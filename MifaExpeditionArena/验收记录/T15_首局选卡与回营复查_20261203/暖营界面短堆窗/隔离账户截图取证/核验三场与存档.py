"""Reconcile all three archived real game logs/PNGs with their per-page receipts and real local archives."""
from pathlib import Path
import hashlib
import json
import sys

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[1]
PROJECT=OUT.parents[3]
COPY=PROJECT.parent/'.mifa_account_l_20261203'
sys.path.insert(0,str(COPY/'playtest_assets'))
from verify_account_storage import check_profile


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def read(file):
    return json.loads(file.read_text('utf-8-sig'))


def slot2(file):
    return {n:len(json.loads(data['archive']['2']['data_value'])) for n,data in read(file).items()}


def run():
    rooms={'普通购买':'07569ebf75104a2483f9c593a81652fa','新进程读档':'8ba03cdd96da42f5aca9c892c4bfc1f2',
           '旧档边界':'8f95cb64b1094471983d56e49ea16431'}
    formal=PROJECT/'archive/archive_storage.json'
    independent=COPY/'archive/archive_storage.json'
    before=read(OUT/'截图诊断与源指纹.json')['formal_archive_read_only']
    after={'sha256':sha(formal),'last_write_ns':formal.stat().st_mtime_ns}
    assert before==after
    fields=json.loads(read(independent)['test_account1']['archive']['2']['data_value'])
    totals={}
    for label,rid in rooms.items():
        doc=read(OUT/(rid+'_实机截图核查.json'))
        dest=ROOT/rid
        assert sha(dest/'lua_player01_test_account1.log')==doc['log_sha256']
        for detail in doc['images'].values():
            assert sha(dest/detail['png'])==detail['sha256']
        totals[label]={'room':rid,'native_cases':len(doc['cases']),'native_shots':len(doc['images']),
                       'requests':sum(v['requests'] for v in doc['images'].values()),
                       'archived_log_and_all_png_sha256_match':True}
    result=dict(formal_measurement_before_or_during=before,formal_after=after,formal_bytes=formal.stat().st_size,
                formal_slot2=slot2(formal),independent_archive={'sha256':sha(independent),'bytes':independent.stat().st_size,'slot2':slot2(independent)},
                independent_profile_readback={'普通购买':check_profile(fields,rooms['普通购买'],False),
                                              '旧档边界':check_profile(fields,rooms['旧档边界'],True)},
                tests=totals)
    (OUT/'三场用例与正式存档只读核验.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(totals,result['independent_archive'])


if __name__=='__main__':
    run()
