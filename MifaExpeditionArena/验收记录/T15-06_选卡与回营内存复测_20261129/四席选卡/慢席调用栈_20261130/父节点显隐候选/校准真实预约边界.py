"""Check the filtered metadata sampler against this script's own short-lived child."""
import ctypes as C
from ctypes import wintypes as W
import json
import mmap
from pathlib import Path
import statistics
import struct
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from choice_texture_reservation import reservation


MiB=1<<20
kernel=C.WinDLL('kernel32',use_last_error=True)
def win(name,result,*params):
    fn=getattr(kernel,name);fn.argtypes=params;fn.restype=result;return fn


def child():
    alloc=win('VirtualAlloc',C.c_void_p,C.c_void_p,C.c_size_t,W.DWORD,W.DWORD)
    free=win('VirtualFree',W.BOOL,C.c_void_p,C.c_size_t,W.DWORD)
    protect=win('VirtualProtect',W.BOOL,C.c_void_p,C.c_size_t,W.DWORD,C.POINTER(W.DWORD))
    private=alloc(None,0xfd0000,0x2000,4)
    assert private and alloc(private+MiB,6*MiB,0x1000,4)==private+MiB
    previous=W.DWORD()
    assert protect(private+3*MiB,4096,2,C.byref(previous)) and previous.value==4
    # A pagefile-backed mapping exercises MEM_MAPPED, independently of the private reservation.
    with mmap.mmap(-1,32*MiB) as mapping:
        mapped=C.addressof(C.c_ubyte.from_buffer(mapping))
        pair=alloc(None,8*MiB,0x2000,4)
        assert pair and free(pair,0,0x8000)
        assert alloc(pair,4*MiB,0x2000,4)==pair and alloc(pair+4*MiB,4*MiB,0x2000,4)==pair+4*MiB
        # This private pipe communicates addresses of self-allocated test fixtures only.
        sys.stdout.buffer.write(struct.pack('<QQQ',private,mapped,pair));sys.stdout.buffer.flush()
        sys.stdin.buffer.read(1)


def context(start,length,remaining,fill=0):
    raw=bytearray(1232)
    raw[120]=fill
    struct.pack_into('<Q',raw,128,remaining)
    struct.pack_into('<QQ',raw,176,start+length-remaining,length)
    return raw


def calibrate():
    open_process=win('OpenProcess',W.HANDLE,W.DWORD,W.BOOL,W.DWORD)
    close=win('CloseHandle',W.BOOL,W.HANDLE)
    pc=0x120
    output={}
    with subprocess.Popen([sys.executable,'-B',__file__,'child'],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
        try:
            private,mapped,pair=struct.unpack('<QQQ',proc.stdout.read(24))
            process=open_process(0x400,False,proc.pid)
            assert process
            try:
                fixtures=[
                    ('private_15_8125',private+2*MiB,4*MiB,3*MiB,0,0xfd0000),
                    ('mapped_32',mapped+0x50,8*MiB,6*MiB,80,32*MiB),
                    ('buffer_ends_on_reservation_boundary',mapped+24*MiB,8*MiB,4*MiB,0,32*MiB)]
                for name,start,size,left,offset,capacity in fixtures:
                    ctx=context(start,size,left)
                    samples=[reservation(process,ctx,pc,ctx,pc,pc) for _ in range(15)]
                    assert all(s['status']=='verified_at_query_time' and s['reservation_bytes']==capacity
                               and s['current_page_offset']==offset for s in samples)
                    assert samples[0]['segments'][0]['type']==('MEM_PRIVATE' if name.startswith('private') else 'MEM_MAPPED')
                    if name.startswith('private'):
                        assert samples[0]['committed_bytes']==6*MiB
                        assert {r['protect'] for r in samples[0]['segments']}=={0,2,4}
                    elapsed=[s['query_ms'] for s in samples]
                    output[name]={'example':samples[0],'repeat':len(samples),'min_ms':min(elapsed),
                                  'median_ms':statistics.median(elapsed),'max_ms':max(elapsed)}
                cross=context(pair+MiB,4*MiB,2*MiB)
                c=reservation(process,cross,pc,cross,pc,pc)
                assert c['status']=='span_crosses_reservations' and c['query_calls']==3 and 'reservation_bytes' not in c
                output['cross_reservation']=c
                last=context(mapped+24*MiB,8*MiB,0)
                end=reservation(process,last,pc,last,pc,pc)
                assert end['status']=='destination_is_one_past_buffer' and end['query_calls']==0
                output['one_past_end']=end
                original=context(mapped,8*MiB,7*MiB)
                for wrong in [(original,pc+1,pc),(original,pc,None),(context(mapped,2*MiB,MiB),pc,pc),
                              (context(mapped,8*MiB,9*MiB),pc,pc),(context(mapped,8*MiB,7*MiB,1),pc,pc)]:
                    assert reservation(process,wrong[0],wrong[1],None,None,wrong[2]) is None
                output['predicate_rejections_without_query']=5
                different=reservation(process,original,pc,context(mapped+4096,8*MiB,6*MiB),pc,pc)
                assert different['status']=='sampled_spans_differ' and different['query_calls']==0
                output['different_sampled_fills']=different
                denied=reservation(None,original,pc,original,pc,pc)
                assert denied['status']=='query_failed' and denied['winerror']==6
                output['invalid_handle']=denied
            finally:
                close(process)
        finally:
            proc.stdin.write(b'q');proc.stdin.flush()
            proc.wait(timeout=5)
    output['child_exit']=proc.returncode
    out=Path(__file__).with_name('自有进程纹理预约边界校准.json')
    out.write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    for k in list(output)[:3]:
        print(k,output[k]['repeat'],output[k]['min_ms'],output[k]['median_ms'],output[k]['max_ms'])


if __name__=='__main__':
    if sys.argv[1:]==['child']:child()
    else:calibrate()
