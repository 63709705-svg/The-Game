# 秘法远征团队开发

团队共用一个私有仓库，每个人在自己的 Windows 电脑上编辑。仓库保留两张独立地图，负责人和队友都可以提交改动，由负责人合并到 `main` 并从同一版本出测试包。

| 地图 | Y3 工程 | 制作计划与验收 |
| --- | --- | --- |
| 苔灯原野 | [MifaExpeditionArena/header.project](MifaExpeditionArena/header.project) | [分步制作计划](outputs/01a20bfd-cd87-74f0-9c55-d18f473f017d/秘法远征_分步制作计划.xlsx) 的「任务明细」，证据归 [苔灯原野验收记录](MifaExpeditionArena/验收记录/) |
| 霜碑荒庭 | [FrostCourtKK/header.project](FrostCourtKK/header.project) | [霜庭制作计划](FrostCourtKK/策划/制作计划.md)，证据归 [霜碑荒庭验收记录](FrostCourtKK/验收记录/) |

开始改图前，读[换电脑交接说明](先读我_换电脑继续开发.txt)、[工作区制作约定](AGENTS.md)和所做地图的交接说明。两张图各自保存、统计进度、打包。[苔灯原野交接](MifaExpeditionArena/AGENTS.md) · [霜碑荒庭交接](FrostCourtKK/AGENTS.md)

仓库包含可编辑工程、随包资源、共享制作工具、策划、验收报告及精选图像和录像。原迁移目录另存完整历史，包括试玩 ZIP、临时台架、批量原始截图、日志及性能采样。在新克隆中复查这些旧证据时，按报告或工作簿中的相对路径从迁移归档补取。新美术可直接放在 `美术交付`，该目录参与版本管理。

## 负责人首次上传到 GitHub

