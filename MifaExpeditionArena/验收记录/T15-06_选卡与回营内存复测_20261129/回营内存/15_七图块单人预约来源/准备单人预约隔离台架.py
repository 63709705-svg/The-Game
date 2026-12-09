"""Prepare a fixed clone from the field layout trial, retaining the original heap window and 1x gameplay."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import sys

out=Path(__file__).resolve().parent
workspace=out.parents[4]
original=workspace/'.mifa_layout_field_20261130'
stage=workspace/'.mifa_va_solo_20261130'
other=workspace/'.mifa_card_solid_20261130'
project=Path('MifaExpeditionArena')
panel=project/'maps/EntryMap/script/mifa_choice_view.lua'
archive=project/'archive/archive_storage.json'
natural=project/'playtest_assets/natural_heap_window.py'
observer=project/'playtest_assets/va_scope_window.py'
options=project/'playtest_assets/run_check.py'
card_hash='4b789e0b2d22cfadbb276efb5a6c90291738d6732ef7b5ff9690daf06afe09e1'
slot_hash='dc52a86d52ddefe5f8ec7ce2c042c707a89c7c9afdd43c7b6d6a27a3772dc5d8'
def sha(file):return hashlib.sha256(file.read_bytes()).hexdigest()
def replace_once(text,old,new):
    if text.count(old)!=1:raise ValueError('unexpected baseline '+old[:60])
    return text.replace(old,new)
def files(root):
    result={}
    for base in (root/project,root/'tools'):
        for p in base.rglob('*'):
            if not p.is_file() or {'.log','验收记录','__pycache__'}&set(p.relative_to(base).parts):continue
            result[p.relative_to(root).as_posix()]=sha(p)
    return result
def verify():
    before,ready=files(original),files(stage)
    allowed={p.as_posix()for p in (archive,panel,natural,observer)}
    changed={p:dict(before=before.get(p),after=ready.get(p)) for p in sorted(set(before)|set(ready)) if before.get(p)!=ready.get(p)}
    assert set(changed)==allowed,(set(changed),allowed)
    assert ready[panel.as_posix()]==card_hash and ready[archive.as_posix()]==slot_hash
    assert before[panel.as_posix()]=='992edcc7167ca04b6995ce30ef827228910b6f2035496636d8cbab42b79cb16f'
    assert sha(out/'va_scope_window.py')==ready[observer.as_posix()]
    for p in (natural,observer):compile((stage/p).read_bytes(),str(p),'exec')
    assert (stage/project/'header.project').is_file()
    agg=lambda d:hashlib.sha256('\n'.join(p+' '+d[p] for p in sorted(d)).encode()).hexdigest()
    slots={s['role_id']:len(json.loads(s['archive']['2']['data_value'])) for s in json.loads((stage/archive).read_text(encoding='utf-8-sig')).values()}
    assert slots=={1:494,2:90,3:90,4:90}
    record=dict(single_client=True,panel_sha256=card_hash,initial_profile_sha256=slot_hash,
        baseline='140b191024044b52b38c0095e4a265d2',two_line_control='1e4b4cc80e4240a6b0ce29afbc9d1d2e',
        source_count=len(before),prepared_count=len(ready),source_paths_sha256=agg(before),ready_paths_sha256=agg(ready),
        changed_or_added=changed,initial_slot_2_key_counts=slots,unchanged_run_check_sha256=ready[options.as_posix()],
        managed_runtime='Original seeded solo camp check with natural heap and snapshot sampler; one source-only real-time VA window.')
    (stage/'va_stage.json').write_text(json.dumps(record,indent=2),encoding='utf8')
    (out/'单人入场冻结校验.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
    print(len(ready),len(changed),card_hash[:12])
def prepare():
    assert stage.parent==workspace and stage.name=='.mifa_va_solo_20261130' and not stage.exists()
    assert sha(other/panel)==card_hash and sha(other/'original_494_test_profile.json')==slot_hash
    for p in (original,other):
        assert p.is_dir() and not p.is_symlink()
    stage.mkdir()
    for top in (project,Path('tools')):
        shutil.copytree(original/top,stage/top,ignore=shutil.ignore_patterns('.log','验收记录','__pycache__'))
    shutil.copy2(other/panel,stage/panel)
    shutil.copy2(other/'original_494_test_profile.json',stage/archive)
    shutil.copy2(out/'va_scope_window.py',stage/observer)
    src=(stage/natural).read_text(encoding='utf8')
    src=replace_once(src,'from solo_heap_trace import BoundHeap','from solo_heap_trace import BoundHeap\nfrom va_scope_window import BoundVA')
    src=replace_once(src,'        self.scans = set()', '        self.scans = set()\n        self.va = BoundVA(self)')
    src=replace_once(src,'            self.start()','            self.start()\n            try:\n                self.va.start()\n            except Exception as va_error:\n                self.va.error = repr(va_error)\n                self.va.finish("va_start_failed")')
    src+='\n    def poll(self):\n        super().poll()\n        self.va.poll()\n\n    def __exit__(self, exc_type, exc, tb):\n        try:\n            if self.va.open_qpc is not None and not self.va.closed:\n                self.va.finish("supervisor_exit")\n        finally:\n            super().__exit__(exc_type, exc, tb)\n'
    (stage/natural).write_text(src,encoding='utf8')
    verify()
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--verify-only',action='store_true')
    if p.parse_args().verify_only:verify()
    else:prepare()
