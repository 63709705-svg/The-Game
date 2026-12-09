"""Preflight the CH_001 source delivery or inspect the current native reference, without launching Y3."""
import argparse
import hashlib
import json
import math
import re
import struct
from pathlib import Path

from verify_unit_art import inventory

ROOT = Path(__file__).resolve().parents[2]
DELIVERY = ROOT / "美术交付/CH_001_闻烛"
SLOTS = ("待机", "移动", "施法", "死亡")
ATTACHMENTS = ("释放", "身体", "头顶")
TICKS_PER_SECOND = 46186158000


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def child_file(root, name):
    """Resolve a delivered file inside the package, with Windows paths interpreted locally."""
    path = (root / name).resolve()
    if Path(name).is_absolute() or not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f"包内找不到文件 {name}")
    return path


def inspect_fbx(path):
    """Read scalar metadata only. Seek past geometry, keys and embedded payloads of FBX 7.x."""
    def read(stream, count):
        data = stream.read(count)
        if len(data) != count:
            raise ValueError("FBX 提前结束")
        return data

    def unpack(stream, fmt):
        return struct.unpack(fmt, read(stream, struct.calcsize(fmt)))

    def property_value(stream):
        kind = read(stream, 1)
        scalars = {b"Y": "<h", b"C": "<?", b"B": "<B", b"I": "<i", b"F": "<f", b"D": "<d", b"L": "<q"}
        if kind in scalars:
            return unpack(stream, scalars[kind])[0]
        if kind == b"S":
            size, = unpack(stream, "<I")
            return read(stream, size).decode("utf-8", "replace").split("\x00\x01")[0]
        if kind == b"R":
            size, = unpack(stream, "<I")
            stream.seek(size, 1)
            return size
        if kind in (b"b", b"c", b"i", b"l", b"f", b"d"):
            count, _, size = unpack(stream, "<III")
            stream.seek(size, 1)
            return count
        raise ValueError(f"未知 FBX 属性 {kind!r}")

    objects, connections, settings = {}, [], {}
    file_size = path.stat().st_size
    with path.open("rb") as stream:
        if read(stream, 23) != b"Kaydara FBX Binary  \x00\x1a\x00":
            raise ValueError("此文件需 DCC 人工检查，自动检查支持二进制 FBX 7.x")
        version, = unpack(stream, "<I")
        if not 7000 <= version < 8000:
            raise ValueError(f"需人工检查的 FBX 版本 {version}")
        fmt = "<QQQB" if version >= 7500 else "<IIIB"

        def walk(parent=(), owner=None, limit=file_size):
            while stream.tell() + struct.calcsize(fmt) <= limit:
                end, count, prop_bytes, size = unpack(stream, fmt)
                if end == 0:
                    return
                name = read(stream, size).decode("ascii", "replace")
                prop_end = stream.tell() + prop_bytes
                if not prop_end <= end <= limit:
                    raise ValueError("FBX 节点边界错误")
                current = owner
                relevant = (parent == ("Objects",) or (parent == ("Connections",) and name == "C")
                            or (name == "P" and parent[-1:] == ("Properties70",))
                            or (owner and name in ("RelativeFilename", "RelativeFileName", "Content", "Vertices", "KeyTime", "Indexes")))
                props = [property_value(stream) for _ in range(count)] if relevant else []
                if relevant and stream.tell() != prop_end:
                    raise ValueError("FBX 属性长度错误")
                stream.seek(prop_end)
                if parent == ("Objects",) and len(props) >= 3:
                    current = objects[props[0]] = dict(kind=name, name=props[1], subtype=props[2], fields={})
                elif name == "C" and parent == ("Connections",):
                    connections.append(props)
                elif name == "P" and len(props) >= 5:
                    if parent == ("GlobalSettings", "Properties70"):
                        settings[props[0]] = props[4]
                    elif owner:
                        owner["fields"][props[0]] = props[4]
                elif relevant and owner and props:
                    owner["fields"][name] = props[0]
                if parent or name in ("Objects", "Connections", "GlobalSettings"):
                    walk((*parent, name), current, end)
                stream.seek(end)
        walk()

    children = {}
    for link in connections:
        if len(link) >= 3:
            children.setdefault(link[2], set()).add(link[1])

    def descendants(ident):
        seen, todo = set(), [ident]
        while todo:
            for child in children.get(todo.pop(), ()):
                if child not in seen:
                    seen.add(child)
                    todo.append(child)
        return [objects[key] for key in seen if key in objects]

    clips, media, meshes, bones, nodes, materials = {}, [], [], [], [], []
    for key, obj in objects.items():
        kind, name, fields = obj["kind"], obj["name"], obj["fields"]
        if kind == "Geometry" and obj["subtype"] == "Mesh" and fields.get("Vertices", 0) > 0:
            parts = descendants(key)
            meshes.append(dict(name=name, skinned=any(
                p["kind"] == "Deformer" and p["subtype"] == "Cluster" and p["fields"].get("Indexes", 0) > 0 for p in parts)))
        elif kind == "Model":
            nodes.append(name)
            if obj["subtype"] in ("LimbNode", "Root"):
                bones.append(name)
        elif kind == "AnimationStack":
            if name in clips:
                raise ValueError(f"同一文件内动作重名 {name}")
            start, stop = fields.get("LocalStart", 0), fields.get("LocalStop", 0)
            clips[name] = dict(seconds=(stop-start)/TICKS_PER_SECOND, keyed=any(
                p["kind"] == "AnimationCurve" and p["fields"].get("KeyTime", 0) > 0 for p in descendants(key)))
        elif kind == "Video":
            media.append(dict(name=name, file=fields.get("RelativeFilename") or fields.get("RelativeFileName"),
                              embedded=bool(fields.get("Content"))))
        elif kind == "Material":
            materials.append(name)
    return dict(version=version, meshes=meshes, bones=bones, nodes=nodes, materials=materials,
                clips=clips, textures=media, unit_cm=settings.get("UnitScaleFactor"),
                up_axis=settings.get("UpAxis"), front_axis=settings.get("FrontAxis"))


