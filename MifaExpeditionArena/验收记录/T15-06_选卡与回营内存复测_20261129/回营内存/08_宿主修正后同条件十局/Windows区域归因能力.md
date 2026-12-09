# 这次十局记录能够定位到哪里

本次十局能定位一个持续提交内存的游戏进程私有区域。现有原件无法还原该区域的分配调用栈，也无法给它命名到游戏脚本、引擎资源池或具体函数。以下核对只读取已有文件、本机发布者清单和 Windows Performance Recorder（WPR）配置，未启动试玩或记录会话。

## 区域截面和历史 ETL

十局运行 `e18454431d8840a6b1b5009453890b49` 的游戏 PID 为350176。11次 `VirtualQueryEx` 查询按 AllocationBase 汇总私有提交和预约。同一进程内以随机生成的24字节密钥把基址映射成标识；密钥仅存在于当次采集器。第7至10营可以复核该区域已提交2.297、4.941、7.926、10.590 MiB，四次总容量都是15.8125 MiB。截面保存的是扫描区间，没有记录每次 reserve、commit、decommit、release 的地址和时间，也没有触发操作的线程、栈或分配代次。[11张原始快照](performance/camp_regions.jsonl) · [逐区域复核](营地私有区域复核.json) · [采集器](../../../../playtest_assets/camp_region_sidecar.py)

已有1份完整的普通怪堆 ETL 和1份触及文件上限的早期样本。完整的一份来自独立客户端 PID 249216，只记录80只普通怪所在的约22秒；900,926次堆分配及重分配事件与该进程的调用栈相匹配。其作用域、时间、对象工作量和进程均不同，无法关联十局客户端第7营的匿名区域。其他已归档的 Present 和 D3D11 ETL 来自四席图形试验，也没有记录这次十局的虚拟内存操作。[既有堆账与栈匹配](../../../T15-06_四席卡顿内存与拾取_20261128/结算内存/07_单进程堆短测/02_原生压缩完整窗口/performance/solo-heap-report.json) · [堆样本适用范围](../../../T15-06_四席卡顿内存与拾取_20261128/结算内存/07_单进程堆短测/单进程堆归因.md)

## 本机 Windows 的采集范围

主机内核版本为10.0.22000.2538，随系统提供的 WPR 文件版本为10.0.22000.1。只读命令 `wpr -profiledetails VirtualAllocation` 显示，内置配置把 VirtualAllocation 关键字和栈交给系统收集器，还包含 ProcessThread、Loader 等系统项。导出配置后，系统提供程序上没有源端 PID 限制。

本机 `WindowsPerformanceRecorderControl.dll` 随附的配置 XSD 将 `VirtualAllocation` 列入系统关键字和系统栈。`SystemProviderType` 的子项只有系统关键字、栈、池标记，属性为 Id、Base 和 SuppressHighVolume。`ProcessExeFilter` 属于另一类常规事件提供程序，专门的 `HeapProcessIds` 属于堆提供程序。离线解析在系统 VirtualAllocation 配置上附加 `ProcessFilter` 或 `ProcessId` 均被本机 WPR 的模式校验拒绝。按 PID 设置的 WPR 快照帮助仅列出 Heap Stack Tracking。已有单 PID 堆接口采的是堆操作，不能保证涵盖引擎直接提交或保留的每个虚拟区域。

本机注册的 `Microsoft-Windows-Kernel-Memory` 常规提供程序列出了内存信息、工作集交换、物理分配和 ACG 等关键字，清单未提供可直接替代系统 VirtualAllocation 事件的完整用户进程 reserve/commit/release 流。因此现有本地工具中尚未验证出能在写入前只限此游戏 PID、同时提供虚拟分配地址、操作和栈的路径。把系统 ETL 写出后再按游戏 PID 筛选仍会先收集其他进程。

## 后续候选需要交付的证据

若引擎方提供分配器事件或独立的源端进程过滤提供程序，可先在两个自有小进程上验证。分别预约不同容量，分批提交、撤销提交、释放并复用地址，让两边使用可区分的已知调用点。需要确认提供程序在源端只启用所选进程，原始文件没有第二进程的操作，且目标的全部已知操作、目标 PID/创建时间、线程、QPC、地址范围、分配代次与已知栈逐项吻合；同时实测事件丢失和开销。只有这些条件满足，才有必要商议游戏专项。

后续要与同次营地截面对应，采集器还需在本次进程存活时，用相同匿名映射关联事件地址与其当时的 AllocationBase，并区分基址释放后重用。即使取得精确地址和栈，模块偏移仍需符号或引擎提供的分配标签才能可靠命名。本机游戏二进制的 CodeView 记录要求 `Game_x64h.pdb`，GUID 为 `B3DFA094-E482-47C4-B6E0-1A1D9A9F4D18`，Age 为1。本机游戏安装目录中未找到其匹配文件。[十局原始结论](三组十局回营.md)