1. 安装 Git for Windows 和 Git LFS，打开 PowerShell，运行 `git --version`、`git lfs version` 和 `git lfs install`。[Git for Windows](https://gitforwindows.org/) · [Git LFS](https://git-lfs.com/)
2. 用将来管理项目的个人或团队账号登录 GitHub，创建仓库，选择 **Private**。让 README、.gitignore 和许可证的初始化选项保持关闭，这样空仓库能直接接收本地历史。复制新仓库显示的 HTTPS 克隆地址。[新建 GitHub 仓库](https://github.com/new)
3. 在包含本 README 的工作区根目录打开 PowerShell，检查本地首个版本。预期当前分支为 `main`，能看到要上传的提交。若 `git remote -v` 已列出 `origin`，核对地址，已有正确地址时直接跳到推送。

```powershell
git status --short --branch
git log -1 --oneline
git remote -v
```

尚未绑定 `origin` 时运行下面两行，按提示粘贴刚从 GitHub 复制的地址。

```powershell
$repoUrl = Read-Host '粘贴私有仓库的 HTTPS 克隆地址'
git remote add origin $repoUrl
```

确认目标仓库和 GitHub 页面上的 **Private** 标记，然后上传本地 `main`。按照 Git 提示用自己的账号登录。上传完成后，在仓库页面核对最新提交与本地 `git log -1 --oneline`，并用第二台电脑完成下文的首次拉取和试玩。

```powershell
git remote get-url origin
git push -u origin main
```

在仓库 **Settings** 的成员访问管理中邀请协作者。个人仓库通常为 **Collaborators → Add people**，组织仓库可给指定成员或团队分配 **Write**。把仓库链接发给队友，让每人用自己的 GitHub 账号接受邀请；负责人保留仓库管理权限。[GitHub 仓库访问管理](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/managing-teams-and-people-with-access-to-your-repository)

## 队友首次拉取和打开地图

1. 准备 Windows x64、可运行的 Y3 编辑器 2.0 及对应游戏基础资源。团队先统一编辑器版本。安装上文的 Git for Windows 和 Git LFS，以自己的账号接受邀请。
2. 在准备存放工程的可写目录打开 PowerShell。下面的命令会在当前位置创建 `MifaDev` 工作副本，请选一个尚无同名文件夹的位置。

```powershell
git --version
git lfs version
git lfs install
$repoUrl = Read-Host '粘贴负责人提供的 HTTPS 克隆地址'
git clone $repoUrl MifaDev
Set-Location -LiteralPath '.\MifaDev'
git lfs pull
git status --short --branch
```

首次提交前，在 GitHub Desktop 的 **File → Options → Git** 填写自己的提交姓名与邮箱，或在仓库中运行 `git config user.name '你的署名'` 和 `git config user.email '你在 GitHub 验证过的邮箱或隐私邮箱'`。负责人自己的首个日常改动也使用本人署名。

3. 在仓库根目录执行下面两行中的**一行**，选中要开发的地图。

```powershell
$mapDir = '.\MifaExpeditionArena'
```

```powershell
$mapDir = '.\FrostCourtKK'
```

4. 先检查本机环境，再准备该地图的随包资源。每一步成功后再继续。若找不到 Y3，可在这两个命令末尾各加 `-GameDir "D:\实际安装目录\Y3"` 并换成本机路径，也可设置 `Y3_GAME_DIR`。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "$mapDir\Playtest.ps1" -CheckEnvironment
powershell -NoProfile -ExecutionPolicy Bypass -File "$mapDir\Playtest.ps1" -PrepareOnly
```

5. 打开所选地图的编辑器，确认地图和资源可见。下面的命令可分别用于两个工程。

```powershell
& '.\MifaExpeditionArena\打开秘法远征编辑器.cmd'
```

```powershell
& '.\FrostCourtKK\打开霜碑荒庭编辑器.cmd'
```

从对应工程运行「开始单人试玩.cmd」验证角色、地图与界面。需要本机双客户端时，在已选好 `$mapDir` 的 PowerShell 中运行下列命令；同一台电脑一次跑一个房间，等本轮客户端退出再开下一轮。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "$mapDir\Playtest.ps1" -Players 2 -GameCamera
```

## 每天开发与合并

两个人也使用同一套流程。比如你做 Lua 技能，队友做技能图标，两人可以同时工作。若两项都会修改同一张界面、同一块地形、同一份美术源稿或 Excel 工作簿，开工前先约定修改顺序。切换分支或更新工程前，先保存并关闭对应编辑器。

| 谁 | 在 GitHub Desktop 中怎样做 |
| --- | --- |
| 每位开发者开工 | 用 **File → Add local repository** 选上面已有的工作区根目录。切到 `main`，点 **Fetch origin**，有更新时点 **Pull origin**，然后在 **Current branch → New branch** 从最新 `main` 新建任务分支，例如 `art/wenzhu-icon`。 |
| 完成改动的人 | 保存文件并在 **Changes** 中勾选属于本任务的改动。填写说明，点 **Commit**。首次上传点 **Publish branch**，后续修改点 **Push origin**。其他人现在就能查看该分支。 |
| 提交合并的人 | 点 **Preview Pull Request → Create Pull Request**，选择目标分支 `main`。写明地图、任务编号、改动内容、如何试玩及证据位置。 |
| 负责人 | 到 GitHub 查看合并请求的 **Files changed**，需要时在本机拉该分支试玩。确认后在网页合并。成员回到 `main` 点 **Fetch origin → Pull origin**，即可拿到整合版本。负责人自己的改动也走任务分支。 |

如果两份改动碰巧保存了同一份地形或二进制源稿，由两位作者确定采用的版本，并把另一份改动补到最新版本后再试玩。每次团队联测记下地图名和 `git rev-parse --short HEAD` 输出的提交号，方便复现。[GitHub Desktop 下载](https://desktop.github.com/) · [用 Desktop 发起合并请求](https://docs.github.com/en/desktop/working-with-your-remote-repository-on-github-or-github-enterprise/creating-an-issue-or-pull-request-from-github-desktop)

## 美术怎样交接

- 美术同事用自己的任务分支，把可继续编辑的源文件和游戏要使用的导出件放进对应交付目录。现有示例是 [闻烛美术交付](美术交付/CH_001_闻烛/)。在合并请求里写明归属地图、角色或技能、哪些文件用于导入，附上预览。大文件按仓库 `.gitattributes` 规则由 LFS 传输。
- 指定一人把同一项资源导入目标工程，提交 Y3 创建或更新的资源文件、ID 登记、贴图及角色或 UI 的引用。本项目随包准备的资源亦须随对应 `playtest_assets` 文件一起交接。原画、导出件、引擎里的引用要能追溯到同一次改动。
- 另一位同事拉取该分支，在自己的电脑上运行目标工程的资源准备和试玩。人物外观、动作、图标或声音在预期位置出现后，再合并。已验收的玩法占位素材保留占位标记，正式素材替换另行登记。

## 上线前一起联测

本机 `-Players 2` 会开同一台电脑上的两个 Y3 测试客户端。异地成员同局时，由负责人选定地图和提交号，使用 KK 开发者后台为这张地图提供的作者私有测试入口，按后台显示的权限和加入方式邀请队友。成员分别登录自己的 KK 账号，进入同一测试版本和同一房间，分别操作自己的角色。私测开通条件和实际按钮以该地图后台为准。[KK 开发者后台](https://create.kkdzpt.com/map) · [KK 开发者文档](https://docs.kkdzpt.com/docs/) · [KK 负责人介绍私有测试环境](https://t.cj.sina.com.cn/articles/view/2603380640/9b2c6fa000101egps)

一轮结束后把提交号、玩家人数、操作步骤、两端结果和截图或录像归到本地图。苔灯原野在「任务明细」填写实测结果，证据链接使用相对工作簿的路径。霜碑荒庭更新自己的制作计划和验收目录。
