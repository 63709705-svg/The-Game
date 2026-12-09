"""Prepare a four-client J-card test with the official profile attached only to seat three."""
import ast
import hashlib
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / '真实选卡短窗'
BASE = {
    'Playtest.ps1':'d7c0b8e4c75430794ee2a7f0538cf74fe5c960497895578b059b796f34d94cb2',
    'run_check.py':'3c296c7b3c2ec78c148d6c090ea09bd02494f226f9d77c316a96906f415ad382',
    'mifa_natural_party_check.lua':'7de005e1f05147bf6da93908941b8dfc511f80409ff331e751c7dfffb36be94a',
    'mifa_target_tracy_check.lua':'5082cd5fc77b83831332b341cc637d4cccc40cc667b36353e89e4821155748f3',
    'test_target.py':'1367e7ca4734537719580ff35d4667a47003502056aef2fd08423c12c3f1396a',
    'capture_target.py':'29db97917b2fbd72b75b6956409cbfe210b4eee564ba5666f7be522e14c08ab7',
    'verify_target_tracy.py':'eabcb13f4ea18cf0690e5d11fd14c21630e087aaabcffcb1537616a6f31ad37d',
}
J_CARD = '6dd2871046a21c41d7866a249ecc23783c6ec01917ecc16e19a32d31b422d858'


def change(text, old, new):
    assert old in text, old
    return text.replace(old, new)


def functions(path, names):
    text = path.read_text('utf-8')
    items = {n.name:ast.get_source_segment(text, n) for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)}
    return '\n\n'.join(items[name] for name in names)+'\n'


def build_analysis():
    helpers = functions(HERE.parent/'tracy_calls.py', ['logread','add_early_frames','zone_frame_report'])
    for before,after in [
        ("meta['seats']['1']", "meta['seats']['3']"), ("r['client']=='1'", "r['client']=='3'"),
        ("m['seat']=='1'", "m['seat']=='3'"), ("streams['1']", "streams['3']"),
        ("fid=f'1/", "fid=f'3/"), ("dict(seat='1'", "dict(seat='3'"), ("if f['seat']=='1'", "if f['seat']=='3'")]:
        helpers = change(helpers,before,after)
    imports = "import bisect\nfrom collections import Counter\nimport json\nfrom pathlib import Path\nimport sys\nsys.path.insert(0,str(Path(__file__).resolve().parent.parent))\nfrom tracy_calls import FIELD,group,exporter,names\n\n"
    (HERE/'p3_frame_helpers.py').write_text(imports+helpers,encoding='utf8')
    target = functions(PREVIOUS/'复核目标短窗.py', ['actual_target','points','card_source_coverage'])
    target = change(target, "seat='1',clock_uncertainty_ns", "seat='3',clock_uncertainty_ns")
    imports = "from p3_frame_helpers import logread\nfrom tracy_calls import select,clockfit\nimport sys\nfrom pathlib import Path\nsys.path.insert(0,str(Path(__file__).resolve().parents[2]))\nfrom 复核坐标版四席 import read\n\n"
    (HERE/'p3_target_helpers.py').write_text(imports+target,encoding='utf8')


def build():
    result = {}
    for name, digest in BASE.items():
        raw = (PREVIOUS / name).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == digest
        contents = raw.decode('utf-8')
        if name == 'Playtest.ps1':
            contents = change(contents, 'lua_mifa_target_tracy@$TargetChoiceProfileLevel"', 'lua_mifa_target_tracy@$TargetChoiceProfileLevel,lua_mifa_target_tracy_seat@3"')
        elif name == 'run_check.py':
            contents = change(contents, 'time.monotonic()-target_trace_finished>25', 'time.monotonic()-target_trace_finished>45')
            contents = change(contents, '            if not missing and driver_done:', '''            if not missing and driver_done and getattr(args, 'target_tracy', False):
                statuses = performance.process_codes()
                if set(map(str, statuses)) != set('1234') or any(code != 0 for code in statuses.values()):
                    time.sleep(0.3)
                    continue
            if not missing and driver_done:''')
        elif name == 'mifa_target_tracy_check.lua':
            contents = change(contents, 'local margin=','assert(arg.lua_mifa_target_tracy_seat==\'3\')\n    local margin=')
            contents = change(contents, 'seat=1','seat=3')
            contents = change(contents, 'p:get_id()==1', 'p:get_id()==3')
            contents = change(contents, 'owner:get_id()~=1', 'owner:get_id()~=3')
            contents = contents.replace('P1', 'P3')
        elif name == 'test_target.py':
            contents = contents.replace('P1', 'P3').replace('seat=1', 'seat=3')
            contents = change(contents, 'function()return 1 end', 'function()return 3 end')
            contents = change(contents, 'for seat=2,4 do', 'for _,seat in ipairs({1,2,4}) do')
            contents = change(contents, 'arg={lua_mifa_target_tracy=', "arg={lua_mifa_target_tracy_seat='3',lua_mifa_target_tracy=")
        elif name == 'capture_target.py':
            contents = contents.replace('P1', 'P3').replace("'p1.tracy'", "'p3.tracy'").replace("p=seats['1']", "p=seats['3']")
            contents = change(contents, 'seat=1', 'seat=3')
            contents = change(contents, "r['client']==r['seat']=='1'", "r['client']==r['seat']=='3'")
            contents = change(contents, "r['seat']==r['client']=='1'", "r['seat']==r['client']=='3'")
            contents = change(contents, "if r['stage']=='disable_return':disabled=True", "if r['stage']=='disable_return':disabled=(r['pcall_ok']=='1' and r['value']!='false')")
            contents = change(contents, "    selected={}", "    expected['maps/EntryMap/script/mifa_choice_view.lua']='"+J_CARD+"'\n    selected={}")
            contents = change(contents, "    p=seats['3'];pid=p['pid']", "    assert 'lua_mifa_target_tracy_seat@3' in opts and 'lua_mifa_target_tracy@5' in opts\n    p=seats['3'];pid=p['pid']")
        elif name == 'verify_target_tracy.py':
            contents = change(contents, "        if seat=='1':","        if seat=='3':")
            contents = change(contents, "and x['code_after_job_cleanup']==0", "and x['code_before_job_cleanup']==x['code_after_job_cleanup']==0")
            contents = change(contents, "    batch='r1.level'+level","    assert 'lua_mifa_target_tracy_seat@3' in opts\n    batch='r1.level'+level")
        contents = contents.replace('\r\n','\n').replace('\n','\r\n' if b'\r\n' in raw else '\n')
        (HERE / name).write_bytes(contents.encode('utf-8'))
        result[name] = hashlib.sha256((HERE / name).read_bytes()).hexdigest()
    (HERE/'源清单.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')


if __name__=='__main__':
    build()
    build_analysis()