def check_delivery(root):
    issues, inspected = [], {}
    root = root.resolve()
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() == ".fbx":
            name = path.relative_to(root).as_posix()
            try:
                child_file(root, name)
                inspected[name] = inspect_fbx(path)
                for tex in inspected[name]["textures"]:
                    if not tex["embedded"]:
                        if not tex["file"]:
                            issues.append(f"{name} 的贴图 {tex['name']} 没有包内路径或嵌入内容")
                        else:
                            child_file(root, path.parent.relative_to(root) / tex["file"])
            except (OSError, ValueError, struct.error) as exc:
                issues.append(f"{name}：{exc}")
    metadata = root / "交付参数.json"
    if not inspected:
        issues.append("未找到可自动检查的模型。其他格式可按原交付单人工检查。")
    if not metadata.is_file():
        issues.append("交付参数待核对。可沿用交付清单或随包说明；自动匹配可使用交付参数.json。")
        return dict(ready=False, files=inspected, issues=issues)
    try:
        data = json.loads(metadata.read_text("utf-8-sig"))
        if data["内容ID"] != "CH_001" or not str(data["版本"]).strip():
            raise ValueError("内容 ID 或版本缺失")
        model = inspected[data["模型"]]
        if not model["bones"] or not any(m["skinned"] for m in model["meshes"]):
            issues.append("模型缺少可定位的骨骼或蒙皮权重")
        if not model["materials"]:
            issues.append("模型无材质")
        for name in model["materials"]:
            if not data["材质说明"].get(name):
                issues.append(f"材质 {name} 缺通道、透明与双面说明")
        for usage in ATTACHMENTS:
            socket = data["挂点"][usage]
            if socket["节点"] not in model["nodes"]:
                issues.append(f"{usage}挂点节点不存在 {socket['节点']}")
            if (not isinstance(socket["局部偏移"], list) or len(socket["局部偏移"]) != 3
                    or not all(type(v) in (float, int) and math.isfinite(v) for v in socket["局部偏移"])):
                issues.append(f"{usage}挂点需要三轴局部偏移")
        pairs = set()
        for usage in SLOTS:
            entry = data["动作"][usage]
            key = (entry["文件"], entry["片段"])
            if key in pairs:
                issues.append(f"{usage}重复使用已分配动作 {key}")
            pairs.add(key)
            take = inspected.get(key[0], {}).get("clips", {}).get(key[1])
            if not take or not take["keyed"]:
                issues.append(f"{usage}未找到有关键帧的动作 {key}")
                continue
            seconds = entry["时长秒"]
            if not math.isfinite(seconds) or seconds <= 0 or take["seconds"] <= 0 or abs(take["seconds"]-seconds) > 0.01:
                issues.append(f"{usage}时长不符，FBX {take['seconds']:.4f} 秒，登记 {seconds} 秒")
            if not isinstance(entry["循环"], bool) or (usage == "死亡" and entry["循环"]):
                issues.append(f"{usage}循环标记不符")
            if usage == "施法" and not 0 <= entry["释放秒"] <= take["seconds"]:
                issues.append("施法释放时刻超出片段")
            if not entry["播放约定"].strip():
                issues.append(f"{usage}缺移动、打断或退出的播放约定")
        for field in ("脚底原点", "正面轴", "单位"):
            if not data["尺度"].get(field):
                issues.append(f"缺{field}")
        for field in ("高度", "基础缩放"):
            value = data["尺度"].get(field)
            if type(value) not in (float, int) or not math.isfinite(value) or value <= 0:
                issues.append(f"尺度的{field}应为正数")
        child_file(root, data["预览"])
    except (KeyError, OSError, ValueError, TypeError, AttributeError) as exc:
        issues.append(f"交付参数待补或映射无效：{exc}")
    return dict(ready=not issues, scope="文件与映射预检", files=inspected, issues=issues)


