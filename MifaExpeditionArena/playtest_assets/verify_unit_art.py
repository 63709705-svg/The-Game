"""Resolve the four live model aliases to the original Y3 mesh, material, skeleton, socket and clip files."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
Y3 = PROJECT.parent
OFFICIAL = Y3 / "官方美术资源"
sys.path.insert(0, str(OFFICIAL / "_deps"))
import msgpack

ROLES = {
    "CH_001": ("闻烛", 200801, ["idle1","walk","ability_1","die"], ["right_hand_effect","Body","HeadM"]),
    "EN_001": ("灰壳爬兽", 203042, ["idle1","walk","attack1","die","hit"], []),
    "EN_005": ("蚀液喷兽", 101479, ["idle1","walk","attack_prepare","attack1","die","hit"], ["fx_03","blood","head"]),
    "BS_001": ("渊脊长君", 100786, ["idle1","walk","attack1","ability_20001","hit","die"], ["attack1","attack2","hit_point","head"]),
}
TIMING = {
    "CH_001":"首发及珠串续发在各自CAST_COMMITTED同拍从right_hand_effect脱开；站定播ability_1的0–0.32秒，行走沿原生步态发射。死亡由单位模板触发一次。",
    "EN_001":"原生move_to_pos驱动walk。判定近击成功同拍播attack1。本模型无编辑器自定义挂点；近击采用逻辑中心至目标距离，接触距离150厘米。",
    "EN_005":"锁定方向并开始attack_prepare，20战斗拍后按票据发射，弹体从fx_03脱开并播attack1。预警取消不发弹。",
    "BS_001":"同一主体三阶段。普通弹幕预警28拍、追踪预警36拍，阶段取消尚未发射的预警；发弹时由原生挂点脱开，死亡在清场窗口内播完。",
}


def inventory():
    source = OFFICIAL / "metadata/resource-catalog.json"
    catalog = json.loads(source.read_bytes())
    models = {int(a["id"]):a for a in catalog["assets"] if a["kind"]=="模型"}
    aliases = msgpack.unpackb((OFFICIAL / "metadata/editor_model").read_bytes(), strict_map_key=False)
    design = Y3 / "秘法远征_策划资料包_20261028"
    found = [p for p in design.rglob("*") if p.suffix.lower() in
             (".fbx",".gltf",".glb",".skeleton",".anim",".dds",".tga",".material",".prefab")]
    if found:
        raise ValueError(f"Re-evaluate delivered assets: {found}")
    roles={}
    bundled={}
    for manifest_path in (PROJECT/"playtest_assets").glob("*/manifest.json"):
        manifest=json.loads(manifest_path.read_bytes())
        for filename,identity in manifest.get("files",{}).items():
            bundled[filename]=(manifest_path.parent/filename,identity)
    for code,(name,editor,required,sockets) in ROLES.items():
        model = aliases[editor]["model_id"]
        assets = models[model]["files"]
        report_path = Y3 / "Y3_FBX/角色" / str(model) / "report.json"
        inspected = json.loads(report_path.read_bytes())
        checked = {}
        for filename,group,length in assets:
            p=OFFICIAL / "files" / filename
            if not p.is_file() or p.stat().st_size!=length:
                raise ValueError(f"Official file unavailable: {p}")
            checked.setdefault(group,[]).append(filename)
        clips = {}
        for clip in required:
            item, = [row for row in inspected["animations"] if row["name"] == clip]
            raw=OFFICIAL / "files" / item["source"]
            if item["source"] not in checked["UP1_ANIM"] or not item["channels"]:
                raise ValueError(f"Missing bone motion file: {raw}")
            clips[clip]={"路径":item["source"],"原片秒数":item["duration_seconds"],"动作通道":item["channels"],
                         "SHA256":hashlib.sha256(raw.read_bytes()).hexdigest()}
        bundle = {"EN_005":"en_005","BS_001":"boss_art"}.get(code)
        if bundle:
            local = PROJECT / "playtest_assets" / bundle
            for path,kind,size in assets:
                actual,identity=bundled[path]
                if hashlib.md5(actual.read_bytes()).hexdigest()!=identity[0]:
                    raise ValueError(f"Bundle differs: {actual}")
        roles[code]={"名称":name,"正式交付状态":"待项目正式包，保留Y3官方占位","编辑器模型号":editor,
                     "原始模型包":model,"项目依赖":str(local / "manifest.json") if bundle else "随当前Y3内置模板或模型别名加载",
                     "单位模板":134218426 if code=="CH_001" else 201339863,"核对参考":str(report_path),
                     "创建方式":"以地面单位模板按模型派生，出生即使用此模型" if code in ("EN_001","EN_005") else "角色专用表现",
                     "骨骼数":inspected["bones"],"骨架文件":checked["UP1_SKELETON"],"模型文件":checked["Model"],
                     "网格文件":checked["Mesh"],"材质文件":checked["Material"],"贴图文件":checked["Texture"],
                     "动作图":checked["UP1_GRAPH"],"动作":clips,
                     "挂点":{s:aliases[editor]["socket_info"][s] for s in sockets},"时序":TIMING[code]}
    return {"官方资源库版本":catalog["version"],"依赖文件根目录":str(OFFICIAL/"files"),"官方资源索引":str(source),
            "项目归属核对":{"策划包":str(design),"所见交付": "策划正文、数据与需求工作簿；四角色没有同编号正式模型交付。",
                         "其他候选":str(Y3/"Boss_Feixujiangjun_01_Y3_Ready/source_manifest.json"),
                         "候选归属":"源清单命名为废墟将军，未将此角色对应到BS_001。",
                         "验收约定":str(PROJECT/"AGENTS.md")},
            "正式替换待登记":["需求ID、交付方确认归属、版本、源文件、校验值与Y3发布号",
                          "骨架/材质/贴图/动作片段/挂点、单位比例和碰撞尺寸",
                          "释放或命中相对帧、循环与打断、玩法判定及四席回归、原生对照截图与回退包"],
            "动态单位":roles}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    dest=parser.parse_args().out
    dest.write_text(json.dumps(inventory(),ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
