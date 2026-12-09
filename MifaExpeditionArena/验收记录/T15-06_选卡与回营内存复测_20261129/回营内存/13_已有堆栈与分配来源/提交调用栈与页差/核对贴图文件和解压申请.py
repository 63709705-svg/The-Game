"""Compare bundled model/material GUIDs and on-disk mip lengths with actual native IO allocation sizes."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import struct
import uuid

OUT=Path(__file__).resolve().parent
PROJECT=next(p for p in OUT.parents if (p/'header.project').is_file())


def unpack_zzz4(payload):
    assert payload[:4]==b'ZZZ4'
    size,=struct.unpack_from('<I',payload,4)
    assert 0<size<16*1024*1024
    data=payload[8:]
    output=bytearray()
    pos=0
    def length(n,pos):
        if n==15:
            while True:
                inc=data[pos];pos+=1;n+=inc
                if inc!=255:break
        return n,pos
    while pos<len(data):
        token=data[pos];pos+=1
        n,pos=length(token>>4,pos)
        output.extend(data[pos:pos+n]);pos+=n
        if pos==len(data):break
        distance,=struct.unpack_from('<H',data,pos);pos+=2
        match,pos=length(token&15,pos)
        assert 0<distance<=len(output) and len(output)+match+4<=size
        for _ in range(match+4):output.append(output[-distance])
    assert pos==len(data) and len(output)==size
    return bytes(output)


def mip_headers(p):
    data=p.read_bytes()
    n,=struct.unpack_from('<I',data,32)
    assert n==len(data)-32
    off=40;rows=[]
    while off<len(data):
        span,w,h,_,raw=struct.unpack_from('<IHHII',data,off)
        chunk=data[off+16:off+span]
        assert span>=20 and off+span<=len(data) and w==h
        if chunk[:4]==b'ZZZ4':
            decoded=unpack_zzz4(chunk)
        elif chunk[:4]==b'NNNN':
            decoded=chunk[4:]
        else:raise ValueError(chunk[:4])
        assert len(decoded)==raw
        rows.append(dict(width=w,height=h,file_offset=off,record_B=span,encoding=chunk[:4].decode(),
                         decoded_B=raw,decoded_sha256=hashlib.sha256(decoded).hexdigest()))
        off+=span
    assert off==len(data)
    return rows


def main(directory):
    package=PROJECT/'playtest_assets'/'en_005'
    manifest=json.loads((package/'manifest.json').read_text(encoding='utf8'))
    candidates={}
    deps=[]
    guids={}
    for name,(md5,expected) in manifest['files'].items():
        p=package/name
        if not re.fullmatch(r'[0-9a-f-]{36}(\.6)?',p.name):continue
        content=p.read_bytes()
        assert len(content)==expected and hashlib.md5(content).hexdigest()==md5
        key=uuid.UUID(p.name[:36])
        guids[key]=name
    for key,name in guids.items():
        p=package/name
        if p.suffix=='.6':
            candidates[name]=dict(file_B=p.stat().st_size,mips=mip_headers(p))
            continue
        packed=p.read_bytes()
        raw=unpack_zzz4(packed) if packed.startswith(b'ZZZ4') else packed
        for other,dest in guids.items():
            patterns=[('text',str(other).encode()),('plain_hex',other.hex.encode()),
                      ('uuid_network',other.bytes),('guid_win',other.bytes_le)]
            for form,needle in patterns:
                for match in re.finditer(re.escape(needle),raw):
                    offset=match.start()
                    deps.append(dict(source=name,target=dest,encoding=form,offset=offset,
                        material_base_map=raw[max(0,offset-9):offset]==b'tBaseMap='))
    with (directory/'纹理读取逐笔申请.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    streams=[]
    for i,row in enumerate(rows):
        if row['kind']!='shared_texture2d_and_repository' or int(row['size_B'])<30000:continue
        following=[r for r in rows[i+1:] if r['tid']==row['tid'] and
                   0 <= int(r['qpc'])-int(row['qpc']) < 4000 and r['kind']=='texture_slice_and_lz4']
        # Model-mip bursts are sub-millisecond. Stop merging if the same thread starts another packed-file read.
        next_read=next((int(r['qpc']) for r in rows[i+1:] if r['tid']==row['tid'] and
                       r['kind']=='shared_texture2d_and_repository' and int(r['size_B'])>=30000),None)
        seq=[int(r['size_B']) for r in following if next_read is None or int(r['qpc'])<next_read]
        matches=[name for name,asset in candidates.items() if [m['decoded_B']+46 for m in asset['mips'] if m['encoding']=='ZZZ4']==seq]
        streams.append(dict(qpc=int(row['qpc']),tid=int(row['tid']),repo_B=int(row['size_B']),lz4_B=seq,
                            matches_all_mips=matches, matches_mips_and_file_minus_56=[n for n in matches if candidates[n]['file_B']-56==int(row['size_B'])]))
    (directory/'喷兽贴图文件与实际纹理分配.json').write_text(json.dumps(dict(package_manifest='playtest_assets/en_005/manifest.json',
        guid_refs=deps, files=candidates, native_reads=streams),ensure_ascii=False,indent=2)+'\n','utf8')
    print('references',len(deps),'packed sequences',streams)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('directory',type=Path)
    main(parser.parse_args().directory)