def reference():
    info = inventory()["动态单位"]["CH_001"]
    files = ROOT / "官方美术资源/files"
    report = json.loads((ROOT / "Y3_FBX/角色/504017/report.json").read_bytes())
    archived = {x["path"]: x for x in json.loads((ROOT/"历史验收外部依赖清单.json").read_bytes())["files"]}
    def relative(path):
        return path.relative_to(ROOT).as_posix()
    def asset(name):
        path = child_file(files, name)
        rel = relative(path)
        fingerprint = digest(path)
        if fingerprint != archived[rel]["sha256"]:
            raise ValueError(f"源件与迁移指纹不符 {name}")
        return dict(path=rel, sha256=fingerprint)
    clips = {}
    for usage, name in zip(SLOTS, ["idle1", "walk", "ability_1", "die"]):
        row = info["动作"][name]
        file = asset(row["路径"])
        if row["SHA256"] != file["sha256"]:
            raise ValueError(f"动作文件校验失败 {name}")
        clips[usage] = dict(name=name, seconds=row["原片秒数"], channels=row["动作通道"], **file)
    materials = {}
    for mat in report["materials"]:
        textures = {}
        for channel, path in mat["textures"].items():
            guid = re.search(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", Path(path).name)[0]
            textures[channel] = asset(next(t for t in info["贴图文件"] if guid in t))
        materials[mat["name"]] = dict(material=asset(next(p for p in info["材质文件"] if mat["guid"] in p)), channels=textures)
    return dict(kind="Y3 当前玩法占位对照", content="CH_001", editor_model=info["编辑器模型号"], source=info["原始模型包"],
                bones=info["骨骼数"], skeleton=asset(info["骨架文件"][0]), actions=clips, sockets=info["挂点"],
                mesh=[asset(p) for p in info["网格文件"]], materials=materials, timing=info["时序"],
                preview=relative(ROOT/"MifaExpeditionArena/验收记录/第14步美术与音画联调_20261126/四席移动发珠.png"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, nargs="?", default=DELIVERY)
    parser.add_argument("--reference", action="store_true", help="核对当前官方占位的四动作、三挂点和材质贴图")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = reference() if args.reference else check_delivery(args.package)
    output = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(output+"\n", "utf-8")
    else:
        print(output)
    raise SystemExit(0 if result.get("ready", True) else 2)
