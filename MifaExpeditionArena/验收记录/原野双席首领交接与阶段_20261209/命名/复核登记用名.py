"""用独立安装的公开格式语言表复核本图注册项。只输出登记所需短名称。"""
from collections import Counter, defaultdict
from hashlib import sha256
import argparse
import json
from pathlib import Path
import runpy
import unicodedata


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
ARCHIVE = ROOT / "MifaExpeditionArena/验收记录"
PUBLISHED = ARCHIVE / "原野双席弹体互毁与余名复核_20261209/命名"
REGISTRY = ARCHIVE / "原野双席献火与命名复核_20261209/命名/逐项命名核对.json"
READER = runpy.run_path(str(HERE / "读取本地语言表.py"))
PREFIX = {
    "character":"Character_", "spell":"SpellName_", "augmentation":"Variant_", "element":"Element_",
    "infusion_combination":"Element_", "relic":"Artifact_", "enchantment":"Upgrade_", "upgrade":"Store_PlayerUpgrade_",
    "boss":"Enemy_", "event":"Objective_Name_", "difficulty":"Difficulty_", "trial":"Curse_",
    "covenant":"Modifier_", "currency":"Term_", "rarity":"Rarity_",
    "具名外观候选":"Skin_", "系列标识":"Skin_"
}
SYSTEM_KEYS = {
    "sys_wizards":"CharacterMenu_Title", "sys_spells":"Challenge_Category_Spells", "sys_scrolls":"Store_Title_Artifact",
    "sys_enchantments":"UpgradesMenu_Title", "sys_ascension":"Challenge_Category_Prestige", "sys_covenants":"Modifiers_Title",
    "sys_devotion":"Curse_Level", "sys_quests":"Challenge_Title", "sys_outfits":"CharacterPanel_Skins",
    "sys_titles":"TitlesMenu_Title", "sys_reroll":"Store_Reroll", "OB_014":"Reward_Type_ArtifactDrop",
}
# 显示全名改过的个案。两项物件明确指同一目标内的名词。为控制归档范围只保留名词。
MANUAL = {
    "EV_001":("Objective_Name_Collect",None,None,"收集散落蘑菇的正式目标标题"),
    "EV_007":("Objective_Name_Push",None,None,"推动不稳定咒术核心的正式目标标题"),
    "OB_015":("Objective_Name_Push","Unstable Spell Cores","不稳定的咒术核心","同一搬运事件标题内的物件全称"),
    "OB_016":("Challenge_CollectMushroomsAsSmithy","Bewitched Fungi","奇异菇","432个可拾取菌菇，奖杯键与拾取目标交叉"),
    "OB_008":("Location_Description_AstralPlanes","unstable rifts","不稳定的裂隙","同一原版区域介绍里的地形全称，未据此判断传送规则"),
    "sys_ghost":("Challenge_ReviveTeammatesWhileDownAsVampireMage","Ghost","幽灵形态","倒地巫师以该形态救队友，取本地成就目标中的实际状态称谓"),
    "sys_fill_squad":("MainMenu_FillSquad",None,None,"匹配入口；开关另有 MatchmakingPreferences_FillUpSquadEnabled/Disabled"),
    "SK_017":("Skin_MoonMage_Prestige",None,None,"月亮法师唯一权杖进阶服装，本皮肤说明点名权杖网格，英文图鉴略去 Moon"),
    "SK_055":("Skin_Hatty_Prestige",None,None,"哈蒂唯一旋镰进阶服装，本皮肤说明点名旋镰；图鉴 Swirl 与键中显示 Swirli 有一字母差异"),
}
for id, key in {"MP_001":"VerdantMeadows","MP_002":"CrystalFrostlands","MP_003":"ScorchedAbyss","MP_004":"AstralPlanes"}.items():
    MANUAL[id] = ("Location_Name_"+key,None,None,"正式地名显示键，英文含定冠词")


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(name,data):
    (HERE/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def norm(text):
    return "".join(c for c in unicodedata.normalize("NFKC",text or "").casefold() if c.isalnum())


def main(folder):
    files = {
        "en": folder / "localization-string-tables-english(en)_assets_all.bundle",
        "zh-CN": folder / "localization-string-tables-chinese(simplified)(zh-cn)_assets_all.bundle",
        "shared": folder / "localization-assets-shared_assets_all.bundle",
    }
    def asset(path):
        order = [buf for name,buf in READER["asset_files"](path).items() if not name.endswith(".resS")]
        assert len(order)==1
        return order[0]
    gui, symbols = READER["shared_keys"](asset(files["shared"]))
    en_ref,en = READER["table_rows"](asset(files["en"]), "en")
    zh_ref,zh = READER["table_rows"](asset(files["zh-CN"]), "zh-CN")
    assert en_ref==zh_ref
    symbol_to_key = {s:k for k,s in symbols.items()}
    index=defaultdict(list)
    for key in symbols.keys() & en.keys() & zh.keys():
        if en[key] and zh[key] and len(en[key]) <= 72 and len(zh[key]) <= 42:
            index[norm(en[key])].append(key)
    base=load(REGISTRY)["逐项"]
    provisions=load(PUBLISHED / "净增与全登记名复扫.json")
    prior={id for id,v in base.items() if v["同对象可对上的官中名"]} | set(provisions["新增可对应ID"])
    assert len(prior)==218
    names=dict((id,v["项目名"]) for id,v in base.items())
    catalog=next(ROOT.glob("秘法远征_策划资料包*/数据"))
    for file in ("name_index.json","art_name_extensions.json"):
        for row in load(catalog/file)["records"]:
            names[row["id"]]=row["new_name"]
    rows=[]
    for id,entry in base.items():
        kind=entry["类别"]
        source=entry["参考原名"]
        if not source: continue
        matches=[]
        if id in MANUAL:
            s,wen,wzh,why=MANUAL[id]
            k=symbol_to_key[s]
            if wen:
                assert wen in en[k] and wzh in zh[k]
            matches.append((k,wen or en[k],wzh or zh[k],why))
        else:
            for k in index[norm(source)]:
                s=symbols[k]
                in_class=kind in PREFIX and s.startswith(PREFIX[kind])
                if id in SYSTEM_KEYS:
                    in_class=SYSTEM_KEYS[id]==s
                if kind=="trial" and not s.endswith("_Name_0"):
                    in_class=False
                if kind=="relic" and not s.endswith("_Title"):
                    in_class=False
                if kind=="augmentation" and "Description" in s:
                    in_class=False
                if in_class:
                    matches.append((k,en[k],zh[k],"同类别正式显示键，英文全名归一一致"))
        for key,english,chinese,basis in sorted(matches):
            assert len(english)<=72 and len(chinese)<=42
            rows.append(dict(id=id,category=kind,new_name=names[id],registered_en=source,en=english,zh_cn=chinese,
                             key=symbols[key],key_id=str(key),mapping=basis))
    assert len(names)==472
    rows.sort(key=lambda x:(x["id"],x["key"]))
    covered={r["id"] for r in rows}
    new=covered-prior
    official=load(PUBLISHED/"合并后官方英简参照.json")["records"]
    prior_pairs={(norm(r["en"]),norm(r["zh_cn"])) for r in official}
    local_pairs={(norm(r["en"]),norm(r["zh_cn"])) for r in rows}
    whole=defaultdict(set)
    for r in rows:
        whole[(norm(r["zh_cn"]),r["zh_cn"])].add(r["id"])
    exact=[[id,n,zhcn,sorted(ids)] for id,n in names.items() for (v,zhcn),ids in whole.items() if norm(n)==v]
    same=[[r["id"],r["new_name"],r["zh_cn"]] for r in rows if norm(r["new_name"])!=norm(r["zh_cn"])
          and min(len(norm(r["new_name"])),len(norm(r["zh_cn"])))>=2
          and (norm(r["new_name"]) in norm(r["zh_cn"]) or norm(r["zh_cn"]) in norm(r["new_name"]))]
    missing={}
    for term in ("Enemy_Snipjaw","Enemy_SneakyBug"):
        key=symbol_to_key[term]
        missing[term]={"key_id":str(key),"英语表有此键":key in en,"简中表有此键":key in zh}
    counts={}
    for id,v in base.items():
        kind=v["类别"]
        if id.startswith("SK_"): kind="全体外观"
        c=counts.setdefault(kind,{"登记":0,"公开":0,"公开与历史并集":0})
        c["登记"]+=1
        c["公开"]+=id in prior
        c["公开与历史并集"]+=id in (prior|covered)
    save("本图登记项历史版同键实读.json",{"build":"23306001（目录名及公开版本号）","语言表GUID":gui,"records":rows})
    save("历史版登记覆盖复算.json",{
        "公开官中参照对":len(official),"公开对照可覆盖ID":len(prior),"本机历史表能对应ID":len(covered),
        "本机历史表登记项键行":len(rows),"历史表归一独立词对":len(local_pairs),
        "相对上批新增独立词对（不混入公开计数）":len(local_pairs-prior_pairs),
        "公开和历史英简词对归一并集":len(prior_pairs|local_pairs),
        "公开和历史可对应ID并集":len(prior|covered),"新增关联ID数":len(new),"新增关联ID":sorted(new),
        "当前登记名数":len(names),"历史版与登记名全表完整同名":exact,"同一实体名称包含":same,
        "分组":counts,"三份文件指纹":{k:{"file":p.name,"bytes":p.stat().st_size,"sha256":sha256(p.read_bytes()).hexdigest()} for k,p in files.items()},
        "语言表键数":{"共享":len(symbols),"英文":len(en),"简中":len(zh),"中英交集":len(en.keys()&zh.keys())},
        "两只敌人":missing,"尚无公开或历史对应":sorted(set(base)-(prior|covered)),
    })
    print(len(rows), len(covered),len(new),len(prior|covered),len(exact))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path,help="已经安装的项目 StreamingAssets/aa/StandaloneWindows64 目录")
    main(parser.parse_args().folder)
