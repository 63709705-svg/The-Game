"""Read/write Y3 scene sections without reserializing untouched sections."""
import ctypes as ct
import ctypes.util
import os
from pathlib import Path
import struct
import sys

try:
    import msgpack
except ImportError:
    # Local asset-workspace Python dependency. A separate Python can use pip install msgpack.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "官方美术资源" / "_deps"))
    import msgpack

candidates = [os.environ.get("ZSTD_DLL"), ctypes.util.find_library("zstd"),
              "libzstd.dll", str(Path(os.environ.get("ProgramFiles", "C:/Program Files"))
                                 / "Git/mingw64/bin/libzstd.dll")]
for candidate in filter(None, candidates):
    try:
        zstd = ct.CDLL(candidate)
        break
    except OSError:
        pass
else:
    raise RuntimeError("Install libzstd or set ZSTD_DLL to its library path.")

ptr, size = ct.c_void_p, ct.c_size_t
for name, args, result in [
    ("ZSTD_getFrameContentSize", [ptr, size], ct.c_uint64),
    ("ZSTD_decompress", [ptr, size, ptr, size], size),
    ("ZSTD_compressBound", [size], size),
    ("ZSTD_compress", [ptr, size, ptr, size, ct.c_int], size),
    ("ZSTD_isError", [size], ct.c_uint),
]:
    fn = getattr(zstd, name)
    fn.argtypes, fn.restype = args, result


def decompress(blob):
    if not blob.startswith(b"\x28\xb5\x2f\xfd"):
        return blob
    length = zstd.ZSTD_getFrameContentSize(blob, len(blob))
    if length > 200_000_000:
        raise ValueError("Invalid scene section size")
    target = ct.create_string_buffer(length)
    actual = zstd.ZSTD_decompress(target, length, blob, len(blob))
    if actual != length:
        raise ValueError("Invalid compressed scene section")
    return target.raw


def compressed(blob):
    maximum = zstd.ZSTD_compressBound(len(blob))
    target = ct.create_string_buffer(maximum)
    length = zstd.ZSTD_compress(target, maximum, blob, len(blob), 5)
    if zstd.ZSTD_isError(length):
        raise ValueError("Scene compression failed")
    return target.raw[:length]


def read_object(section):
    return msgpack.unpackb(decompress(section[0]), raw=False, strict_map_key=False)


def object_section(value):
    return [compressed(msgpack.packb(value, use_bin_type=True))]


def sections(data):
    count = int.from_bytes(data[46:48], "big")
    offset = 48 + 6 * count
    result = {}
    if int.from_bytes(data[18:22], "big") != len(data) - 46:
        raise ValueError("Invalid GMP header size")
    for key, field in struct.iter_unpack(">HI", data[48:offset]):
        length = field & 0x7fffffff
        blobs = [data[offset:offset+length]]
        offset += length
        if field >> 31:
            secondary, = struct.unpack_from(">I", data, offset)
            offset += 4
            blobs.append(data[offset:offset+secondary])
            offset += secondary
        if key in result:
            raise ValueError("Repeated GMP section")
        result[key] = blobs
    if offset != len(data):
        raise ValueError("GMP section sizes do not match file")
    return result


def pack_scene(header, content):
    index = bytearray(struct.pack(">H", len(content)))
    body = bytearray()
    for key, blobs in content.items():
        index.extend(struct.pack(">HI", key, len(blobs[0]) | ((len(blobs)-1) << 31)))
        body.extend(blobs[0])
        if len(blobs) == 2:
            body.extend(struct.pack(">I", len(blobs[1])))
            body.extend(blobs[1])
    result = bytearray(header[:46])
    result[18:22] = struct.pack(">I", len(index) + len(body))
    return bytes(result + index + body)

