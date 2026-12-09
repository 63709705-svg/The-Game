# 秘法远征开发交接

当前工作区根目录下有游戏工程、策划与原始验收。Y3 工程在 `MifaExpeditionArena/header.project`。当前工作区路径可以在任意盘。先读《先读我_换电脑继续开发.txt》和工程内的 AGENTS.md。

## 开发进度

每次完成一批制作后，在交付回复末尾写明下一步制作什么。按最新计划给出任务编号、要补的玩法和通过标准。

打开 `outputs/01a20bfd-cd87-74f0-9c55-d18f473f017d/秘法远征_分步制作计划.xlsx` 的「任务明细」。迁移快照中试玩版已完成 82/101 项，全计划已完成 82/133 项，T02-05 已验收。最近的围墙和双人标识证据在 `MifaExpeditionArena/验收记录/原野围墙与玩家标识_20261127`。此快照之后以工作簿中实测状态和当前工程为准。

下一项 T02-06 是双端输入验收。检查停步指令、斜向与轴向同时间位移、连续贴墙的稳定性，以及选卡界面点击是否意外下发移动命令。把双端取证、复测结果和证据的相对路径写回本工作区的计划。所有美术、音效仍为玩法占位，伏燃印起手和引爆的听感留待后续，性能保留实测，门槛待定。

## 工具与路径

自动检测本机 Y3、准备随包资源、启动编辑器/试玩的入口为 `MifaExpeditionArena/Playtest.ps1`。先用 `-CheckEnvironment` 检查，再用 `-PrepareOnly` 初始化。非标准安装可传 `-GameDir` 或设置 `Y3_GAME_DIR`。随包解释器为 `tools/python/python.exe`，Python 自动验收优先使用它。工程内自动化测试串行运行，等待本轮两个客户端退出。直接运行部分历史录像脚本时，将 `--captures` 指向本机 Y3 游戏目录下的 `LocalData/MifaArenaCaptures`。在本工作区添加新证据的链接时采用相对于工作簿的路径。

自动复测窗口镜头或双端点卡时，在对应的 `-CheckCameraWindow` 或 `-CheckInputPair` 命令上加 `-AutoWindowInput`。启动器在本轮的一次 Windows 授权下运行 Y3 和输入脚本，回执保存在本轮日志目录的 `window_input.json`。人工操作游戏窗口时省略这个开关。

## 双工程交接（2026-12-09）

苔灯原野在 `MifaExpeditionArena/header.project`，霜碑荒庭在 `FrostCourtKK/header.project`。霜庭按独立 KK 地图制作，16 名角色均进入其策划范围。分别使用各工程内的 AGENTS.md、试玩入口、存档和证据目录。第一张地图继续更新工作簿，第二张地图使用 `FrostCourtKK/策划/制作计划.md`。两者分别出包、统计完成度。分项前工作簿中的霜庭数据作为历史记录保留。
