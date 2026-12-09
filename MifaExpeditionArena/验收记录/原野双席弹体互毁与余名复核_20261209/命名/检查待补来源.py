"""复查发布者公开语言状态、支持者礼包和中文频道，不读取本机游戏及玩家文件。"""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen


HERE = Path(__file__).resolve().parent
ANCHORS = ("672887440046819574", "4688900740984591025")
TERMS = ("Snipjaw", "Sneaky Bug", "Humble Refinement", "Humble Ascension")


def get(url):
    req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(req, timeout=24) as response:
        return json.load(response)


def gather(language):
    rows = {}
    for anchor in ANCHORS:
        url = ("https://store.steampowered.com/events/ajaxgetadjacentpartnerevents/"
               f"?appid=2904000&count_after=100&count_before=0&lang_list={language}&gidevent={anchor}")
        for event in get(url)["events"]:
            rows[event["gid"]] = event["announcement_body"]
    # 固定研究日的上下界。接口以最新至最旧返回；相邻页含一个重复边界。
    return rows


def dlc(language):
    url = f"https://store.steampowered.com/api/appdetails?appids=3194200&l={language}"
    text = get(url)["3194200"]["data"]["detailed_description"]
    plain = re.sub(r"<[^>]+>", " ", text)
    counts = [int(n) for n in re.findall(r"\b\d+\b" if language == "english" else r"\d+", plain)]
    return {"url":url, "数量（各系列）":counts,
            "系列词": [term for term in ("金色皮肤","黑白素描概念皮肤","golden skins","sketchy black-and-white concept skins") if term in plain]}


def main():
    with ThreadPoolExecutor(max_workers=4) as pool:
        e, z = list(pool.map(gather, (0,6)))
        offerings = list(pool.map(dlc, ("english","schinese")))
    all_ids = list(e)
    assert set(all_ids) == set(z)
    localized = [i for i in all_ids if z[i]["language"] == 6]
    terms = {}
    for term in TERMS:
        hits = []
        for key in all_ids:
            body = e[key]["body"]
            if term.casefold() not in body.casefold():
                continue
            hits.append({"event_gid":key, "title_en":e[key]["headline"], "请求简中实际language":z[key]["language"],
                         "两处正文完全相同":body == z[key]["body"],
                         "en_sha256":sha256(body.encode()).hexdigest(), "zh_requested_sha256":sha256(z[key]["body"].encode()).hexdigest(),
                         "url_zh":"https://steamcommunity.com/games/2904000/announcements/detail/" + z[key]["gid"] + "?l=schinese"})
        terms[term] = hits
    url = "https://api.bilibili.com/x/web-interface/view?bvid=BV12rD3YGE8s"
    welcome = get(url)["data"]
    assert welcome["owner"]["mid"] == 1382062461
    result = {"游戏Steam应用":2904000,"固定起始锚点及第二页锚点":ANCHORS,"去重公告数":len(all_ids),
              "明确简中公告数":len(localized),"简中实际返回英文数":sum(z[i]["language"] == 0 for i in all_ids),
              "四个优先英文名称出现的位置":terms,"支持者礼包商品页":offerings,
              "官方中文频道":{"主页":"https://space.bilibili.com/1382062461","公开介绍":"https://www.bilibili.com/video/BV12rD3YGE8s/",
              "名称":welcome["owner"]["name"],"账号ID":welcome["owner"]["mid"],"视频标题":welcome["title"],
              "介绍提及旧有机翻": "机翻中文" in welcome["desc"],"介绍提及专业翻译": "专业游戏翻译" in welcome["desc"]}}
    dest = HERE / "官方双语渠道抽查.json"
    dest.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(len(all_ids), len(localized), {name:len(hits) for name,hits in terms.items()})


if __name__ == "__main__":
    main()
