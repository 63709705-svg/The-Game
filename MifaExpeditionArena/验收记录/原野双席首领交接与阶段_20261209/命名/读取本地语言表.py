"""只读 UnityFS 语言资源。输入须为已获准使用的标准未加密本地文件。"""
import io
from pathlib import Path
import struct


def cstring(stream):
    data = bytearray()
    while True:
        byte = stream.read(1)
        if byte == b"\0":
            return data.decode("utf-8")
        if not byte:
            raise ValueError("名称缺少终止符")
        data += byte


def number(stream, fmt):
    return struct.unpack(fmt, stream.read(struct.calcsize(fmt)))


def unpack_block(data, size, kind):
    if kind == 0:
        assert len(data) == size
        return data
    if kind not in (2,3):
        raise ValueError("只接受未压缩或普通 LZ4 数据")
    result = bytearray()
    ptr = 0

    def length(v):
        nonlocal ptr
        if v == 15:
            while True:
                part = data[ptr]
                ptr += 1
                v += part
                if part != 255:
                    break
        return v

    while ptr < len(data):
        token = data[ptr]
        ptr += 1
        count = length(token >> 4)
        result.extend(data[ptr:ptr+count])
        ptr += count
        if ptr == len(data):
            break
        offset = int.from_bytes(data[ptr:ptr+2], "little")
        ptr += 2
        if not 0 < offset <= len(result):
            raise ValueError("无效的 LZ4 偏移")
        match = length(token & 15) + 4
        for _ in range(match):
            result.append(result[-offset])
        if len(result) > size:
            raise ValueError("LZ4 解压大小不符")
    assert len(result) == size
    return bytes(result)


def asset_files(path):
    with path.open("rb") as stream:
        assert cstring(stream) == "UnityFS"
        version, = number(stream, ">I")
        assert version == 8
        cstring(stream)
        cstring(stream)
        size, compressed, expanded, flags = number(stream, ">QIII")
        assert size == path.stat().st_size and not flags & ~0x2ff
        stream.seek((-stream.tell()) % 16, 1)
        data_start = stream.tell()
        if flags & 0x80:
            stream.seek(size-compressed)
        info = io.BytesIO(unpack_block(stream.read(compressed), expanded, flags & 0x3f))
        info.seek(16)
        count, = number(info, ">I")
        blocks = [number(info, ">IIH") for _ in range(count)]
        count, = number(info, ">I")
        directory = []
        for _ in range(count):
            off, length, _flags = number(info, ">QQI")
            directory.append((off, length, cstring(info)))
        if flags & 0x80:
            stream.seek(data_start)
        if flags & 0x200:
            stream.seek((-stream.tell()) % 16, 1)
        block_data = bytearray()
        for expanded, compressed, kind in blocks:
            if kind & ~0x3f:
                raise ValueError("只接受标准明文资源块")
            block_data.extend(unpack_block(stream.read(compressed), expanded, kind))
        return {name:bytes(block_data[off:off+length]) for off,length,name in directory}


def table_rows(buf, locale):
    label = ("Localization_Strings_" + locale).encode()
    pos = buf.index(struct.pack("<I", len(label)) + label)
    stream = io.BytesIO(buf)
    stream.seek(pos)

    def text():
        n, = number(stream, "<I")
        raw = stream.read(n)
        assert len(raw) == n and n < 1_000_000
        stream.seek((-stream.tell()) % 4, 1)
        return raw.decode("utf-8")

    def references():
        n, = number(stream, "<I")
        assert n < 100
        stream.seek(8 * n, 1)

    assert text() == label.decode() and text() == locale
    resource = number(stream, "<iq")
    references()
    count, = number(stream, "<I")
    assert 0 < count < 20000
    rows = {}
    for _ in range(count):
        key, = number(stream, "<q")
        assert key not in rows and key > 0
        rows[key] = text()
        references()
    return resource, rows


def shared_keys(buf):
    name = b"Localization_Strings Shared Data"
    stream = io.BytesIO(buf)
    stream.seek(buf.index(struct.pack("<I", len(name)) + name))

    def read_string():
        length, = number(stream, "<I")
        value = stream.read(length).decode("utf-8")
        stream.seek((-stream.tell()) % 4, 1)
        return value

    assert read_string() == name.decode() and read_string() == "Localization_Strings"
    guid = read_string()
    count, = number(stream, "<I")
    keys = {}
    for _ in range(count):
        id, = number(stream, "<q")
        assert id not in keys
        keys[id] = read_string()
        metadata, = number(stream, "<I")
        assert metadata < 100
        stream.seek(8 * metadata, 1)
    return guid, keys
