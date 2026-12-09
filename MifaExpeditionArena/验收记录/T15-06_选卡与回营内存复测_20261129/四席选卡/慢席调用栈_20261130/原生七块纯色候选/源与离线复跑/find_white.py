"""Inspect only this map's referenced icon IDs, using locally installed bytes and original package hashes."""
from pathlib import Path
import hashlib, importlib.util, json, re, struct, sys, zlib
from PIL import Image

work = Path(__file__).resolve().parent
project = next(parent for parent in work.parents if (parent / "header.project").is_file())
package = Path(sys.argv[1]) / "Package"
cache = package.parent / "LocalData/OfficialShopResource"
decoder_path = next((project / "验收记录").rglob("核对贴图文件和解压申请.py"))
spec = importlib.util.spec_from_file_location("texture_decoder", decoder_path)
decoder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(decoder)
ids = set(json.loads((project / "maps/EntryMap/cloudresdependence.json").read_text("utf-8-sig"))["editor_icon"]["items"])
all_small="--installed-stock" in sys.argv[2:]
mesh = (package / "Resources.mpkinfo").read_bytes()
version, count = struct.unpack_from("<II", mesh)
assert version == 1
off, offsets = 8, {}
for _ in range(count):
    size, = struct.unpack_from("<H", mesh, off)
    off += 2
    name = mesh[off:off+size].decode()
    off += size
    offsets[name.removeprefix("Package/")] = struct.unpack_from("<III", mesh, off)
    off += 12
refs = {}
active = None
entry = re.compile(rb'"([a-z_]+_ids)": \{|"([0-9]+)": \{"md5": "([a-f0-9]{32})", "guid_list": \["([a-z0-9-]{36})"\]\}')
last, pos, buf = 0, 0, b""
inflate = zlib.decompressobj()
with (package / "ExternalResource/shop/shop_index").open("rb") as reader:
    for part in iter(lambda: reader.read(65536), b""):
        buf += inflate.decompress(part)
        for m in entry.finditer(buf):
            if pos + m.end() <= last:
                continue
            last = pos + m.end()
            if m[1]:
                active = m[1]
            elif active == b"icon_ids" and (all_small or int(m[2]) in ids):
                refs[int(m[2])] = (m[3].decode(), m[4].decode())
        consumed = max(0, len(buf) - 500)
        pos += consumed
        buf = buf[consumed:]

base = json.loads((package / "patchlist_windows64_normal.txt").read_text("utf-8-sig"))["common"]
shop = json.loads((cache / "patchlist_windows64_normal.txt").read_text("utf-8-sig"))["common"]
patchdir = cache.parent / "Patch"
patch = json.loads((patchdir / "editor_patchlist_windows64_normal.txt").read_text("utf-8-sig"))["common"]
found, summary, examples = [], {}, {}
for icon, (dep_md5, guid) in sorted(refs.items()):
    file = f"{guid[:2]}/{guid}.6"
    local_path = cache / "OfficialShop.local" / file
    if all_small and not any(file in index and index[file][1]<=2200 for index in (patch,shop,base)):
        continue
    if file in patch and (patchdir/file).is_file():
        raw=(patchdir/file).read_bytes()
        expected=patch[file]
        storage="editor_patch"
    elif file in offsets and file in base:
        start, size, group = offsets[file]
        expected = base[file]
        for bundle in sorted(package.glob("Resources*.mpk")):
            with bundle.open("rb") as stream:
                stream.seek(start)
                raw = stream.read(size)
            if len(raw)==size and hashlib.md5(raw).hexdigest()==expected[0].lower():break
        else:raise ValueError(("no matching package bytes",file,start,size,group))
        storage = "base"
    elif local_path.is_file() and file in shop:
        raw = local_path.read_bytes()
        expected = shop[file]
        storage = "official_local"
    else:
        continue
    assert len(raw) == expected[1] and hashlib.md5(raw).hexdigest() == expected[0].lower(), (file, len(raw), expected)
    if len(raw) < 60:continue
    form = raw[5]
    matched, mips = True, []
    cursor = 40
    while cursor < len(raw):
        span,w,h,_,unpacked = struct.unpack_from("<IHHII", raw, cursor)
        assert span >= 20 and cursor+span <= len(raw)
        data=raw[cursor+16:cursor+span]
        cursor+=span
        if data.startswith(b"ZZZ4"):
            data=decoder.unpack_zzz4(data)
        elif data.startswith(b"NNNN"):
            data=data[4:]
        else:
            matched=False
            break
        if len(data) != unpacked: raise ValueError(icon)
        mips.append([w,h,unpacked])
        ext=None
        # Only all-white, all-opaque images whose decoder can be positively identified.
        if unpacked==w*h*4:
            ext=Image.frombytes("RGBA",(w,h),data).getextrema()
        elif unpacked==((w+3)//4)*((h+3)//4)*16 and form==0x14:
            ext=Image.frombytes("RGBA",(w,h),data,"bcn",3).getextrema()
        if icon in (999,107333):examples[str(icon)]={"guid":guid,"mip":[w,h,unpacked],"format":form,"channel_range":ext}
        if ext!=((255,255),)*4:
            matched=False
            break
    key=f"format_{form}_{storage}"
    summary[key]=summary.get(key,0)+1
    if matched and mips:
        found.append({"icon":icon,"guid":guid,"file":file,"location":storage,"mips":mips,"format":form,"md5":expected[0],"sha256":hashlib.sha256(raw).hexdigest(),"rgba":[255]*4})
out={"map_references":len(ids),"mapped_single_guid_icons":len(refs),"locally_verified_textures":summary,"white_opaque":found,"examples":examples}
print(json.dumps(out,ensure_ascii=False))
