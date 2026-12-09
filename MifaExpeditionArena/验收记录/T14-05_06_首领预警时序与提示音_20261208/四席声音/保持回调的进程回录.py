"""Keep the native asynchronous activation callback alive until this recorder process exits."""
from pathlib import Path
HERE=Path(__file__).resolve().parent
base=HERE.parents[2]/'验收记录/T15_首局选卡与回营复查_20261203/停声实参/台架/进程回录含包时钟.py'
source=base.read_text(encoding='utf-8')
needle='    call(op, 2, [])\n    return interface'
assert source.count(needle)==1
source=source.replace(needle,'''    # Release/QueryInterface may arrive after ActivateCompleted wakes the recording thread.
    # Retain every Python callback, vtable and object address handed to COM.
    _activation_lifetimes.append((query, ref, finished, table, owner, op))
    call(op, 2, [])
    return interface''')
begin='    started = time.perf_counter()'
source=source.replace(begin,begin+'\n    wav.with_suffix(".ready").write_text(str(started), encoding="ascii")')
exec(compile(source,str(base),'exec'),{'__name__':'__main__','_activation_lifetimes':[]})
