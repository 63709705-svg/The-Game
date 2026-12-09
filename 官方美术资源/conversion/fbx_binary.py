"""FBX 7400 node editor: retain raw property bytes including compressed arrays."""
import struct,zlib,io
from pathlib import Path

class Node:
    def __init__(self,name,props=(),children=(),scope=False):
        self.name=name;self.props=list(props);self.children=list(children);self.scope=scope
    def child(self,name):return next(n for n in self.children if n.name==name)

def value(p):
    t=p[:1]
    if t==b'S':return p[5:]
    if t==b'L':return struct.unpack('<q',p[1:])[0]
    if t==b'I':return struct.unpack('<i',p[1:])[0]
    raise ValueError(t)

def integer(v,kind=b'L'):return kind+struct.pack('<q' if kind==b'L' else '<i',v)
def string(v):return b'S'+struct.pack('<I',len(v))+v
def ints(values):
    data=values.astype('<i4').tobytes();compressed=zlib.compress(data)
    return b'i'+struct.pack('<III',len(values),1,len(compressed))+compressed

def read(path):
    f=io.BytesIO(Path(path).read_bytes());header=f.read(27)
    assert header[:23]==b'Kaydara FBX Binary  \x00\x1a\x00'
    assert struct.unpack('<I',header[23:])[0]==7400
    def node():
        end,count,plen,nlen=struct.unpack('<IIIB',f.read(13))
        if not end:return None
        name=f.read(nlen);data=f.read(plen);props=[];pos=0
        for _ in range(count):
            start=pos;t=data[pos:pos+1];pos+=1
            if t in (b'S',b'R'):pos+=4+struct.unpack_from('<I',data,pos)[0]
            elif t in (b'b',b'c',b'i',b'l',b'f',b'd'):pos+=12+struct.unpack_from('<I',data,pos+8)[0]
            else:pos+={b'Y':2,b'C':1,b'I':4,b'F':4,b'D':8,b'L':8,b'Z':1,b'B':1}[t]
            props.append(data[start:pos])
        assert pos==plen
        children=[];scope=f.tell()<end
        if scope:
            while f.tell()<end-13:children.append(node())
            assert f.read(13)==bytes(13)
        assert f.tell()==end
        return Node(name,props,children,scope)
    roots=[]
    while True:
        n=node()
        if n is None:break
        roots.append(n)
    footer=f.read();return header,roots,footer

def write(path,header,roots,footer):
    with Path(path).open('wb') as f:
        f.write(header)
        def emit(n):
            start=f.tell();f.write(bytes(13));f.write(n.name)
            for p in n.props:f.write(p)
            for c in n.children:emit(c)
            if n.scope or n.children:f.write(bytes(13))
            end=f.tell();f.seek(start);f.write(struct.pack('<IIIB',end,len(n.props),sum(map(len,n.props)),len(n.name)));f.seek(end)
        for n in roots:emit(n)
        f.write(bytes(13))
        # Preserve the SDK timestamp signature and align the file as its writer does.
        assert footer[-140:-136]==struct.pack('<I',7400)
        f.write(footer[:-140]);f.write(bytes(-(f.tell()+140)%16));f.write(footer[-140:])
