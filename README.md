# dsh-t20-arch

> **T20/T30 天正建筑** (Tianzheng Architecture) connector for [DeepSeek Harness](https://github.com/deepseek-ai) — creates **real Tianzheng objects** (walls, doors, windows, columns, stairs, balconies, axis grids) by driving a running AutoCAD + Tianzheng instance.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows-blue)]()

---

## Why this exists

Tianzheng objects are **ARX custom objects**. This is the whole design premise:

| Approach | Can create `TCH_WALL`? | Why |
|---|---|---|
| COM `AddLine` / `AddCircle` | ❌ | Only native AcDb entities |
| AutoLISP `entmake` | ❌ | Doesn't know ARX custom classes |
| COM custom-object creation | ❌ | No such API exists |
| **Tianzheng ARX running a command inside AutoCAD** | ✅ | The only viable path |

So this plugin is not "a wall drawer". It is a **reliable bridge that delivers a command to an AutoCAD process that already has Tianzheng loaded — and then proves the command actually worked**.

`SendCommand` returns nothing. Creation paths use entity-count readback as objective evidence; property edits use different evidence, such as a COM value readback (see the report boundary below). Results are scoped to what was actually verified.

---


> **改墙厚、复制后开洞、车位编号、轴网标注有了新的兼容性信息（2026-12-18／20）。** 下方“Verified capabilities”是旧环境的历史实测。本机在 **T20天正建筑软件 V10.0 + AutoCAD 2022** 与 **T30天正建筑软件 V1.0公测版 + AutoCAD 2022** 上实测了四条路径：直墙宽度读写与撤销；原生门复制后的 `Width` 刷新及墙体 `HoleArea` 变化；轴网创建与兼容回退；车位新建与编号。T30 还验证了门窗刷新后的保存、关闭与重开。**贡献者的 T30-Arch V1.0 Build241231 + AutoCAD 2024 仍是独立证据；本机前两轮四条路径兼容性实测当时未跑插件自身 MCP 协议层端到端（最新结果见本段末）。** 普通兼容回退绘制独立图层的 AutoCAD 标注，不冒充天正原生对象；T20 与 T30 公测版的原生 `TAxisDim2p` 文本坐标路径仍未跑通。**2026-12-20 T20 后续：** 仓库 GUI 选择层在 ok-use 高完整性桌面驱动下，以真实鼠标完成两个方向的原生 `TMultAxisDim`，最终保存的 3×3 轴网得到 **`TDbAxisLabelSet × 2`、`TDbDimension2 × 8`、轴号 1／2／3 与 A／B／C 完整可见**。新增 `gui_prepare_view` 用于最大化、居中并刷新截图。**继续完善：** 仓库内新增一键 `gui_annotate_axis_grid`，自动完成准备视图、新截图识别红色正交 `DOTE` 轴网、逐方向点选、回读校验、安全停步和可选保存；T20 上已一键完成均匀 3×3 与非均匀 4×3 两图，并防重复标注。它还支持 `resume=True`：仅当一个方向已有完整原生标注时只补另一方向，已完整时直接返回而不点击。它仍依赖 `T20_HOST_GUI=1` 和真实前台 GUI，不等同于纯命令 `TAxisDim2p` 或任意图纸自动取点。**最新 MCP stdio 后续（2026-12-20）：** 已通过仓库自身的 `python -m t20_arch_mcp.server` 真实协议层跑通一条全链路：48 个工具中含 4 个 GUI 工具，`create_test_drawing` 自动选 T20 模板 → `create_custom_axis_grid` 建 6/6 条 → `gui_annotate_axis_grid(save=true)` 两方向原生标注 → `resume=true` 幂等返回 → 关闭后独立只读重开读回 16 个原生实体。同步修复 MCP 线程 COM 初始化、无活动文档时模板错选 T30、瞬态 COM 拒收；最新离线回归 **268 个 unittest 全部通过**。详见[兼容性更新](#兼容性更新2026-12-18社区反馈)、[T30 实测结果](#本机实测t30-v100-公测版--autocad-2022)、[T20 实测结果](#本机实测t20-v100--autocad-2022)、[T30 报告](docs/实测报告-T30V1.0公测-AutoCAD2022.md)、[T20 报告](docs/实测报告-T20V10-AutoCAD2022.md)与 [MCP E2E 截图](docs/evidence/t20-mcp-stdio-e2e.png)。

## 兼容性更新（2026-12-18，社区反馈）

贡献者在 **天正建筑 T30-Arch V1.0 Build241231 + AutoCAD 2024（24.3，64 位）**、独立空白图的当前会话里用 pywin32 / AutoLISP 报告了以下路径。**本机没有贡献者的 T30-Arch V1.0 Build241231 + AutoCAD 2024 环境，也没有重测历史基线 V2.0 Build250811 + AutoCAD 2022；本机先后在 T20 V10.0 + AutoCAD 2022、T30 V1.0公测版 + AutoCAD 2022 上独立测试。** 下表保留原始反馈和 T20 结果；T30 公测版的独立结果见下一节。三者不混作同一版本的证据。

| 能力 | 新接入的路径 | T30 + AutoCAD 2024 反馈 | 本机 T20 V10.0 + AutoCAD 2022 实测 |
|---|---|---|---|
| 读/写普通直墙左右宽 | 原始属性 `LeftWidth` / `RightWidth` / `TotalWidth`；`get_wall_width` / `set_wall_width`；另有通用 `wall_profile` / `change_wall_width` 与可选命令回退 | 6000×3000 居中墙总宽 300 → 250 → 200，句柄/长度/高度/实体数不变，一次撤销恢复 300；`TotalWidth` 不直接赋值 | `set_wall_width('FC', 220)` 通过：Left/Right 各 110、总宽回读 220、墙包围盒 Y 从 ±120 变为 ±110、实体数仍 1；一次撤销恢复 120/120/240 和 ±120 |
| 复制门窗后恢复宽度 | `refresh_opening_width`；`clone_from_template` 等副本在 Regen 后自动回写原 Width | 1120×2100 门：目标墙 `HoleArea` 0 → 2.35 m²，源墙仍 4.70；删副本后目标回 0。1500×1500 窗：目标墙 0 → 2.25 m² | 原生门 `173` 的 1120×2100；自动刷新副本 `174` 的 Width 回读 1120，目标墙 `HoleArea` 2.35 → 4.70；另用裸 `Copy` 的 `175` 复现目标仍为 4.70，调用 `refresh_opening_width('175')` 后变为 7.06 |
| 自定义间距轴网并标注 | `create_custom_axis_grid`：COM 建 `DOTE` LINE；原生 `TAxisDim2p` 失败时可自动使用普通 AutoCAD 兼容标注（默认开启，可关闭） | 24×15 m 样本得到 2 个 `TDbAxisLabelSet`、8 个 `TDbDimension2`；同进程 AutoLISP 驱动 | 8 条 `DOTE` LINE 创建并回读成功；原生 `TAxisDim2p` 两方向均报“选择无效, 重新选择!”。兼容回退生成 `T20-AXIS-COMPAT` 层 14 个 TEXT、8 个 CIRCLE、8 个 LINE；回读编号 1–4 / A–D 和间距 6000 / 5000，原生标注对象为 0 |
| 无鼠标车位编号 | `create_parking_spaces`（`TParkingSpace`）→ `number_parking_spaces`；先探测 `TParkingNumber` 再尝试 `TParkingNumber_C` | 给起终点、框选两角点并回车、给编号侧点，读到 5 个 `TDbText`；同一进程用 AutoLISP 读到 A001–A005 | 新建 30000 mm 样本得到 `POLYLINE × 12` + `BLOCKREFERENCE × 12`；实际命令为 `TParkingNumber`，新增 `TDBTEXT × 12`（模型空间 24 → 36），独立查询到 `PKNG-SIGN` 层 12 个文字；只核对类型、数量、图层和句柄，未读编号文字 |

### 本机实测：T30 V1.0 公测版 + AutoCAD 2022

2026-12-20 在真实桌面程序 **T30天正建筑软件 V1.0公测版 For Autodesk AutoCAD 2022**（安装目录 `C:\Tangent\TArchT30V1`）复测，与贡献者的 T30-Arch V1.0 Build241231 + AutoCAD 2024 仍是不同构建／AutoCAD 版本。以下直接调用仓库 Python 函数并经 pywin32/COM、现有命令传输执行；不是 MCP 协议层端到端。全部在自建的可丢弃临时图中进行，未写入用户原图。完整步骤、边界和证据链接见 [T30 实测报告](docs/实测报告-T30V1.0公测-AutoCAD2022.md)。

| 路径 | T30 V1.0 公测版 + AutoCAD 2022 本机实测 |
|---|---|
| 直墙宽度 | `TGWALL` 生成 `6000 × 3000` 居中直墙 `FD`，初始 `120/120/240`。`set_wall_width('FD',250)` 逐侧写 125，回读 `125/125/250`，Y 包围盒 ±120→±125；再设为 200 得 `100/100/200`、±100；一次 `_.U` 恢复 `125/125/250` 与 ±125，仍仅一个 `TDbWall` |
| 门窗同值回写 | `Tgdoor` 真实点击放置的默认 `900 × 2100` 原生门 `174`，源墙 `HoleArea=1.89`。`clone_from_template('174',…)` 自动刷新副本 `17A` 后墙体 `HoleArea=3.78`；裸 COM `Copy` 的 `17B` 仍使墙为 3.78，显式 `refresh_opening_width('17B')` 回写 Width 900 后墙为 `5.67`。保存、关闭、重开仍为 3 个 `TDbOpening`、墙体 `HoleArea=5.67` |
| 轴网与兼容标注 | `create_custom_axis_grid` 创建 `x=0/12000/24000`、`y=0/9000/15000` 共 6 条 `DOTE` LINE 成功；原生 `TAxisDim2p` 两方向均 `native_ok=false`、`TCH_AXIS_LABEL` 增量 0。默认 `plain_compat` 回退两方向均成功：各新增 `TEXT×5`、`CIRCLE×3`、`LINE×3`，最终普通标注合计 `TEXT 10 / CIRCLE 6 / LINE 6`；整体 `ok=true`，但 `annotation_native_ok_count=0`、`annotation_fallback_ok_count=2`。不是原生天正轴号或尺寸 |
| 车位新建与编号 | `create_parking_spaces([0,0],[30000,0])` 成功：新增 `POLYLINE×12`、`BLOCKREFERENCE×12`，模型空间 0→24，2.04 s。探测 `TParkingSpace`、`TParkingNumber` 可用，`TParkingNumber_C` 未注册；`number_parking_spaces` 使用 `TParkingNumber` 一次投递成功，新增 `TDBTEXT×12`、模型空间 24→36，2.92 s，独立查询到 12 个 `PKNG-SIGN` 层 `TDbText`。截图可见车位和编号图形；未程序化读取文字内容，不声称验证起始序号 |

本轮在 T30 实机还发现并修复了一个兼容回退验证缺陷：第一方向已创建全部 11 个普通标注实体，但 `Regen` 后立即读模型空间统计遇到瞬态 `RPC_E_CALL_REJECTED`，旧逻辑把该方向报成失败。现在只对瞬时忙错误退避重试**读取**，不重画已成功写入的图元；失败超过重试预算仍报部分失败。修复后用最终代码在全新临时图重跑，两方向 `fallback.ok=true`、`after_counts` 精确等于预期、`errors=[]`，模型空间最终 28 个实体：`LINE 12`（6 条轴线 + 6 条回退引线）、`TEXT 10`、`CIRCLE 6`。截图和逐项回读见 [轴网截图](docs/evidence/t30-axis-compat-verified.png)、[轴网 JSON](docs/evidence/t30_axis_compat_verified.json)。

**证据边界，也是使用限制：**

- 自动回写结果里的 `verified` 表示 **Width PUT、Regen、Width 回读成功**，插件函数本身不把任意预览面积或几何推测当宽度。本机额外由测试探针直接读取目标墙 `HoleArea`：T20 上为自动 `4.70 → 7.06` 中的显式刷新对照；T30 公测版上为刷新前后 `3.78 → 5.67`，且存盘重开保持。这些独立洞面积核对不是自动工具的常规返回值，也未覆盖其他门窗类型。
- `WallWidth` 是显式属性路径，不是缩放。两次 PUT 之间可能已有中间状态；本插件检查目标与初始状态、逐次回读、失败时尽量恢复并报告 `verified` / `partial` / `rollback`。反馈只证明了一次成功操作可整体撤销，未证明任意失败/超时后自动回滚一定成功。
- 墙厚命令 `TWallThick_C` 另列为**可选命令回退**：贡献者把四面墙完整放进视口、逐次给两个框选角点、空字符串结束并给目标宽度 240，命令报告选到 4 面，句柄保留、宽 300 → 240。它是前台命令输入，不是属性 PUT；本工具不擅自 `ZoomExtents` 或改墙，且在没有进程/版本依据的图上不自动启用。
- 复制回写只针对普通门窗、普通平行直墙的实测案例。整面带洞墙复制请把墙及附属门窗一次选入 `COPY`；单独复制墙再变换曾观察到门窗随副本移动，这类情况需要回到源图验证。弧墙、异形门窗、窗、整组复制、删除恢复、大图/非均匀场景均未覆盖。T30 公测版已验证单个默认门及两个副本经刷新后的存盘重开；T20 的既有结果不含重开验证。
- 轴网先尝试天正原生点路径，单轴输入不追加回车；批量给首末点后以空字符串结束排除选择。**本机 T20 V10 与 T30 V1.0 公测版实测原生批量路径对自建 `DOTE` 直线均失败**，因此 `create_custom_axis_grid` 默认 `plain_fallback=True`：仅对失败方向在独立层画普通 TEXT/CIRCLE/LINE，并逐个回读图层、文本和最终计数。此时 `ok=true` 表示兼容标注已验证，`native_ok=false`、`verified_by="plain_compat"`、`annotation_native_ok_count=0`；不是 `TDbAxisLabelSet` / `TDbDimension2`，也不是原生天正轴号。`plain_fallback=False` 可只走原生路径；独立 `annotate_axis_span` / `annotate_single_axis` 仍是原生路径。少于两轴的方向跳过并保留已建轴线，整体 `ok=false`、`partial=true`。
- 车位编号目前只按新增 `TDbText`/`TCH_TEXT` 数量验收；本机 T20 与 T30 公测版均看到编号文字实体，但未程序化读取实际字符串或断言从 A001 开始。编号内容、起始序号、选区边界靠工具输入和调用后人工核对。

**离线验证范围：** `python/tests/test_t30_feedback.py` 用假 COM / 假命令端口检查属性名与读写方式、单位换算、门窗宽度边界、整组复制请求顺序、回退、轴网输入与失败状态、兼容标注逐项回读、车位参数顺序，以及静默 PostCommand 的重试边界。本机真实 CAD 暴露并促使修复了以下缺陷：raw COM GET 标志错误、DOTE 实际类型 `AcDbLine` 与假件不一致、瞬态 `doc.Name` 读取失败抹掉已完成结果、兼容标注 Regen 后瞬态 RPC 拒绝导致误报失败、T20 命令名不同以及 `PostCommand` 被吞。旧组合上的“不可能”结论现收窄为“旧环境在该接口被报告前未找到纯属性路径”；历史记录保留在下方和[未实现功能](未实现功能.md)。

### 本机实测：T20 V10.0 + AutoCAD 2022

2026-12-18 在一台实际运行 **T20天正建筑软件 V10.0 For Autodesk AutoCAD 2022** 的机器上独立测试；不是贡献者的 T30 + AutoCAD 2024，也不是旧 V2.0 + AutoCAD 2022 基线。

以下均在可丢弃的独立临时图上完成，直接调用本仓库 Python 函数并经 `acad_conn._com` 进入真实 AutoCAD 进程；**没有经过 MCP 协议层，也未保存重开验证**。测试进程和临时图在交付前清理，保留下面的数值、[完整报告](docs/实测报告-T20V10-AutoCAD2022.md)和轴网[结果 JSON](docs/evidence/t20-axis-compat-result.json)。

**直墙宽度（仓库 `get_wall_width` / `set_wall_width`，pywin32/COM）。** 在 `TGWALL` 建出、句柄 `FC` 的居中直墙上：

- 动态名称解析得到 `LeftWidth` / `RightWidth` / `TotalWidth` 的 DISPID `2` / `3` / `31`。首次读取报“找不到成员”，定位为 `raw_com.py` 把 `DISPATCH_PROPERTYGET` 错写为 `1`；改为 `2` 后回读 `120 / 120 / 240`，包围盒 Y 为 ±120，`TCH_WALL` 查询仅 1 个实体。
- `set_wall_width('FC', 220)` 返回 `ok=true, verified=true, changed=true`，依次写入并回读 `LeftWidth=110`、`RightWidth=110`，Regen 后总宽 220；查询显示同一 `TDbWall`，包围盒 Y 缩为 ±110，实体总数仍 1。
- 执行一次 `_.U` 后重新读取：宽度 `120 / 120 / 240`，包围盒 Y 恢复 ±120，实体仍 1。这验证成功撤销；任意异常/超时下的自动回滚、偏心或弧墙、`TWallThick_C` 命令回退及存盘重开未在本机实测。
- 更早的进程内 AutoLISP 探针（句柄 `2CE`）独立读到 `120/120/240 → 100/120/220 → 100/100/200`，Regen 稳定，一次撤销恢复；脚本见 [T20 直墙宽度探针](repro/t20_wall_width_probe.lsp)。

**复制门窗后的宽度与开洞（`clone_from_template` / `refresh_opening_width`，pywin32/COM）。** 在临时图里用真实 `MC` 流程建 1120×2100 原生门，源对象句柄 `173`、类型 `TDbOpening`、图层 `WINDOW`：

- 源墙 `FC` 的 `HoleArea=2.35`。`clone_from_template('173', ...)` 创建副本 `174`，`opening_refresh.verified=1`、`failed=0`、`unavailable=0`，副本 Width 回读 1120，宿主墙洞面积自动变为 `4.70`。
- 为单独验证刷新而非拷贝本身，测试探针用裸 `Copy` 创建另一份门 `175`，宽度仍为 1120，但宿主墙 `HoleArea` 保持 `4.70`。随后调用 `refresh_opening_width('175')` 返回 `ok=true, verified=true, mutated=true`，Width 回读 1120，宿主墙洞面积变为 `7.06`。这把 Width 同值 PUT 与实际开洞刷新联系起来；自动回写工具的 `verified` 本身仍只核对 Width。
- 本机实测的是普通直墙/原生门及 `clone_from_template` 的自动刷新；未实测 `build_plan` 全流程、窗/异形门窗、偏心或弧墙、删副本恢复、失败回滚及存盘重开。

**自定义轴网与兼容标注（`create_custom_axis_grid`，pywin32/COM/命令行）。**

- 请求 `x_spacings=[6000,6000,6000]`、`y_spacings=[5000,5000,5000]`、`origin=(0,0)`：8 条 `DOTE` LINE 全部创建，逐条图层回读通过，图层计数 `0 → 8`。首个版本曾因标注后读取瞬态 `doc.Name` 被 COM 拒绝而把已完成轴网报告为失败；现改为安全读取并加回归测试。
- 原生批量标注两方向均 `ok=false, success=false`；AutoCAD 历史明确记录 `TAxisDim2p → 请选择起始轴线 → 请选择终止轴线 → 选择无效, 重新选择!`。因此 `native_ok=false`、`annotation_native_ok_count=0`，没有 `TDbAxisLabelSet` / `TDbDimension2` 产出。
- 默认兼容回退随后两方向均 `ok=true, verified=true`。每个方向新增 `TEXT × 7`、`CIRCLE × 4`、`LINE × 4`，均位于 `T20-AXIS-COMPAT` 层，最终合计 `TEXT 14 / CIRCLE 8 / LINE 8`；逐项回读文本为纵向 `1,2,3,4,6000,6000,6000`、横向 `A,B,C,D,5000,5000,5000`。整体 `ok=true`，回退成功数 2。截图中可见完整红色轴网、圆圈轴号与尺寸间距；证据见[截图](docs/evidence/t20-axis-compat.png)和[回读 JSON](docs/evidence/t20-axis-compat-result.json)。
- 这是**普通 AutoCAD 对象的兼容标注**，用于让 AI 自建轴网也有可读的轴号与间距；不冒充天正原生标注，不改写 `DOTE` 原生语义。未测试独立 `annotate_axis_span` / `annotate_single_axis` 在 T20 成功、其他构建、样式/比例适配、大图或存盘重开。

#### 2026-12-20 后续：仓库 GUI 选择层完成 T20 原生 3×3 轴网标注

ok-use 的高完整性桌面运行器直接附加真实 **T20 V10.0 + AutoCAD 2022**。在独立可丢弃图 `flow_axis_gui_01.dwg` 中调用本仓库 `create_custom_axis_grid(annotate=False, x_offsets=[0,6000,12000], y_offsets=[0,5000,10000])`，创建并回读 6 条 `DOTE` `AcDbLine`（`E7`–`EC`）。随后由同一仓库的 `gui_select.run_select_command` 发送真实键盘与鼠标输入，调用原生 `TMultAxisDim`，不是向命令行粘贴坐标。

- **竖向：** 物理屏幕点命中左右竖轴，回车不排除；生成原生轴号 **1、2、3**、`6000 + 6000` 链及四件尺寸。第一次调用 `typed_delta=1, total_delta=5`，工具正确报告 `ok=false`，因为目标为两个方向各一个轴号集，首轮只完成了一组，不能算整单成功。
- **横向：** 对已完成竖向的图重新预备视图，再重新截图取像素，点底轴与顶轴；第二次调用 `before total=11, typed=1 → after total=16, typed=2`，`total_delta=5, typed_delta=1, ok=true`；生成原生轴号 **A、B、C** 及 `5000 + 5000` 链和另四件尺寸。
- **最终保存与只读回读：** `save_drawing` 返回 `ok=true, saved=true`。独立调用交接采集得到模型共 16 件：`AcDbLine × 6`、`TDbAxisLabelSet × 2`、`TDbDimension2 × 8`，原生标注均在 `AXIS` 层，没有 `T20-AXIS-COMPAT` 回退对象；独立 count 与 GUI 返回的 `typed=2` 一致。交付证据中的 DWG 副本随后在 CAD 以只读方式重新打开，再次读到完全相同的类型计数以及 `DOTE 6 / AXIS 10` 分层；文件 SHA-256 为 `fe477c25cd083f573ae7e0a4f8b5bc85bde9d35e26fc6fe26c993743c0022d66`。轴号文字从清晰截图人工读取，未通过 COM 提取字符串。

![T20 V10 + AutoCAD 2022：最大化、居中后可见完整的原生 3×3 轴号与尺寸](docs/evidence/t20-okuse-gui-final.png)

证据：[完整成图截图](docs/evidence/t20-okuse-gui-final.png)、[保存的最终 DWG 副本](docs/evidence/t20-okuse-gui-final.dwg)、[只读重开回读](docs/evidence/t20-okuse-reopen-readback.json)、[第二方向 GUI 返回](docs/evidence/t20-okuse-gui-final-second-direction.json)、[最终独立回读](docs/evidence/t20-okuse-native-axis-complete.json)、[首轮部分范围保存回读](docs/evidence/t20-okuse-native-axis-click.json) 与 [原始 DOTE 线回读](docs/evidence/t20-okuse-raw-dote-lines.json)。早期 `okuse_trial_01.dwg` 仅部分范围，保留为历史证据，不是最终结果。

**新工具与边界。** `gui_prepare_view(zoom_factor=0.8, maximize=True)` 将 CAD 最大化、居中、缩放并确认前台，下一次动作必须重新截图；`gui_select_command` 接受显式 `screen_points`（物理屏幕像素）或 `screen_label_points`，避免在 T20 用文本 `ZOOM` 后沿用失效的视口换算。一次调用只做一个方向；整体 `ok=true` 仍只表示本次实体增量达到预期，两个方向是否完整须结合独立读数和图纸。二者属于可选 GUI 能力门控（`T20_HOST_GUI=1`），默认不注册。上层测试驱动用 ok-use/PIL 找线取点并逐方向调用，仓库没有内置任意图纸的自动取点器；生产界面若被遮挡或 DPI/前台不正确，仍可能失败。框选拖拽编排没有并入本轮可用功能，未验证其可靠性。`create_custom_axis_grid` 的纯文本 `TAxisDim2p` 自动路径及普通回退保持原状，未由本次 GUI 成功冒充修复。

#### 2026-12-20 再后续：仓库内置一键 `gui_annotate_axis_grid` 与单方向续跑

上一段记录的是逐方向手工编排阶段。此后新增可选工具 **`gui_annotate_axis_grid(zoom_factor=0.8, maximize=True, save=False, resume=False)`**，把准备视图、GDI 新截图识别红色轴网、少量匹配校验、两方向真实 `TMultAxisDim` 点选、独立类型回读与安全停步接入仓库；上层不再自己写取点和两方向循环。

- **均匀 3×3：** 独立图 `night_grid_01.dwg` 的 6 条红色 `DOTE` 线经一次调用完成竖向点击 `[[646,727],[1351,727]]` 与横向点击 `[[1088,430],[1088,730]]`。两方向分别得到 `typed_delta=1,total_delta=5`；最终 `ok=true,outcome="completed",partial=false,saved=true`，回读 `AcDbLine × 6、TDbAxisLabelSet × 2、TDbDimension2 × 8`，无普通兼容标注。对同一已标图再次调用，在开始前返回 `ok=false,stage="precondition",outcome="not_started"`，拒绝重复标注且不发送点击。
- **非均匀 4×3：** 另一独立图 `night_grid_02.dwg`（x=0/3000/9000/15000、y=0/4000/9000，7 条 `DOTE` 线）同样一次调用完成两方向，最终 `ok=true,saved=true`，回读 `AcDbLine × 7、TDbAxisLabelSet × 2、TDbDimension2 × 8`；截图中竖向轴号 1–4、横向 A–C 双端完整，总尺寸与分尺寸正确。两份保存的图随后都以只读方式重新打开，类型、数量与图层独立回读一致。
- **停步与保存边界：** 开始前要求当前图由本工具拥有、已有竖向/横向轴线至少各两条、均为正交直线，且尚无原生轴号集；竖向未达预期就停止，不改横向；只有最后两个方向都验证成功，`save=true` 才保存。竖向已成功而横向失败会返回 `partial=true`，保留现场，不自动重试或回滚。它只处理当前视图中可识别的红色 `DOTE` 正交轴网，不是任意样式、比例、遮挡、代理对象或大图的通用识别器；仍未启用框选拖拽，也未做 MCP 协议层端到端。`create_custom_axis_grid` 的原生文本命令/兼容回退默认行为不变。
- **续跑与幂等：** 默认 `resume=False` 仍拒绝已有原生轴号集的图，防重复。传 `resume=True` 时，工具只读回 `AXIS` 层原生轴号集与 `TDbDimension2` 包围盒，以“尺寸覆盖网格跨度、位于对应方向外侧”判断方向，不依赖线条宽高比。仅一个方向完整（1 个轴号集、4 个同方向尺寸）时，只点击缺失方向并最终再回读；两方向已完整时返回 `outcome="already_complete", saved=false`，不发新点击或保存；标签数/层异常、内部或歧义尺寸、残缺半成品、几何类型异常都停步，不盲补。本机实测 `resume_grid_01.dwg` 竖向已完成，一次续跑只点横向，最终 `AcDbLine 6 / TDbAxisLabelSet 2 / TDbDimension2 8`，保存后关闭重开独立回读一致；再次调用幂等。反向“仅横向完成→补竖向”以离线假件测试覆盖，未另做该方向的实机图。

实机证据：[均匀 3×3 截图](docs/evidence/t20-okuse-oneclick-3x3.png)、[3×3 结果 JSON](docs/evidence/t20-okuse-oneclick-3x3.json)、[均匀 3×3 DWG](docs/evidence/t20-okuse-oneclick-3x3.dwg)、[非均匀 4×3 截图](docs/evidence/t20-okuse-oneclick-4x3.png)、[4×3 结果 JSON](docs/evidence/t20-okuse-oneclick-4x3.json)、[非均匀 4×3 DWG](docs/evidence/t20-okuse-oneclick-4x3.dwg)、[两图只读重开回读](docs/evidence/t20-okuse-oneclick-reopen-readback.json)、[续跑结果 JSON](docs/evidence/t20-okuse-resume-result.json)、[续跑后幂等返回](docs/evidence/t20-okuse-resume-already-complete.json)、[续跑保存后重开回读](docs/evidence/t20-okuse-resume-reopen-readback.json)、[续跑完成截图](docs/evidence/t20-okuse-resume-complete.png)。轴号文字由清晰截图人工辨读；COM 回读核验原生类型、数量、图层与句柄。

#### 2026-12-20 最终：插件自身 MCP stdio 全链路（真实 T20）

使用 ok-use 高完整性 Python 的 MCP SDK，以 `stdio_client` 启动仓库自己 `python -m t20_arch_mcp.server`（`T20_HOST_GUI=1`，`PYTHONPATH=python`），真实完成 `initialize → list_tools → create_test_drawing → create_custom_axis_grid → gui_annotate_axis_grid → resume → close_test_drawing`。`list_tools` 返回 **48** 个工具，含 `gui_annotate_axis_grid`、`gui_prepare_view`、`gui_click_targets`、`gui_select_command`。

- **新建与选型：** 从旧临时图关闭后的无活动文档状态调用 `create_test_drawing(save_path=...)`，返回 `template_used=C:\Tangent\TArchT20V10\SYS24x64\ACAD.DWT`（不再错误选到 T30）；`create_custom_axis_grid(origin='0,0', x_offsets=[0,6000,12000], y_offsets=[0,5000,10000], annotate=False, plain_fallback=False)` 返回 `ok=true`，6/6 条 `DOTE` 直线均在 `DOTE` 层，句柄 `351`–`356`。
- **GUI 原生标注：** 首次 `gui_annotate_axis_grid(zoom_factor=0.8, maximize=True, save=True, resume=False)` 返回 `ok=true, outcome="completed", stage="complete", partial=false, saved=true`。竖向与横向各完成一次 `TMultAxisDim`，`typed 0→1→2`、`total 6→11→16`、每次 `total_delta=5`；最终回读 `AcDbLine×6 / TDbAxisLabelSet×2 / TDbDimension2×8`，全部原生标注在 `AXIS` 层。再次传 `resume=True, save=False` 返回 `ok=true, outcome="already_complete", resumed=false, saved=false`，无新点击或输入。
- **保存后独立重开：** 关闭临时图后由独立 COM 验证脚本重新打开保存的 DWG，读回 `ModelSpaceCount=16`、类型计数 `AcDbLine 6 / TDbAxisLabelSet 2 / TDbDimension2 8`、图层计数 `DOTE 6 / AXIS 10`，然后关闭，`ok=true`。文件 SHA-256 为 `8d2615dbc7def597a1029a2a09b12aae02de6455553465e4bf5ff6d7a2ed820c`。截图 SHA-256 为 `0f13622e1286876603e1db4de821a8c0b8bf583ce4a348525c45fbabca0f235b`。
- **本轮修复：** MCP 工作线程调用 `gui_select`/`gui_axis` 时不再直接跨线程 attach COM，而是经专用 STA `_com` 获取窗口目标；无活动文档时改用 `app.Caption`/应用信息选择模板；`axis_grid` 对新建图异步初始化的图层读写、AddLine、Handle/Layer 回读、Regen 和计数读取加入有界瞬态 RPC 重试，仍让真实错误失败。
- **回归：** ok-use Python 全量 `unittest discover -s python\tests -p 'test_*.py' -q`（`T20_HOST_GUI=0`）实际 **Ran 268 tests in 19.591s OK**；聚焦相关模块 **104 tests in 15.118s OK**。证据：[最终 MCP stdio 截图](docs/evidence/t20-mcp-stdio-e2e.png)、[完整协议调用结果/幂等返回](docs/evidence/t20-mcp-stdio-e2e.json)、[保存重开只读回读](docs/evidence/t20-mcp-stdio-reopen-readback.json)；保存的 DWG 副本位于 `docs/evidence/t20-mcp-stdio-e2e.dwg`（按仓库规则由 `.gitignore` 忽略，不随 Git 分发）。

![插件自身 MCP stdio 在 T20 上完成原生 3×3 轴网标注](docs/evidence/t20-mcp-stdio-e2e.png)

这是真实 stdio MCP 协议层的轴网全链路；**尚未在 DSH 前端里从插件菜单或聊天触发同一流程**，也没有把墙、门窗、车位一起串成单条端到端流程。框选拖拽、任意样式/比例/大图识别、自动回滚仍未并入；当前仍要求真实桌面、前台 AutoCAD/T20 和 `T20_HOST_GUI=1`。

**车位新建与编号（`create_parking_spaces` / `number_parking_spaces`，pywin32/COM/命令行）。**

- `parking.create_parking_spaces([0,0], [30000,0])` 返回 `ok=true`：模型空间 `0 → 24`，新增 `POLYLINE × 12`、`BLOCKREFERENCE × 12`，耗时 `2.02 s`。
- `_.ZOOM _E` 后，`number_parking_spaces([-100,-100], [29000,5400], [15000,-1000])` 返回 `ok=true, success=true`，实际命令为 **`TParkingNumber`**（T20 未注册 `_C` 变体）；新增 `TDBTEXT × 12`，模型空间 `24 → 36`，耗时 `2.48 s`。只读查询独立读到 `PKNG-SIGN` 层 12 个 `TDbText`，句柄 `132`–`13D`，但未提取文字内容，故不断言编号从 A001 开始或逐一正确。
- 此前同一路径遇到首轮 `PostCommand` 未执行（模型无变化、`dispatch_accepted=false`）；重新 `getcname` 探测并以新 COM 调用重发后第二轮成功。`parking.number_parking_spaces` 显式启用 `retry_unaccepted=True`，最多三轮，其他命令默认不重试。`_C` 变体、其他规格、编号内容、不同选区、存盘重开、大图及打印未实测。

## Verified capabilities

Historical baseline, measured end-to-end on **T30天正建筑 V2.0 (Build250811)** + **AutoCAD 2022 (`24.1s`)** before the new feedback.
Every row below was confirmed by an actual entity-count increase in a live drawing.

| Capability | Command | Verified object | Status |
|---|---|---|---|
| 墙体 wall | `HZQT` | `TDbWall` | ✅ |
| 门窗 door / window | `MC` | `TDbOpening` | ✅ |
| 轴网 axis grid | `HZZW` | 8–12 axes, `LINE` on `DOTE` | ✅ |
| 轴网标注 axis annotation | `ZWBZ` | `TDbAxisLabelSet` + `TDbDimension2` | ✅ |
| 尺寸标注 quick dim | `TQuickDim` | `TDbDimension2` | ✅ `ALL` + 尺寸线位置 |
| 尺寸标注 point dim | `TDimMP` | `TDbDimension2` | ✅ 两点 + 尺寸线位置 |
| 房间名称/面积 room label | `TUpdSpace` | `TDbSpace` | ✅ 自动带名称与面积 |
| 柱子 column | `TGColumn` | `TDbColumn` | ✅ |
| 楼梯 stair | `TLStair` | `TDbLineStair` | ✅ |
| 阳台 balcony | `TBalcony` | `TDbBalcony` | ✅ |
| 楼板 slab | `TSlab` | `TDbSlab` | ✅ 可指定板厚 |
| 房间 room | `TUpdSpace` | `TDbSpace` | ✅ 需闭合墙体 |
| 天正文字 Tianzheng text | `TText` | `TDbText` | ✅ |
| native line / circle / text | `LINE` `CIRCLE` `TEXT` | AcDb entities | ✅ |
| query / count / save / zoom / diagnose | — | — | ✅ |

**Not automated** (honest scope):

| Capability | Why not |
|---|---|
| 轴网 `HZZW`（仅“PC2T20”分支时） | 同一命令会走两条分支：`请选择插入点`（可自动）或 `PC2T20 选择需要转化的图元`（要求选取图元，坐标无效）。分支由天正轴网数据状态决定，命令行无法选择 |
| 改墙厚（旧组合的几何绕行） | V2.0 Build250811 + AutoCAD 2022 上猜测命令输入曾把 4 面墙删到 0；`ScaleEntity` 同时改长度，非均匀 `TransformBy` 被拒。这些失败不再用来否定其他版本的显式宽度属性，见上方兼容性更新 |
| 图层管理器 `TCGL` | Pure UI command; creates no entity, so it cannot be verified by count |

---

## Instruction reference (原子指令)

Every instruction below is **independent and composable** — nothing is a canned
"generate a whole house" preset. You draw a plan by issuing them in order, exactly
like a drafter would.

### 轴网 / 标注

| 指令 | 作用 | 生成对象 |
|---|---|---|
| `在 0,0 画轴网` | 按天正当前轴网数据生成轴网 | `LINE`（`DOTE` 层） |
| `轴网标注 0,900 7800,900` | 给首末轴线加轴号与轴间尺寸 | `TDbAxisLabelSet` + `TDbDimension2` |
| `快速标注 0,-1500` | 选全部对象做外部尺寸 | `TDbDimension2` |
| `逐点标注 0,0 8000,0 0,-1500` | 两点之间加尺寸 | `TDbDimension2` |

### 墙体（逐段绘制）

| 指令 | 作用 |
|---|---|
| `从 0,0 到 8400,0 画一堵墙` | 画一段墙（外墙的一个边） |
| `从 0,3000 到 8400,3000 画一堵墙` | 画内隔墙；天正会自动把被穿过的外墙切断 |
| `画墙 0,0 8400,0 8400,6300 0,6300 0,0` | 一次画闭合墙环（末点重复起点 = 自动闭合） |

### 门窗 / 构件

| 指令 | 作用 |
|---|---|
| `在 1200,0 开一个宽 1000 高 2100 的门` | 在墙上开门（宽度/高度经对话框设置） |
| `在 3000,0 开一个门槛高 100 的门` | 门/窗可分别指定 宽 / 高 / 门槛(台)高 |
| `在 4000,0 开一个宽 1800 高 1500 的窗` | 在墙上开窗 |
| `门窗表 在 0,-3000` | 生成门窗明细表（需已有门窗） |
| `插入 A3 图框 在 -2000,-12000` | 插入图框（A0~A4 可选） |
| `填写图框 名称=示例住宅楼 图号=建施-01 比例=1:100` | 填写标题栏属性（24 个字段） |
| `排版` | 把图框外的全部内容整体缩放平移进图幅（右侧留给标题栏） |
| `扫描模板` | 列出可当天正模板用的对象（墙/门窗/柱/楼梯）及句柄、尺寸 |
| `实体分类` | 按天正原生类名统计对象，给出每类样本句柄 |
| `插入门窗助手` | 生成门窗点击清单 + 在图上画**可捕捉**锚点，用户点一遍即可 |
| `开工前检查` | 动手前先解析需要哪些组件，把「我能造」和「需要你建」分开告知 |
| `套版` | 分区排版：平面缩放进左侧，门窗表/说明按原尺寸排在右侧，右下留标题栏 |
| `在 0,0 画一根柱子` | 插入天正柱 |
| `在 5400,1800 到 8100,4500 画一部楼梯` | 画双跑/直线楼梯 |
| `画阳台 0,0 2000,0 2000,1000 0,1000` | 画阳台 |
| `画楼板 0,0 8400,0 8400,6300 0,6300，板厚 120` | 画楼板（可指定板厚） |
| `画台阶 90000,0 93000,0` | 台阶（两点定宽度与方向） |
| `坡道 102000,0` | 坡道（一次插入） |
| `任意坡顶 0,0 8000,0 8000,6000 0,6000，坡度 30` | 任意坡顶（消耗一条封闭多段线） |
| `画剖面墙 12000,0 12000,3000` | 剖面墙（双线） |
| `双线楼板 12000,3000 14000,3200` | 剖面双线楼板（可指定板厚，默认 200） |

### 房间

| 指令 | 作用 |
|---|---|
| `搜索房间，标注位置 4200,1500` | 搜索全部封闭区域并标注**名称 + 面积**（一次标注所有房间，不必逐间调用） |

### 文字 / 几何 / 文档

| 指令 | 作用 |
|---|---|
| `在 0,-3000 写天正文字 平面图` | 天正文字 |
| `从 0,-5000 到 5000,-5000 画一条线` / `在 3000,-4000 画半径 800 的圆` | 原生图元 |
| `标高标注 0,-2000` | 插入标高符号（可省略方向点，自动取上方 600） |
| `图名标注 4200,-5200` | 插入图名 |
| `统计墙的数量` / `列出所有天正实体` | 查询 |
| `保存图纸` / `缩放全图` | 文档操作 |
| `导出DXF` | 另存为 DXF（任何 CAD 可打开；不需要打印设备） |
| `图框清单` | 只读列出每个图框的标题栏字段、矩形与框内实体数 |

### 组合示例（逐条指令，非预设）

```
在 0,0 画轴网
轴网标注 0,900 7800,900
从 0,0 到 8400,0 画一堵墙
从 8400,0 到 8400,6300 画一堵墙
从 8400,6300 到 0,6300 画一堵墙
从 0,6300 到 0,0 画一堵墙
从 0,3000 到 8400,3000 画一堵墙        # 内隔墙，天正自动切断外墙
搜索房间，标注位置 4200,1500           # 两个房间一次标注完
在 1200,0 开一个宽 1000 高 2100 的门
在 4000,0 开一个宽 1800 的窗
快速标注 0,-1500
```

Measured 8/8: 7 walls (4 exterior segments + the interior wall splitting them),
2 rooms, 2 openings.

## 插入门窗：旧环境为何要点鼠标，以及新的复制回写路径

**2026-12-18 更新：** 贡献者在 T30 V1.0 Build241231 + AutoCAD 2024 上发现，`IComOpening.Width` 可读可写；新副本用同一个 Width PUT 回写并 Regen 后，目标墙确实新增洞口。这取代了“复制后墙永远不开洞”的旧结论，详见上方兼容性更新。下面是旧环境 V2.0 + AutoCAD 2022 的历史观察，仍可用来说明为什么早期实现选择半自动，而不再是新版功能的禁用理由。

在旧环境的当时验证中，下面四条路未得到可开洞的副本：

| 尝试 | 结果 |
|---|---|
| COM 复制已有门窗（模板克隆，未回写 Width） | 外观正确，**墙仍为 0 洞** |
| 把复制出的门窗 `Move` 到墙轴心线（未回写 Width） | 图形对齐，墙仍是实心 |
| `TValidOp`（门窗检查） | 无效，输入 `ALL` 后触发 `PLAY` |
| 调 `tch_kernal.arx` 的 `insertIntoWall` | 进程外加载失败；符号非标准导出 |

旧测试中给 `MC` 坐标被当成命令报“未知命令”；现在已有“复制现有普通门窗 + Width 回写”的替代路径。下面的人工 MC 流程保留给缺模板、需要新造型或自动刷新未通过校验的场景。

所以做成了半自动：`插入门窗助手` 算好每个插入点（落在**墙轴心线**上），在
`AUX-OPENING` 图层画**可捕捉锚点**（短线的中点 + POINT 节点），用户开 MID/节点
捕捉后按序号点一遍，再用 `verify` 核对。

完整步骤与踩坑记录见 [docs/插入门窗指南.md](docs/插入门窗指南.md)。

## Using it from an AI tool that can drive a mouse

The server is a plain MCP stdio process, so any MCP host can talk to it — DSH, or a
desktop assistant that can also move a pointer (Doubao's PC client, for instance).
The only difference is the capability tier:

| Host | Tools | What it can do |
|---|---|---|
| stdio only (a chat/API client) | 30 | build walls, doors, axes, rooms, dimensions, plot to PDF |
| with desktop control, `T20_HOST_GUI=1` | 32 | everything above, plus select-type commands that need real clicks |

A GUI host is simply more comfortable to work in: it can answer Tianzheng's own
dialogs and pick entities on screen instead of asking the user to do it by hand.
That is also why `capability_report` tells a GUI-less host, in so many words, to
consider driving this plugin from an AI tool with GUI control.

### 给 DSH 用户的提示语（初次使用 / 想更顺手时）

**2026-12-18 范围收窄：** 车位编号、单轴标注（`TAxisDimp`）和自定义轴网批量标注（`TAxisDim2p`）已有新接入的无鼠标专用工具；它们与通用 `run_command` 的历史限制应分开看。下列是通用命令/尚无已验证无鼠标路径的场景，不能因此推断其他天正版本也无法编程：
半径标注 `TDimRad`、直径标注 `TDimDia`、面积统计 `TCountArea`、填充面积
`THatchArea`、文字加框 `TTextAddFrame`、车位编号 `TParkingNumber`、
房间排序 `TSortSpace`、墙体分段 `TPartwall`、单轴标注 `TSingleAxisDim`、
轴网标注 `TMultAxisDim`。

所以本插件对宿主 AI 有一条固定话术（`capability_report` 返回的 `user_hint_zh`，
纯文本宿主跑选择类命令时也会随结果一起带回）。宿主应在**第一次会话**、以及
**第一次遇到选择类命令点不动**时，把这句话转述给用户，之后不要反复重复：

> 提示：用通用 run_command 跑半径/直径标注、面积统计、填充面积、文字加框、房间排序、
> 墙体分段等选择类命令时，可能仍会停在“选择对象”，此时需要图形界面点选。
> 车位编号、单轴标注、自定义轴网已有专用无鼠标工具，优先用它们；兼容性按天正版本和实例探测。
> 如果想让更多选择类命令更顺手，可由具备桌面 GUI 控制能力的宿主接管点选。

用户追问“那我具体该怎么操作”时，把下面这段（`user_steps_zh`）原样给他：

> 具体操作分三步，不用重画：
> 1. 先在当前环境里把能做的做完：轴网、墙体、房间、门窗、图框、表格、导出、查询
>    这些都不需要鼠标，直接用就行。
> 2. 做到要点选的那几类命令（半径/直径标注、面积统计、填充面积、文字加框、
>    房间排序、墙体分段、单轴标注、车位编号）之前，先把这张图存盘（save_drawing），
>    然后停手。
> 3. 打开豆包 PC 客户端（或任何能自己截屏、点鼠标的 AI 工具），把这张 dwg 的完整
>    路径发给它，说“接着把剩下的标注/统计补上”。它在同一个 CAD 里点完，你把结果
>    拿回来继续做后面的命令行部分。
> 注意：同一张图不要让两个 AI 同时操作，会互相抢 CAD 的焦点和命令行。

判断一个宿主到底能不能干这些活，只看两件事（账户是谁无关）：它有没有截图 / 点击 /
按键这类工具；`capability_report` 里的 `host_gui` 是不是 `true`。

### 交接清单：`handoff_to_gui_host`

纯文本宿主（DeepSeek/DSH）做完轴网、墙体、房间这些之后，**停手前调一次**
`handoff_to_gui_host`，插件会算好一份可以直接照单执行的清单：

```json
{"pending": [
  {"kind": "radius_dim"},
  {"kind": "面积统计", "handles": ["2D2"]},
  {"kind": "hatch_area", "points": [[6300, -2200]]}
]}
```

`kind` 支持 `radius_dim / diameter_dim / area_stat / hatch_area / text_frame /
room_sort / wall_split / axis_label / parking_number`，中文写法（半径、面积、填充、
加框、分段、单轴、车位）也认。除了 `kind` 别的都可以不给。

返回里最有用的是 `handoff_text`，长这样：

```
# 交接清单（给带 GUI 的 AI 执行）

图：C:\tmp\样图.dwg
现有实体：TDbWall 2 / TDbSpace 1 / AcDbCircle 1 / AcDbArc 1 / ...

已完成（插件按类型判定，仅供参考）：
- 天正表格（面积统计 / 填充面积）：1 个（TDbSheet）

待办（照单执行，别动其他实体）：
1. 半径标注　命令 TDimRad
   目标句柄：1D、1E
   点选对象用这些点：10136.4,6236.4｜12995,6445
   尺寸线位置：11300,5600
   预期实体增量：1
...
```

几处细节：

- **点选点一定落在对象上**：圆/弧取 45° 圆周点，线取中点，其余取中心——不是包围盒
  正中那种"看着像、点不到"的坐标。
- **命令要的点位也给了**：尺寸线位置、表格插入点（放图形正下方、与左边缘对齐，多张表
  自动往下错开 3400 世界单位）、墙体分段的两个基线点。
- **目标句柄按类型自动挑**，也能自己指定；图里根本没有这类对象时，`note` 会直接说
  "先在纯文本侧把这些画出来"。
- **已完成是类型级判断**：有 `TDbSheet` 就认为已有统计表、有 `TDbRadiusDim` 就认为
  已有半径标注。注意天正的**半径和直径标注产出的是同一个类型**（`TDbRadiusDim`），
  只能靠数量推断（≥2 个才认为两种都做了），`already_looks_done` 只做提醒，不替你下结论。
- `out_path` 给了就顺手把清单写成 `.md`（例如 `docs\交接清单.md`），方便直接贴给
  下一个 AI。
- 这个工具**只读图、不画东西**，所以纯文本宿主也能用，不需要 `T20_HOST_GUI=1`。

### 这 8 类功能的验收样图

`docs\GUI功能验收样式图.dwg`（源图）+ `docs\GUI功能验收样式图.png`（成图截图）
是 `repro\gui_style_drawing.py` 跑出来的样板：轴网、墙体、房间、房间排序、
面积统计表、圆+半径标注、弧+直径标注、填充+填充面积表、文字加框、单轴标注、
墙体分段，一条命令一次点击，跑完 11/11 通过（脚本自己核对实体增量）。

```powershell
python repro\gui_style_drawing.py            # 建图 + 截图 + 导 PDF
python repro\gui_style_drawing.py --no-pdf   # 只建图 + 截图
```

注意：PDF 导出走的是 AutoCAD 核心打印，**天正自定义对象（TDbWall/TDbSpace/
TDbSheet/TDb*Dim）不会出现在 PDF 里**（轴网、圆、填充、原生文字会）。要出正式
图纸，请在 CAD 里用天正自带的打印/输出，或者先 `TExplode` 分解再打。

## Install

This package is distributed via Git, not npm.

### Option A — DSH Desktop plugin manager (recommended)

**Settings → Plugins → Install**, then paste:

```
Yzm889/TianZheng-ai-plugin
```

### Option B — `dshpub` CLI

```bash
npx dshpub add Yzm889/TianZheng-ai-plugin --ref <40-char-commit>
```

`--ref` pins an exact commit; omit it to track `main`.

> **`dshpub` needs a `dsh` executable on `PATH`.** It shells out to
> `dsh plugin add <spec>` at the end, and the desktop build does **not** put `dsh`
> on `PATH`. If you see `spawn dsh ENOENT`, use Option A instead — the clone and
> validation already succeeded at that point, only the registration step failed.

### Option C — from a local clone

```bash
git clone https://github.com/Yzm889/TianZheng-ai-plugin
dsh plugin add ./TianZheng-ai-plugin
```

Then **fully quit and reopen DSH**. Tools appear as `mcp__t20_arch__*`.

The launcher finds a Python that already has `pywin32` and `mcp`, or builds a private
venv under `%LOCALAPPDATA%\dsh-t20-arch` on first use.

### If `github.com:443` is unreachable

In some networks (commonly mainland China) plain HTTPS to `github.com` is reset while
`ssh.github.com:443` stays reachable. `dshpub` clones over HTTPS, so it fails with:

```
fatal: unable to access 'https://github.com/...': Failed to connect to github.com:443
```

Check the two paths separately — they really do differ:

```powershell
Test-NetConnection github.com      -Port 443   # often False
Test-NetConnection ssh.github.com  -Port 443   # often True
```

Route HTTPS GitHub URLs over SSH instead:

```bash
git config --global url."git@github.com:".insteadOf "https://github.com/"
```

This rewrites every `https://github.com/...` clone to `git@github.com:...`. It requires
your SSH key to be authorized on GitHub (`ssh -T git@github.com` should greet you).
Add this to `~/.ssh/config` if port 22 is also blocked:

```
Host github.com
    Hostname ssh.github.com
    Port 443
    User git
```

With both in place, `git ls-remote https://github.com/Yzm889/TianZheng-ai-plugin.git`
succeeds and `dshpub` can fetch the repository.


## End-to-end example (27 instructions, all measured)

A complete A3 sheet built entirely from instructions on one drawing:

```
在 0,0 画轴网
轴网标注 0,900 4800,900
画墙 0,0 9000,0 9000,6600 0,6600 0,0
从 0,3000 到 9000,3000 画一堵墙
从 5000,3000 到 5000,6600 画一堵墙
在 1500,0 开一个宽 1000 高 2100 的门
在 2000,3000 开一个宽 900 高 2100 的门
在 6500,0 开一个宽 1800 高 1500 的窗
在 9000,4500 开一个宽 1200 高 1500 的窗
在 5800,3600 到 8600,6200 画一部楼梯
画阳台 0,0 2000,0 2000,1200 0,1200
画楼板 0,0 9000,0 9000,6600 0,6600，板厚 120
搜索房间，标注位置 3000,1500
快速标注 0,-1500
墙厚标注 0,-600 0,1200
标高标注 4500,-2500
图名标注 4500,-4200
剖切符号 4500,7200 4500,8400
索引图名 10000,-2500
剖切索引 4500,7200 1200,7200 4500,8600
箭头引注 3000,-900 3000,-1500
引出标注 6500,3000 7600,3900 7600,4100
多行文字 施工说明 在 10000,-4000
门窗表 在 10500,3000
新建表格 10500,0
插入 A3 图框 在 -3000,-11000
填写图框 名称=示例住宅楼 图号=建施-01 图别=建筑施工图 比例=1:100 设计=张工 日期=2026
```

Result (verified by entity histogram, 55 objects):

```
10 TDBWALL · 4 TDBOPENING · 2 TDBLINESTAIR · 2 TDBBALCONY · 1 TDBSLAB
5 TDBSPACE · 7 TDBDIMENSION2 · 1 TDBAXISLABELSET · 8 axis LINE
1 TDBSYMBELEVATION · 1 TDBDRAWINGNAME · 1 TDBSYMBSECTION
1 TDBSYMBDRAWINGINDEX · 1 TDBSYMBINDEXPOINTER · 1 TDBSYMBARROW
1 TDBSYMBMULTILEADER · 2 TDBSHEET · 1 TDBMTEXT · 2 BLOCKREFERENCE(图框)
```

26 of 27 succeeded on the first pass; the one failure was 轴网标注 pointed at x=8400 while the
default grid only reaches x=4800 — after using the real axis coordinates it succeeded too.

**Layout:** run `排版` afterwards and the whole content is scaled and moved into the frame's usable
area (the right-hand strip is reserved for the title block). Measured: 31 entities scaled 0.44x,
final content box exactly inside the usable area (`inside: True`). Note that scaling changes the
plotted scale — a 9 m plan at 1:100 really is small on an A3 sheet.

## Prerequisites

- **Windows** (COM + Win32 input simulation are Windows-only)
- **AutoCAD + T20/T30 天正建筑**, started so that Tianzheng's ARX modules are loaded
- AutoCAD must run as the **same Windows user** as DSH, at the **same elevation**
- To reuse your own Python: `setx T20_ARCH_PYTHON "E:\your-venv\Scripts\python.exe"`

#### Foreground handling

Windows delivers `SendInput` keystrokes only to the **foreground** window, so drawing
commands need AutoCAD in front. The plugin now brings AutoCAD forward itself (a plain
foreground change, no minimise/restore flash) before a drawing command — verified
working even when another window was active at call time. Read-only work never does
this.

Set `T20_ALLOW_FOCUS_STEAL=0` if you do not want the plugin activating AutoCAD at all;
in that case drawing commands will return a clear "click the drawing area" error
instead of typing into nothing. A computer-use plugin (e.g. `wincu`) is still handy
for the agent, but it is no longer required.

---

## Quick start

```
1. get_active_document       → confirm the COM bridge is attached
2. check_tianzheng_loaded    → confirm tch_kernal.arx is loaded     (do not skip)
3. create_test_drawing       → a NEW drawing this server owns, so your real drawings are safe
4. natural_language("在 0,0 画轴网")
5. natural_language("从 0,0 到 7000,0 画一堵墙")
6. natural_language("在 1000,0 开一个宽 900 的门")
7. natural_language("统计墙的数量")
```

Each call returns the entity delta as proof, e.g. `已执行 MC，TCH_OPENING +1。`

---

## Tools (33 stdio / 35 with T20_HOST_GUI=1)

The authoritative, always-current tool list is what the MCP server advertises at
runtime (call `list_capabilities` / `capability_report`). The hand-written table
below is a curated subset for humans.

### Connection & drawings
| Tool | What it does |
|---|---|
| `get_active_document` | AutoCAD version, active drawing, quiescent state |
| `create_test_drawing` | New server-owned drawing; auto-discovers the Tianzheng template |
| `close_test_drawing` | Close a server-owned drawing; refuses to close yours |
| `diagnose_environment` | Install roots, product/build, per-CAD version folder, data-file writability |

### Tianzheng state
| Tool | What it does |
|---|---|
| `check_tianzheng_loaded` | Reads `Application.ListArx()` to confirm `tch_kernal.arx` |

### Execution
| Tool | What it does |
|---|---|
| `natural_language` | Chinese/English sentence → command → verification → Chinese summary |
| `preview_natural_language` | Parse only; shows the exact command and inputs without sending |
| `list_capabilities` | Every supported intent with an example |
| `run_tianzheng_command` | Low-level: send any command + inputs, verify by count |
| `probe_command` | Send and report which entity types appeared |

### Query & native
| Tool | What it does |
|---|---|
| `get_entity_count` / `list_tianzheng_entities` / `entity_type_histogram` | Inspect ModelSpace |
| `inspect_entity` | Deep-inspect ONE handle: native RX class, layer/colour/linetype, 3D bbox, XData probe per app name, extension-dictionary presence, block name + entity count. Reports what COM cannot read in `unavailable`. |
| `list_block_entities` | Entities inside a block definition, with nested Tianzheng handles. Takes a block-reference handle (name resolved) or a block name. `truncated` says whether the limit cut it. |
| `measure_entity` | **Read-only** real-size measurement: projects the bounding box onto the host wall direction (along = width, across = symbol depth). Host wall auto-detected (nearest `TDbWall`); `wall_dir` overrides. Nothing is created or deleted. Live-verified on all four TDbOpening in `Drawing31` (1000/900/1800/1200 recovered exactly). |
| `draw_line` / `draw_circle` / `add_text` | Native COM drawing |
| `save_drawing` / `zoom_extents` | Document control |

### Layers
| Tool | What it does |
|---|---|
| `list_layers` | READ-ONLY: every layer with colour (ACI), linetype, lineweight (enum + mm), on/frozen/locked/plottable, plus the linetypes loaded in this drawing |
| `ensure_layers` | Create missing layers and correct existing styles **before drawing**, so a custom layer standard is applied up front. Validates everything first, then applies, then reads back (`created` / `updated` / `unchanged` / `errors` / `verify_failures`). Missing linetypes are **loaded automatically** from Tianzheng's `<install>\SYS\ACAD.LIN` (override with `T20_LIN_FILE`), so `DOTE` works on a fresh drawing |
| `set_entity_layer` | Move handles onto one layer with read-back verification. Meant for **native** entities; the result warns for every Tianzheng object moved (Tianzheng's layer manager / display / statistics depend on its own layer names) |

> **Layers: what Tianzheng already does for you.** Tianzheng commands place objects
> on Tianzheng's own standard layers — walls on `WALL`, openings on `WINDOW`, axes on
> `DOTE`, dimensions on `DIM_*` — out of a template that ships **79 layers**. That is
> the correct standard, so there is nothing to fix afterwards; do not move those
> objects. `ensure_layers` exists for the two cases Tianzheng does not cover: a
> company-specific layer standard you want applied before drawing, and layers for the
> native entities this plugin draws itself. To use custom **names** with Tianzheng
> objects, change the mapping in Tianzheng's layer manager (`TCGL`) first.
>
> COM gotcha, measured: layer **name** is `Name`, **colour is lowercase `color`**
> (`Color` raises), while **linetype/lineweight are uppercase** `Linetype` /
> `Lineweight`. Lineweight is the AutoCAD enum (`0.35 mm` = `35`). `ensure_layers`
> accepts mm or the enum and normalises.

> **Why `measure_entity` exists** — a Tianzheng opening's width cannot be read over
> COM: `GetXData` returns `[null, null]`, `Width` is not exposed, and the bounding
> box is *width × symbol depth* (a 1000-wide window measures 1000×975), so bbox
> alone cannot tell width from depth. The fix is to **project the bbox onto the
> host wall direction** — extent along the wall is the real width, extent across is
> the symbol depth. Measured live on AutoCAD 2022 + T30 (`Drawing31`):
>
> | handle | along wall | across wall | ratio | recovered width |
> |---|---|---|---|---|
> | 4C4 | 1000 | 975 | 0.975 | **1000** |
> | 4C5 | 900 | 877.5 | 0.975 | **900** |
> | 4C6 | 1800 | 1755 | 0.975 | **1800** |
> | 4C7 (vertical wall) | 1200 | 1170 | 0.975 | **1200** |
>
> Depth is always 0.975× the width, and projection recovers the width exactly,
> including for a vertical wall. The host wall is found automatically (nearest
> `TDbWall`); `wall_dir` overrides it. **The tool never creates or deletes
> anything** — AutoCAD's COM API has no `Explode` method (verified: `TDbOpening`,
> `TDbWall`, `AcDbBlockReference`, `AcDbPolyline` all lack it), so an
> explode-based measurement is not possible over pure COM.

---

## The hard-won details

Every item below was measured on a real install, not inferred. They are why this works at all.

### 1. `ObjectName` differs from the documented class name
`TCH_WALL` is reported by COM as **`TDbWall`**; `TCH_COLUMN` as **`TDbColumn`**.
Matching only the documented name returns **0 forever**. The plugin compares
canonical forms (`TCH_*` and `TDb*` stripped), so no per-type alias is needed.

### 2. `SendCommand` deadlocks; posting everything at once races with prompts
`HZQT` raises a Tianzheng panel, and a synchronous `SendCommand` never returns.
Posting `command + all inputs` in one go also fails for pick-style commands
(`HZZW`, `TGColumn` created nothing while the prompt was still coming up).
The working pattern is **stepwise**: post the command, wait, then type each input,
then ESC to end the loop — exactly what a user does.

### 3. Only `SendInput` works for interactive input
- ❌ `PostMessage(WM_KEYDOWN)` — swallowed by AutoCAD's accelerator tables
- ❌ `PostCommand` while a command is prompting — rejected with `RPC_E_CALL_REJECTED`
- ✅ `SendInput` (driver-level) for both coordinates and ESC

### 4. Dialogs block COM, so they must be driven with Win32
`MC` opens the native **`门窗参数`** dialog. While it is up, every COM call is
rejected. The plugin fills its edit fields with `WM_SETTEXT`, presses 确定, then
types the insertion point. Measured edit order for `门窗参数`:
`0=编号 1=门高 2=门宽 3=门槛高 4=距离 5=个数`.

### 5. `GetActiveObject` returns a weak, untyped object
```python
app = win32com.client.GetActiveObject("AutoCAD.Application")
app.Name          # AttributeError: <unknown>.Name
```
Rebind first: `app = gencache.EnsureDispatch(raw._oleobj_)`.

### 6. `IsQuiescent` is not trustworthy
With Tianzheng loaded it can stay `False` indefinitely while COM works fine.
Never gate logic on it — probe by calling and retrying.

### 7. COM point arguments must be VARIANT arrays
```python
msp.AddLine((x1,y1,z1), (x2,y2,z2))          # -2147024809 invalid argument
msp.AddLine(VARIANT(VT_ARRAY|VT_R8, ...))     # ✅
```

### 8. The per-version folder is NOT predictable — read it from the profile
The `sysXXx64` naming changes between products. On T20-Arch V10.0, AutoCAD 2022
used `sys22x64`. On **T30-Arch V2.0, AutoCAD 2022 uses `SYS24x64`** — probing every
folder showed only `sys24x64` loads; `sys19…sys23` all fail with `ARXLOAD 失败`.
A hardcoded year→folder map silently breaks after an upgrade, so the plugin reads
the folder **from the running AutoCAD's own Tianzheng profile**.

### 9. Antivirus can silently kill Tianzheng
Tianzheng's crack ships a DLL-hijack loader (`uxtheme.dll`, ~7 MB, in the AutoCAD
folder; the system one is ~0.6 MB). When 360 Total Security quarantined it, **every
Tianzheng ARX failed to load** and the Tianzheng UI vanished — with no obvious
connection between cause and symptom. If Tianzheng suddenly disappears, check the
AV quarantine and whitelist the AutoCAD folder plus the Tianzheng install folder.

### 10. A read-only `DataStore.dbf` aborts commands
Tianzheng's installer marks `SYS` read-only. When it cannot open `DataStore.dbf` for
writing it shows `对不起，打不开DataStore.dbf文件！` and aborts the command.
`diagnose_environment` detects this and prints the exact `attrib -R` fix; it never
modifies your installation itself.

### 11. Elevation mismatch blocks COM
`TGStart.exe` may run AutoCAD elevated. A non-elevated DSH then cannot reach it
(`0x80070522 请求的操作需要提升`). Launch AutoCAD at the same elevation as DSH —
a direct `acad.exe` launch from an unelevated shell stays unelevated and works.

### 12. Typed coordinates need the keyboard focus — and the plugin must not steal it

`SendInput` (the only way to answer Tianzheng's interactive prompts) reaches **only
the foreground window**. Posting `WM_CHAR` to the drawing view is ignored by AutoCAD,
so there is no focus-free way to type coordinates. (Posting **ESC** as window
messages *does* work — that is why cancelling a stuck command never disturbs you.)

An earlier version tried to take the foreground itself, including a minimise/restore
cycle. That made AutoCAD jump in front of whatever the user was doing — it kept
interrupting a running game. The behaviour is now:

- **Default: never steal focus.** If AutoCAD is not the foreground window, the run
  is refused with an explicit message telling you to click the drawing area.
- Opt in with `T20_ALLOW_FOCUS_STEAL=1` when you do want the plugin to take over.

Reading the drawing, counting entities, and cancelling commands never need focus.

### 13. `HZZW` normally works, but has a second branch to watch for
Measured working chain: `HZZW → 请选择插入点 → (x,y)` creates the grid as `LINE`s on
the `DOTE` layer. One run instead produced `PC2T20 选择需要转化的图元` ("select the
entities to convert"), where coordinates are ignored — that branch depends on
Tianzheng's axis-data state and cannot be selected from the command line. If it
appears, open 天正「绘制轴网」once, confirm the axis data, then retry.

### 14. A wall loop must be closed with `C`, not by repeating the first point
`画墙 0,0 8000,0 8000,6000 0,6000 0,0` looks closed but is not: the repeated final
point draws a zero-length segment, the loop stays open (3 walls instead of 4), and a
later `搜索房间` silently finds no enclosed area. Use Tianzheng's `闭合(C)` option.
The parser now recognises a repeated final point and emits `C` automatically.

### 15. A real ESC keystroke can collide with desktop-automation hotkeys
Cancelling a pending command used to send a real ESC via `SendInput`. If a
computer-use plugin binds **Esc to its own "stop" shortcut**, that keystroke aborts
the agent's desktop session instead of cancelling the CAD command — measured twice.
Cancellation now posts ESC as window messages (`post_escape`), which needs no
foreground, produces no real keystroke, and therefore cannot trip a global hotkey.
A real ESC is only used as a last resort.

### 16. `TSPace` does not exist — the room command is `TUpdSpace`
`TSPace` answers "未知命令". Use `TUpdSpace`（搜索房间）: `ALL → Enter → 标注位置点`.

### 17. Do not click the drawing area to "focus" it
Clicking inside the drawing view while no command is running starts a **window
selection** (`指定对角点或 [栏选(F)/圈围(WP)/圈交(CP)]`). The next typed coordinate then
became a selection corner instead of command input, and one run even ended up
executing `_HELP` — the modal Help dialog, which then blocked every COM call and made
the whole bridge look dead. Focus is moved with `SetFocus` on the DirectX view window
instead (no mouse event), and `T20_CLICK_TO_FOCUS` now defaults to off.

### 18. The first keystroke after activation is often swallowed
Typing immediately after activating a window lost the first character, so `0,0`
arrived as `,0` and `4800,3750` as `800,3750`; Tianzheng answered 需要点或选项关键字 /
选择无效. The fix is a short pause plus a harmless warm-up key (Shift) before the real
text — this was the single biggest source of non-deterministic failures.

### 19. Pick-only commands CAN be automated with selection keywords
Commands that say "选择…" accept typed selection keywords, so a mouse pick is often
avoidable:

| Command | Prompt | Typed answer that worked |
|---|---|---|
| 楼板 `TSlab` | `选择一封闭的多段线或圆` | **`L`** (last) — create the boundary with COM first, then `L` selects it |
| 房间 `TUpdSpace` | `请选择构成一完整建筑物的所有墙体` | **`ALL`** |

Measured full chains:
```
TSlab      : L → Enter(不可见边) → Enter(洞口) → Enter/厚度
TUpdSpace  : ALL → Enter → <标注位置点>
```

### 20. Tianzheng dialogs ignore BM_CLICK — clicks must be REAL mouse input
`插入图框` is a plain Win32 `#32770` dialog, yet `WM_COMMAND` and `BM_CLICK` on its
**插入** button did nothing — the dialog just sat there. It only advanced when a human
clicked it. So dialog buttons are now clicked with a genuine `SendInput` mouse click at
the button's screen position (which needs the dialog in the foreground). Reading and
writing edit fields with `WM_SETTEXT`/`WM_GETTEXT` still works fine; it is only button
activation that needs real input.

### 21. `TTitleFrame` writes its frame after the dialog closes
The frame arrives as a block reference plus polylines, and AutoCAD keeps building it for
a moment after 插入. Measuring immediately reported "0 created" for a frame that did
appear, so the entity count is now polled until it grows.

### 22. A programmatically closed modal dialog can leave COM rejected
After a modal Tianzheng dialog is dismissed by messages instead of user input, AutoCAD
may keep rejecting COM (`RPC_E_CALL_REJECTED`) even though the command line looks idle.
Only a **real** keypress released it — posting ESC was not enough; with AutoCAD in the
foreground a real ESC worked instantly. Keep that in mind when a run seems hung.

### 23. Tianzheng prompts may only render once input arrives
Waiting for a prompt like `请选择起始轴线` can deadlock: measured, ZWBZ printed its
prompt **only after** a key was sent (the prompt appeared immediately before the ESC
cancelled it). AutoCAD buffers command-line input, so the reliable pattern is
fixed-pace typing with a pause between values (1.8 s here) followed by an entity-count
check — not waiting for the prompt. This took 轴网标注 from 0/3 to 3/3.

Two traps found this way: `TSPace` **does not exist** (Tianzheng answers "未知命令";
the real command is `TUpdSpace`), and a wall loop must be closed with the `C` option —
repeating the first point draws a zero-length segment and leaves the loop open, after
which `搜索房间` silently finds no area. The parser now turns a repeated final point
into `C` automatically.

---

## Safety

1. **Attaches to a running instance only** (override: `AUTOCAD_ALLOW_NEW_INSTANCE=true`).
2. **Drawing ownership isolation** — persisted across restarts; write operations refuse
   drawings this server did not create (override: `T20_ALLOW_FOREIGN_DOC=true`).
3. **Never fakes success** — no entity delta means `success: false`, plus the exact
   payload, `LASTPROMPT` and a diagnosis.
4. **Never edits your installation** — read-only detection is report-only.
5. **Busy retry** for `RPC_E_CALL_REJECTED`; single STA worker thread for all COM.
6. **Bounded timeouts** — a command stuck on a dialog returns an error, not a hang.

### Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `TIANZHENG_ROOT` | auto-detected | Tianzheng install root (the folder containing `SYS`) |
| `T20_ARCH_PYTHON` | auto-detected | Python with `pywin32` + `mcp` |
| `AUTOCAD_ALLOW_NEW_INSTANCE` | `false` | Allow launching AutoCAD when none is running |
| `T20_ALLOW_FOREIGN_DOC` | `false` | Allow commands on drawings this server did not create |
| `T20_ALLOW_FOCUS_STEAL` | `false` | Allow the plugin to pull AutoCAD to the foreground. Off by default so a background run never interrupts you |
| `T20_STATE_DIR` | `%USERPROFILE%` | Where the ownership state file lives |

---

## Layout

```
dsh-t20-arch/
├── package.json           # dsh bundle manifest
├── cordis.patch.yml       # staging row + MCP client row
├── lib/index.js           # stages bin/ and python/ into %LOCALAPPDATA%
├── bin/run.ps1            # finds/builds a Python with pywin32+mcp, runs the server
├── python/
│   └── t20_arch_mcp/
│       ├── server.py           # MCP entry, 30 tools (32 with T20_HOST_GUI=1)
│       ├── acad_conn.py        # COM attach, STA thread, busy retry, ownership, ARX check
│       ├── tianzheng_runner.py # stepwise execution, dialog flow, count verification
│       ├── tianzheng_query.py  # entity walking + canonical type matching
│       ├── scene_build.py      # staged builder: walls → openings → dimensions
│       ├── template_clone.py   # clone existing Tianzheng objects as templates
│       ├── opening_library.py  # per-drawing door/window width registry
│       ├── plot_export.py      # COM PDF plotting (async, polled)
│       ├── nl_catalog.py       # intent → command/params/verification table
│       ├── nl_parser.py        # Chinese instruction parsing
│       ├── nl_dispatch.py      # parse → execute → verify → Chinese summary
│       ├── dialog.py           # Win32 dialog driving (WM_SETTEXT / BM_CLICK)
│       ├── sendinput.py        # driver-level keyboard injection
│       ├── env_check.py        # install discovery, version folder, writability
│       ├── native_tools.py     # native AutoCAD helpers (VARIANT points)
│       └── winmsg.py           # window enumeration / dialog detection
├── LICENSE
└── README.md
```

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Tianzheng UI vanished overnight | AV quarantined the crack DLL | Restore it in the AV, whitelist AutoCAD + Tianzheng folders, restart |
| `MK_E_UNAVAILABLE` / `0x800401E3` | AutoCAD not running, or different user | Start AutoCAD; match user and elevation |
| `0x80070522 需要提升` | CAD runs elevated, DSH does not | Launch both at the same elevation |
| `success: false`, nothing added, dialog mentions DataStore | `SYS` read-only | Run `diagnose_environment`, apply `attrib -R`, restart CAD |
| `unknown command` for `HZQT` | Tianzheng ARX not loaded | Start CAD so `tch_kernal.arx` loads; verify with `check_tianzheng_loaded` |
| Wall created but reported 0 | Wrong verify type | Use `TCH_WALL`; canonical matching handles `TDbWall` |
| Every COM call rejected | Command pending or dialog open | Press ESC in AutoCAD; the plugin does this automatically |
| `执行失败` + hint mentions 焦点 / focus | AutoCAD is not the foreground window | Click the AutoCAD drawing area, then retry (or set `T20_ALLOW_FOCUS_STEAL=1`) |
| `PC2T20 选择需要转化的图元` | Tianzheng routed the axis command to its convert branch | Open 天正「绘制轴网」dialog once, confirm the axis data, then retry |
| Select-type command cannot finish (radius dim, area stats, parking numbers…) | Those need a real pointer; a stdio-only host has none | Call `capability_report`. Selecting objects / filling Tianzheng dialogs needs GUI control, so an AI tool **with desktop control** (e.g. the Doubao desktop app) drives this plugin more comfortably and unlocks that tier |
| `gui_select_command` says the target is outside the view | Clicks are screen coordinates and must land inside the drawing pane | `ZOOM` extents first (or zoom out), then retry |

---

## License

MIT — see [LICENSE](LICENSE).

AutoCAD is a registered trademark of Autodesk, Inc. 天正建筑 is a product of
北京天正工程软件有限公司 (Tangent). This is an independent interoperability tool,
not affiliated with or endorsed by either company.

### 24. `Move` takes a destination point, not a displacement
`entity.Move(BasePoint, DestinationPoint)` expects an ABSOLUTE destination. Passing a
displacement moved everything by `(dx - base.x, dy - base.y)` and pushed the laid-out
content outside the frame. The layouter now always passes `base + delta`.

### 25. The title frame is a block reference PLUS polylines
Reading only the block's bounding box gave 7000x40000 for a sheet that is really about
42000x40500, so the first layout attempt scaled the drawing to 0.11 and threw it out of
the frame. The plugin now records the union bbox of the entities created during
`插入图框` (handle diff) into `~/.t20_arch_mcp/frame_rect.json` and the layout uses it.

### 26. 排版/套版 assume exactly ONE frame per drawing
With two frames present (an A3 plus a newly inserted A2) the older frame's polylines are
counted as plan content, so 套版 reports `plan_inside_zone=false`. Keep one frame per
drawing: erase the old one before inserting another.

### 27. [SUPERSEDED — see §35] PDF export "cannot work without a plotter configuration"
This conclusion was later proven wrong: PDF export works (§35). Kept only as a
record of the investigation. The original (incorrect) reasoning follows:
`Plot.PlotToFile` returned False, and after forcing `ActiveLayout.ConfigName =
"DWG To PDF.pc3"` it returned True while writing no file. `-EXPORTPDF` is unknown in
AutoCAD 2022 and `EXPORTPDF` opens a 另存为 PDF dialog that completes without producing a
file. Root cause: the installation has no `.pc3` devices (the Plotters folder is missing).
Fixing the plotter installation is required before PDF output can be added.

### 28. 天正快捷键可直接用作指令别名
The Tianzheng shortcut list doubles as an alias source, so the short forms work too —
e.g. `SSFJ`(搜索房间) `MCB`(门窗表) `CRTK`(插入图框) `BGBZ`(标高) `PMPQ`(剖切符号)
`ZDBZ`(逐点标注) `SYFH`(索引符号) `HZZW` `ZWBZ` `HZQT` `MC` `TJ` `PD` `RYPD`.

### 30. Copied doors/windows never open the wall

> **后续更新（2026-12-18）：** 此标题仅描述旧环境在未回写 Width 时的观察。T30 V1.0 Build241231 + AutoCAD 2024 的贡献者报告显示，副本 `Width` 同值 PUT 后 Regen 可恢复目标墙洞口；当前插件已接入。旧记录保留如下。

`Copy()` on a `TDbOpening` reproduces the graphics but not the host relationship
to its wall, so the wall stays solid. Moving the copy onto the wall axis does not
help, and `TValidOp` cannot rebuild the link either — only a real `MC` pick does.

### 31. A marker circle is not snappable

The first version of the opening markers used a circle plus a cross; the user
could not pick them. Snapping needs geometry with a real vertex: use a short line
whose **midpoint** is the target (MID snap) and a `POINT` entity (NOD snap).

### 32. `ScaleEntity` does not change an opening's width

> **后续更新（2026-12-18）：** 旧环境下无法用旧接口读回宽度，因此插件当时用登记模板。贡献者在新版报告 `IComOpening.Width` 可直接 GET/PUT（1500×1500 窗回写后目标墙 2.25 m²）。自动复制路径优先读回显式 Width；无该属性时仍不猜几何，保留登记模板的旧回退。以下旧测量记录不删除，也不外推到新版。

Scaling a `TDbOpening` only affects its height; the width is an internal
Tianzheng parameter. Different widths therefore need different MC templates.

The width cannot be read back either: `GetXData("TCH"/"TDb"/...)` returns
`[null, null]`, there is no `Width`/`Rotation` attribute, and `GetBoundingBox`
mixes width with height -- measured on real objects, a 1000-wide window reports
`1000 x 975`, a 1800-wide one `1800 x 1755`. So the plugin does **not** guess:

* `register_opening_template(handle, width, kind)` records the real width once
  (persisted per drawing, survives MCP restarts);
* `build_plan` with `openings: [{..., width: 1500}]` only clones a template whose
  recorded width matches within 50 mm, and otherwise returns
  `stage: "missing_opening_width"` telling the user exactly which opening to
  create -- it never silently clones a wrong-width opening;
* with no `width` it falls back to the first template and flags
  `width_unverified` plus a warning, so the result never pretends to be precise.

### 33. Nested `_com` calls deadlock the worker thread

`build_plan` originally called `scan_templates()` / `clone_walls_batch()`, which
are themselves `_com`-wrapped. Because there is a single COM worker thread, the
inner call waits forever on the thread that is executing the outer one. Inside a
`_com` function, always call the `_..._impl` helpers directly.

Axis dimensions used to be the one thing `build_plan` had to skip for exactly
this reason. They now run inside the builder by calling the bare
`_annotate_axis_impl` (no `_com` hop), after a pre-check that the drawing
actually has axis lines on layer `DOTE` — ZWBZ refuses any point that is not on
a real axis.

### 34. One `build_plan` call is verified end to end, not stage by stage

Until 2026-11-18 every feature had only been measured in isolation: axis
annotation on a grid drawing, opening widths on an opening drawing. The stages
had never been run as one chain, so "the walls are kept when openings fail" was
a unit-test assumption, not an observation.

`repro/e2e_chain_check.py` closes that gap. On a copy of a real small plan
(`Drawing31.dwg`: 10 walls, 4 openings, 8 `DOTE` axis lines) one call builds
walls + doors/windows with an explicit width + a linear dimension + an axis
annotation:

```
walls 10 -> 12 · openings 4 -> 6 · TDbDimension2 7 -> 12 (+1 linear, +4 axis)
completed_stages ["walls", "openings", "dimensions"] · ok true
```

With `--fail-openings` (ask for 1500 while only a 1000 template exists) the
callback keeps exactly what it should:

```
walls 10 -> 12 (kept) · openings 4 -> 4 · dims unchanged
completed_stages ["walls"] · failed_stage "openings"
stage "missing_opening_width" + the "please create a 1500 window" instructions
```

Two measurement traps worth remembering:

* read entity counts with `count_entities()` — the histogram reports one `LINE`
  as `<unknown>` on some runs (same total, different key), so never compare a
  single histogram key across runs;
* the axis annotation is the only dimension that adds `TDbAxisLabelSet`; linear
  dimensions alone leave that at its old value, which is correct.

### 35. PDF export works — the "no plotter" conclusion was wrong

The project had listed PDF export as abandoned because `PlotToFile` produced
nothing. Two wrong assumptions were behind that: the `.pc3` folder *does* exist
(`%APPDATA%\Autodesk\AutoCAD 2022\R24.1\chs\Plotters\` ships `DWG To PDF.pc3`),
and `PlotToFile` is **asynchronous** — the file appears ~20 s after the call
returns, so an immediate `GetSize` check reads 0 bytes and looks like a failure.

What actually matters when driving it from COM:

* `IAcadPlot` has **no** `PlotConfigurations` collection (that call raises
  `AttributeError`). The plotter is set on the layout instead:
  `ActiveLayout.ConfigName = "DWG To PDF.pc3"`;
* `ActiveLayout.ConfigName` reads `"无"` on a fresh drawing — that is the real
  cause of a silent no-op, not a missing driver;
* white drawing lines disappear on a white PDF page: set
  `ActiveLayout.StyleSheet = "monochrome.ctb"`;
* property reads right after the sets can hit `RPC_E_CALL_REJECTED` (AutoCAD is
  busy plotting), so every step needs the retry helper.

`export_pdf(path)` therefore sets config + plot style, calls
`Plot.PlotToFile(path, config)`, then polls until the file stops growing and
reports size plus the `%PDF-` magic; a 0-byte file is an error, never success.

Measured on a copy of `Drawing31.dwg`: `Model` layout, `DWG To PDF.pc3`,
extents, `monochrome.ctb` -> 58 662 bytes, first bytes `%PDF-`, 22 s wait.
Sample output: `docs/示例-Drawing31平面图.pdf`.

### 36. GUI tier: the commands that need a real pointer

A whole class of Tianzheng commands starts with "select objects" and cannot be
completed over COM (`SelectOnScreen` is interactive too). Seven of them were
listed as impossible: radius/diameter dimensions, area statistics, hatch area,
text frames, parking numbers, room sorting, wall splitting.

They stop being impossible when the host has desktop control. `gui_select.py`
turns a handle into a screen point, really clicks, presses Enter, optionally
clicks a second "label position", and then checks the entity delta:

```
TDimRad on a fresh circle:
  click circle 5D0 -> Enter (accepts 是否为该对象[Y]) -> click 4100,4050
  model space 56 -> 57 · histogram gains CIRCLE 1 + TDBRADIUSDIM 1
```

Click accuracy is verified separately: `click_targets()` reads back
`PickfirstSelectionSet`, so a wrong click shows up as the wrong handle instead of
as a mystery failure deep inside a command.

Three traps, all measured:

* **`Document.SendCommand` must not be used here.** It is synchronous: the call
  blocks until the command finishes, and a command waiting for a mouse pick never
  finishes -- the send timed out after 120 s with AutoCAD stuck at
  `请选择对象`. Type the command with the keyboard instead, then do the clicking;
* **the pick point cannot be the bounding-box centre.** Walls are double lines
  drawn between the two lines (AutoCAD calls it empty space), and a door's bbox
  includes its swing arc. Lines take their midpoint, circles/arcs a point on the
  circumference;
* **not every "selection" command is selection-only.** `TTextAddFrame` opens a
  modal dialog, so clicking around it leaves AutoCAD blocked on `#32770`
  (needs a real ESC to recover). Only use commands you have actually measured.

Capability gating (`T20_HOST_GUI=1`) keeps this honest for hosts without a
pointer: `capability_report` then explains what is unavailable and suggests
switching to an AI tool with GUI control.

### 29. DXF export as the plotter-free fallback

The earlier conclusion "this machine has no `.pc3`, so PDF is impossible" was
wrong (see §35). DXF is still worth having: `SaveAs(path, 16)` bypasses the whole
plotting stack, needs no plotter and no retry dance, and opens in any CAD — so
`导出DXF` stays the cheap, always-works export. Use `export_pdf` when you need a
print-ready sheet, DXF when you need geometry.
