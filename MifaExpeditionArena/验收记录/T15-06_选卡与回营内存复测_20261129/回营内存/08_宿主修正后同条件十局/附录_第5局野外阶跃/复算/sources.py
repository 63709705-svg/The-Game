from pathlib import Path
PROJECT=next(x for x in (Path(__file__).resolve().parent,*Path(__file__).resolve().parents) if (x/'header.project').is_file())
C=PROJECT/'验收记录/T15-06_选卡与回营内存复测_20261129/回营内存'
FOLDERS={'521d':PROJECT/'验收记录/T15-06_四席卡顿内存与拾取_20261128/结算内存/08_同进程十局自然远征',
         '1f94':C/'03_同条件十局回营','e184':C/'08_宿主修正后同条件十局'}
def source(guid):
    a=FOLDERS[guid[:4]]
    for f in (a,a/guid,PROJECT/'maps/EntryMap/script/.log'/guid):
        if (f/'performance/process.csv').is_file() and next(f.glob('lua_player01_*.log'),None): return f
    raise FileNotFoundError(guid)
