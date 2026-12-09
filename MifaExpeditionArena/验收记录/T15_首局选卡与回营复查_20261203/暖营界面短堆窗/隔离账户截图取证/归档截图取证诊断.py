"""Archive the diagnostic sources and audit genuine old images. Does not open a client."""
import ast
import ctypes
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

OUT=Path(__file__).resolve().parent
PROJECT=OUT.parents[3]
COPY=PROJECT.parent/'.mifa_account_l_20261203'
RUN='8a8956464d694382beb87a97ba5d9bd5'
SCRIPTS=Path('maps/EntryMap/script')
ASSETS=Path('playtest_assets')
sys.path.insert(0,str(COPY/ASSETS))
from account_screenshot_gate import LABELS,png_details


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(engine):
    cap=engine/'LocalData/MifaArenaCaptures'
    dll=engine/'Engine/Binaries/Win64/lua54.dll'
    lib=ctypes.CDLL(str(dll))
    lib.luaL_newstate.restype=ctypes.c_void_p
    lib.luaL_loadbufferx.argtypes=[ctypes.c_void_p,ctypes.c_char_p,ctypes.c_size_t,ctypes.c_char_p,ctypes.c_char_p]
    lib.lua_settop.argtypes=[ctypes.c_void_p,ctypes.c_int]
    lib.lua_close.argtypes=[ctypes.c_void_p]
    files=[ASSETS/'run_check.py',ASSETS/'account_screenshot_gate.py',
           *[SCRIPTS/(s+'.lua') for s in ('mifa_account_check','mifa_account_edge_check','mifa_account_capture_gate')]]
    state=lib.luaL_newstate()
    sources={}
    for f in files:
        src=COPY/f
        if src.suffix=='.lua':
            raw=src.read_bytes()
            assert lib.luaL_loadbufferx(state,raw,len(raw),src.name.encode(),b't')==0
            lib.lua_settop(state,0)
        else:
            ast.parse(src.read_text('utf8'))
        dest=OUT/src.name
        if not dest.exists() or sha(src)!=sha(dest):shutil.copyfile(src,dest)
        assert sha(src)==sha(dest)
        item={'diagnostic_sha256':sha(src),'formal_sha256':sha(PROJECT/f) if (PROJECT/f).is_file() else None}
        if src.name in ('mifa_account_check.lua','mifa_account_edge_check.lua'):
            pat=r"check\('([^']+)'"
            old=re.findall(pat,(PROJECT/f).read_text('utf8'))
            assert old==re.findall(pat,src.read_text('utf8'))
            item['original_assertions_in_same_order']=old
        sources[f.as_posix()]=item
    lib.lua_close(state)
    same={}
    for f in [Path('Playtest.ps1'),Path('archive/archive.json'),
              *[SCRIPTS/(s+'.lua') for s in ('mifa_meta_view','mifa_training_view','mifa_training','mifa_account',
                    'mifa_account_session','mifa_arena','mifa_native_scenario','mifa_expedition_check','mifa_boss_check')]]:
        assert sha(PROJECT/f)==sha(COPY/f)
        same[f.as_posix()]=sha(PROJECT/f)
    actual={p.stem.split(RUN+'_')[1]:png_details(p.read_bytes()) for p in sorted(cap.glob('account_'+RUN+'_*.png'))}
    assert sorted(s for s,v in actual.items() if v['catchup_overlay'])==['bought','returned']
    historical=PROJECT/'验收记录/局外成长与跨局继承_20261126'
    older={p.name:png_details(p.read_bytes()) for p in sorted(historical.glob('*.png'))}
    assert older
    raw=next(cap.glob('account_'+RUN+'_prepare.png')).read_bytes()
    broken=bytearray(raw);broken[raw.index(b'IDAT')+12]^=32
    assert png_details(raw[:-1]) is None and png_details(broken) is None
    prior=(COPY/SCRIPTS/'.log'/RUN/'lua_player01_test_account1.log').read_bytes()
    assert b'ACCOUNT_TEST_END cases=24 failures=0 owners=1' in prior
    storage=PROJECT/'archive/archive_storage.json'
    document=dict(run=RUN,prior_native_end='ACCOUNT_TEST_END cases=24 failures=0 owners=1',
        missing_native_labels=sorted(set(LABELS['account'].split())-set(actual)),original_gamescreens=actual,
        historical_gamescreens=older,formal_archive_read_only={'sha256':sha(storage),'last_write_ns':storage.stat().st_mtime_ns},
        unchanged_sources_sha256=same,diagnostic_sources=sources,all_three_lua_compiled_by=str(dll),
        pillow_rejected_truncation_and_broken_idat_crc=True)
    (OUT/'截图诊断与源指纹.json').write_text(json.dumps(document,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('missing',document['missing_native_labels'],'historical',len(older),'flagged',
          [k for k,v in older.items() if v and v['catchup_overlay']])


if __name__=='__main__':
    audit(Path(sys.argv[1]))
