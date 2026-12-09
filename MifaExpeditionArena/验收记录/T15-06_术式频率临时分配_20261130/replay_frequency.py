"""Replay the original battle log and the before/after Lua modules with Y3's Lua 5.4."""
import argparse
import ctypes
import hashlib
import json
import os
import re
from pathlib import Path


def read_nine(path):
    rounds = [{} for _ in range(9)]
    pattern = re.compile(r'\b(\w+)=([^\s]+)')
    events = {'ACCOUNT_DEPART', 'ATTUNE_APPLIED', 'CHOICE_APPLIED', 'AREA_CAST', 'DAMAGE_APPLIED',
              'TRAINING_LOCK', 'UNIT_DIED', 'AREA_END'}
    for line in path.open(encoding='utf-8', errors='strict'):
        if '[MIFA]' not in line:
            continue
        marker = re.search(r'\bevent=(\w+)', line)
        if not marker or marker[1] not in events:
            continue
        d = dict(pattern.findall(line))
        n = int(d['round'])
        if not 1 <= n <= len(rounds):
            continue
        r = rounds[n - 1]
        tick = int(d['tick'])
        event = d['event']
        if event == 'ACCOUNT_DEPART':
            r['rank'] = int(d['rank'])
        elif event == 'ATTUNE_APPLIED':
            r.setdefault('change', []).append([tick, d['element'], d['spell'], int(d['node'])])
        elif event == 'CHOICE_APPLIED' and not d['option'].startswith('EL_'):
            r.setdefault('change', []).append([tick, d['option'], int(d['rank'])])
        elif event == 'AREA_CAST':
            assert d['spell'] == 'SP_013'
            r.setdefault('cast', []).append([tick, int(d['id']), int(d['level']), float(d['damage']),
                                             float(d['radius']), d['element1'], d['element2']])
        elif event == 'DAMAGE_APPLIED' and d.get('spell') == 'SP_013' and d['kind'] == 'spell':
            m = re.fullmatch(r'r(\d+)\.a(\d+)\.p(\d+)\.t(\d+)', d['key'])
            assert m and int(m[1]) == n and int(m[4]) == int(d['target']) and d['relation'] in ('enemy', 'objective')
            r.setdefault('hit', []).append([tick, int(m[2]), int(m[3]), int(m[4]), float(d['before']),
                                            float(d['after']), float(d['actual']), float(d['amount'])])
        elif event == 'AREA_END':
            r.setdefault('ended', []).append([int(d['id']), int(d['hits']), int(d['pulses'])])
        elif event == 'UNIT_DIED' and d['team'] == 'hero':
            assert d['kind'] == 'ranged' and n == 4
            r['dead'] = tick
        elif event == 'TRAINING_LOCK':
            r['stop'] = tick
    return rounds


def literal(value):
    if isinstance(value, dict):
        return '{' + ','.join(k + '=' + literal(v) for k, v in value.items()) + '}'
    if isinstance(value, list):
        return '{' + ','.join(map(literal, value)) + '}'
    return json.dumps(value, ensure_ascii=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dll', type=Path)
    parser.add_argument('log', type=Path)
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    project = here.parents[1]
    log = args.log.resolve()
    dll = args.dll.resolve()
    os.chdir(project)
    nine = read_nine(log)
    lua = ctypes.CDLL(str(dll))
    pointer = ctypes.c_void_p
    lua.luaL_newstate.restype = pointer
    lua.luaL_openlibs.argtypes = [pointer]
    lua.luaL_loadbufferx.argtypes = [pointer, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_char_p]
    lua.lua_pcallk.argtypes = [pointer, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_longlong, pointer]
    lua.lua_tolstring.argtypes = [pointer, ctypes.c_int, pointer]
    lua.lua_tolstring.restype = ctypes.c_char_p
    lua.lua_setglobal.argtypes = [pointer, ctypes.c_char_p]
    lua.lua_close.argtypes = [pointer]
    state = lua.luaL_newstate()
    lua.luaL_openlibs(state)

    def evaluate(data, name, output=None):
        status = lua.luaL_loadbufferx(state, data, len(data), name.encode(), None)
        status = status or lua.lua_pcallk(state, 0, int(output is not None), 0, 0, None)
        if status:
            raise RuntimeError(lua.lua_tolstring(state, -1, None).decode())
        if output:
            lua.lua_setglobal(state, output.encode())

    try:
        evaluate(b"""function require(n)
            if package.loaded[n] then return package.loaded[n] end
            local file=n:gsub('%.','/')
            local value=assert(loadfile('maps/EntryMap/script/'..file..'.lua'))()
            package.loaded[n]=value
            return value
        end""", 'project_loader')
        evaluate(('return ' + literal(nine)).encode(), 'nine_locked_rounds', 'nine')
        evaluate((here/'修改前/mifa_spell_build.lua').read_bytes(), 'old_build', 'OldBuild')
        evaluate(b'package.loaded.mifa_spell_build=OldBuild', 'old_binding')
        evaluate((here/'修改前/mifa_combat.lua').read_bytes(), 'old_combat', 'OldCombat')
        evaluate(b'package.loaded.mifa_spell_build=nil', 'new_binding')
        evaluate((here/'verify_frequency.lua').read_bytes(), 'comparison', 'run_comparison')
        evaluate(b'local ok,x=xpcall(run_comparison,debug.traceback);assert(ok,x);return x', 'regression', '')
        report = lua.lua_tolstring(state, -1, None).decode()
        sources = [log, dll, here/'修改前/mifa_combat.lua', here/'修改前/mifa_spell_build.lua',
                   project/'maps/EntryMap/script/mifa_combat.lua', project/'maps/EntryMap/script/mifa_spell_build.lua',
                   here/'verify_frequency.lua', Path(__file__).resolve()]
        hashes = {str(p.relative_to(project) if p.is_relative_to(project) else p):hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in sources}
        (here/'输入SHA256.json').write_text(json.dumps(hashes, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
        (here/'逐拍与分配实测.txt').write_text(report+'\n', encoding='utf-8')
        print(report)
    finally:
        lua.lua_close(state)


if __name__ == '__main__':
    main()
