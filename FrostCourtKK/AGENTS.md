# 霜碑荒庭开发交接

这是独立的 Y3 / KK 地图工程。先读[制作计划](策划/制作计划.md)。工程入口为本目录的 `header.project`。开发、出包、玩家存档和验收证据均归本工程。

从本目录运行 `./Playtest.ps1 -CheckEnvironment`，再运行 `./Playtest.ps1 -PrepareOnly`。普通试玩使用「开始单人试玩.cmd」，编辑使用「打开霜碑荒庭编辑器.cmd」。单人长房命令为 `./Playtest.ps1 -CheckBoss -Solo -GameCamera`。多人房与工作区其他 Y3 验收房依次启动。原生场景工具为 `playtest_assets/build_frost_court_scene.py` 和 `playtest_assets/verify_frost_court_scene.py`。

16 名巡灯者均在本项目范围内。当前角色、美术、音效按实装及占位状态登记。每批在本项目的 `验收记录` 和 `策划/制作计划.md` 记录进度、证据和下一步。
