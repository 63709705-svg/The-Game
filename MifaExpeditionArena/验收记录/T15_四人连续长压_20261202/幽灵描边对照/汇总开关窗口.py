"""Write the observed renderer measurements of the timed outline controls."""
import json
from pathlib import Path
import sys

LABELS={"camp_on":"营地开启","camp_off":"营地关闭","ghost_without_outline":"幽灵已创建，尚未开启描边",
        "ghost_outline_on":"延迟后开启","retired_before_outline":"延迟期间已退场"}


def write(file):
    data=json.loads(file.read_text(encoding="utf-8"))
    seats=data["seats"]
    out=["# 幽灵描边开关的原生提交与呈现帧",
         f'房号 `{data["room"]}`。四席读取同一个本地游戏状态，Windows VM 和 DXGI 以各自绑定的 PID 和同一 QPC 频率对时。各列以本席时标为准。[逐事件原件](描边开关与帧内提交.json)',
         "每行四个数依次为 P1、P2、P3、P4。纯提交列只计实际主交换链呈现线程发出的 MEM_COMMIT 请求。"
         "成对列要求两次请求各至少 1 MiB，在同一线程与同一实际帧内相距不超过 3 ms。"
         "申请量描述事件时刻的字节数，跨营留存另有区域快照。",
         "| 事件 | 来源 | 轮 / 拍 | 前0.5秒纯提交 MiB | 后0.5秒纯提交 MiB | 再后0.5秒 MiB | 后0.5秒同帧成对席位 | 后0.5秒完整最长帧 ms | 其他探针标记同窗 |",
         "|---|---|---|---|---|---|---|---|---|"]
    order={}
    for s in "1234":
        counters={}
        for e in seats[s]["events"]:
            group=(e["stage"],e["player"])
            counters[group]=counters.get(group,0)+1
            order.setdefault((*group,counters[group]),{})[s]=e
    for key,row in order.items():
        name,player,index=key
        def col(fn):return " / ".join(fn(row[s]) if s in row else "缺" for s in "1234")
        def amount(n):return col(lambda e:f'{e["windows"][n]["presenter_pure_commit_B"]/2**20:.2f}')
        def ms(e):
            value=e["windows"][1]["complete_max_ms"]
            return f"{value:.2f}" if value is not None else "无完整帧"
        hits=[s for s,v in row.items() if v["windows"][1]["adjacent_large_commit_pairs"]]
        mix={other["stage"] for v in row.values() for other in v["other_probe_markers_within_half_second"]}
        ref=next(iter(row.values()))
        cells=[LABELS.get(name,name)+f" {index}","P"+player,f'{ref["round"]} / {ref["tick"]}',amount(0),amount(1),
               amount(2),"、".join("P"+s for s in hits) or "无",col(ms),"、".join(LABELS.get(k,k) for k in sorted(mix)) or "无"]
        out.append("| "+" | ".join(cells)+" |")
    out.extend(["","同帧提交的原始线程、请求大小、帧序号和相对毫秒保存在逐事件 JSON。完整帧只计起止都落在观测半秒内的间隔。"])
    lines=[]
    for i,p in enumerate(out):
        if i<3:
            lines.extend([p,""])
        else:
            lines.append(p)
    (file.parent/"描边开关短测.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


if __name__=="__main__":
    write(Path(sys.argv[1]))
