"""Known negative process. Produces only success and a count for the fixture controller."""
import ctypes as c
import json
import os
from pathlib import Path
import time
work=Path.cwd()
assert work.name.startswith('mifa_va_self_') and os.environ['MIFA_VA_SELF']==work.name
(work/'negative-ready').touch()
deadline=time.monotonic()+12
while not (work/'run-fixture').is_file() and time.monotonic()<deadline:time.sleep(.003)
assert (work/'run-fixture').is_file()
k=c.windll.kernel32
k.VirtualAlloc.restype=c.c_void_p
for _ in range(4):
    p=k.VirtualAlloc(None,7*1048576,0x3000,4)
    assert p and k.VirtualFree(c.c_void_p(p),0,0x8000)
(work/'negative-done.json').write_text(json.dumps(dict(completed=True,operations=8)),encoding='utf8')
