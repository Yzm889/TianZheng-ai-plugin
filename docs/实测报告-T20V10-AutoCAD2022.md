# 天正 T20 V10.0 + AutoCAD 2022 兼容路径实测报告

日期：2026-12-18  
目标：在真实运行的天正环境中验证社区反馈对应的墙宽、门窗宽度回写、轴网、车位四条路径，修复由实机暴露的兼容问题，并明确尚未验证的边界。

## 1. 环境与方法

- 真实桌面程序：**T20天正建筑软件 V10.0 For Autodesk AutoCAD 2022**。AutoCAD 可执行文件版本 R24.1.51；VLA 版本字符串 `24.1s (LMS Tech)`；天正模块已加载，空白新图模型空间为 0。
- 本机不是贡献者环境：反馈原环境是 **T30-Arch V1.0 Build241231 + AutoCAD 2024**；历史基线是 V2.0 Build250811 + AutoCAD 2022。这两套均未在本机复测。
- 执行方式：首轮测试脚本直接调用仓库 Python 函数，经 `acad_conn._com` / pywin32 动态 COM 或现有命令传输进入真实进程；车位和轴网标注走真实命令行。**首轮当时未运行插件自身的 MCP 协议层，也未验证保存后重开；2026-12-20 后续已补齐这两项，见 §3.3 最终 MCP stdio 小节。** 后续补充用 ok-use 高完整性运行器调用同一仓库函数，并用真实窗口/鼠标点击驱动原生界面；最终 MCP 小节则是实际的 `python -m t20_arch_mcp.server` stdio 全链路。
- 每个场景使用独立的可丢弃临时图，不打开或修改用户的正式图纸；不创建提交。保留以下数值、轴网回读 JSON 和截图；临时驱动、测试图与依赖在交付前清理。

## 2. 结果总览

| 路径 | 实测结果 | 结论与边界 |
|---|---|---|
| 直墙宽度 `get_wall_width` / `set_wall_width` | 120/120/240 → 写入 220 → 110/110/220；几何包围盒 Y ±120 → ±110；一次 `_.U` 恢复 120/120/240 与 ±120 | 真实验证普通居中直墙属性读写、回读、几何更新、成功撤销；失败自动回滚/弧墙/偏心墙未实测 |
| 复制门窗 `clone_from_template` / `refresh_opening_width` | 原生门 173 的墙 `HoleArea=2.35`；自动刷新副本 174 → `4.70`；裸 Copy 的 175 保持 `4.70`，显式刷新后 → `7.06` | 真实验证 Width 同值 PUT 可刷新宿主开洞；常规 `verified` 仍只核对 Width；窗/异形/全流程未实测 |
| 自定义轴网 `create_custom_axis_grid` | 8 条 DOTE LINE 成功；原生 `TAxisDim2p` 两方向失败；默认普通 AutoCAD 兼容标注回退成功，逐项回读 | `ok=true` 为兼容标注完成；`native_ok=false`，原生标注对象 0，不能当作天正轴号或尺寸 |
| 车位 `create_parking_spaces` / `number_parking_spaces` | 12 车位线 + 12 块（0→24）；探测并执行 `TParkingNumber`，新增 12 个 `TDbText`（24→36） | 真实成功新建/编号；只核对类型、数量、图层、句柄，未读取编号字符串或验证 `_C` |

> 后续备注（2026-12-20）：表中“原生轴网 0”是首轮纯自动路径的记录。同日用 ok-use 真实鼠标点击天正原生 `TMultAxisDim` 路径，在另一张可丢弃图上得到过 2 个 `TDbAxisLabelSet` 与 8 个 `TDbDimension2`（仅部分水平轴），详见 §3.3 后续小节；不更改首轮数据，也不表示自动 `TAxisDim2p` 路径已成功。

## 3. 各路径实测记录

### 3.1 普通直墙宽度

在临时图用真实 `TGWALL` 创建直墙，句柄 `FC`，类型 `TDbWall`，图层 `WALL`。

1. 运行时按名称解析 `LeftWidth` / `RightWidth` / `TotalWidth`，DISPID 分别为 2、3、31。首次读取报 `找不到成员`；检查发现 raw COM 调用把属性 GET 标志写成 1（METHOD）。改为 `DISPATCH_PROPERTYGET=2` 后，值正确为 `120 / 120 / 240`，高度 3000，模型空间一个墙体，Y 范围 ±120。
2. `set_wall_width('FC', 220)` 返回 `ok=true, verified=true, changed=true`。逐次 PUT 后读取：`LeftWidth=110`、`RightWidth=110`，Regen 后 `TotalWidth=220`。查询仍是同一 `TDbWall`、模型空间仅一个实体，Y 范围缩为 ±110。
3. 通过 AutoCAD 命令一次 `_.U`，再调用 `get_wall_width` 和查询：恢复 `120/120/240`，Y 范围恢复 ±120，实体仍一个。
4. 早期进程内 AutoLISP 探针（句柄 `2CE`）还观察到两次 PUT 之间的中间状态：`120/120/240 → 100/120/220 → 100/100/200`；Regen 稳定，一次撤销恢复。这是独立补充证据，脚本见仓库 `repro/t20_wall_width_probe.lsp`。

未覆盖：异常/超时导致的中途失败和自动回滚、任意偏心或弧墙、`TWallThick_C` 批量命令、保存重开。

### 3.2 原生门副本的宽度与宿主墙开洞

用真实 `MC` 流程在临时直墙创建原生门，源句柄 `173`、类型 `TDbOpening`、图层 `WINDOW`、宽 1120、高 2100。独立读取宿主墙 `FC` 的 `HoleArea=2.35`。

1. 调用仓库 `clone_from_template('173', ...)` 创建副本 `174`。返回的 `opening_refresh` 为 `verified=1, failed=0, unavailable=0`，回读副本 Width 1120；独立读取宿主墙 `HoleArea=4.70`。
2. 为验证同值回写本身的作用，测试探针另用裸 `Copy` 创建门 `175`。它仍是宽 1120 的门，但宿主墙 `HoleArea` 保持 `4.70`，说明单靠复制并未刷新宿主洞面积。
3. 调用 `refresh_opening_width('175')`，返回 `ok=true, verified=true, mutated=true`，副本宽度仍回读 1120；独立读取宿主墙 `HoleArea=7.06`，增加 2.36 m²，与门洞 1.12×2.10=2.352 m² 相符。

未覆盖：窗、异形门窗、偏心/弧墙、`build_plan` 全流程、删除副本恢复、失败回滚、保存重开。自动工具的常规返回值不包含独立洞面积核对。

### 3.3 自定义间距轴网与兼容标注回退

调用 `create_custom_axis_grid(origin=(0,0), x_spacings=[6000,6000,6000], y_spacings=[5000,5000,5000], annotate=True)`。

1. 原始 COM 创建 8 条 `DOTE` 层 LINE，逐条图层回读通过，DOTE 图层 LINE 计数 0→8。实机对象名是 `AcDbLine`，原先计数只认 `LINE` 的缺陷已修复。
2. 原生标注两方向均失败。AutoCAD 历史显示真实流程：`TAxisDim2p` → `请选择起始轴线<退出>: 0,7500` → `请选择终止轴线<退出>: 24000,7500` → `选择无效, 重新选择!`；水平方向同样被拒。结果 `native_ok=false`、`annotation_native_ok_count=0`，没有产生 `TDbAxisLabelSet` / `TDbDimension2`。
3. 首版流程随后读取诊断用 `doc.Name` 时遇 COM “被呼叫方拒绝接收呼叫”，误把已完成轴网报为失败；现安全降级为空名称，不回滚或丢弃已创建对象，并加入离线回归。
4. 默认 `plain_fallback=True` 对失败方向绘制普通 AutoCAD 实体，全部在独立层 `T20-AXIS-COMPAT`：
   - 纵向（竖向轴线编号）：TEXT 7、CIRCLE 4、LINE 4；文本实际回读为 `1,2,3,4,6000,6000,6000`。
   - 横向（水平轴线字母）：TEXT 7、CIRCLE 4、LINE 4；文本实际回读为 `A,B,C,D,5000,5000,5000`。
   - 两方向均 `ok=true, verified=true`，每项核对图层/对象类型，TEXT 另核对 `TextString`。总计普通标注 TEXT 14、CIRCLE 8、LINE 8；原 DOTE 线仍为 8 条。整体 `ok=true`、`annotation_fallback_ok_count=2`。

![T20 实测：8 条 DOTE 轴线及普通 AutoCAD 兼容标注](evidence/t20-axis-compat.png)

完整逐项回读见 [t20-axis-compat-result.json](evidence/t20-axis-compat-result.json)。

**语义边界：** 回退只提供可读的轴号、间距文字、引线和圈号，是普通 AutoCAD 兼容图形，不是天正原生标注对象，也不是原生轴号语义。`plain_fallback=False` 可关闭回退。独立 `annotate_axis_span` / `annotate_single_axis` 仍是原生路径，未在 T20 成功验证；其他构建、比例/样式、大图和保存重开未验证。

#### 2026-12-20 后续：ok-use 精准点击的原生 `TMultAxisDim` 实测

目标：验证不能靠纯命令文字/坐标可靠选中的原生轴网标注，能否由真实鼠标点击驱动，以及它是否接受本插件自建的 `DOTE` 直线。

1. 用 ok-use MCP 的高完整性运行器附加真实 T20 V10.0 + AutoCAD 2022；通过仓库 `acad_conn.create_test_drawing` 新建可丢弃图，再调用 `axis_grid.create_custom_axis_grid(annotate=False, x_offsets=[0,12000,24000], y_offsets=[0,9000,15000])`。返回 `ok=true`，6 条 `DOTE` LINE 全部创建并回读，句柄 `E7`–`E9`（竖轴 x=0/12000/24000）、`EA`–`EC`（横轴 y=0/9000/15000），模型空间 0→6。
2. 用 ok-use 的真实鼠标点击天正左侧“轴网标注”Win32 Button，启动原生 **`TMultAxisDim`**，显示该命令的模型参数面板；控件与面板由桌面窗口工具操作，非向命令行粘贴坐标。
3. 竖向分批点击左、右两条轴线（屏幕坐标由实际视口核对），接受命令的点选，排除轴线时以回车确认；命令生成上下两侧原生绿色轴号 **1、2、3** 与两段 `12000` 尺寸。随后横向点击底轴、中轴并确认，生成两侧原生绿色轴号 **A、B** 与 `9000` 尺寸。**顶轴 C 未成功标注**，本记录不宣称水平轴全部完成。
4. 保存返回 `saved=true`。独立 COM 遍历只读回读：模型空间最终 16 个实体，`AcDbLine × 6`、`TDbAxisLabelSet × 2`、`TDbDimension2 × 8`，无 `T20-AXIS-COMPAT` TEXT/CIRCLE。竖向标注集句柄 `F5` 包围盒约为 x −400…24400、y −4800…19800，四件尺寸 `F6`–`F9`；横向标注集句柄 `FC` 包围盒约为 x −4800…28800、y −400…9400，仅覆盖底轴到中轴，四件尺寸 `FD`、`FE`、`FF`、`100`。全部原生标注在 `AXIS` 层。原生标注的轴号文字由截图人工辨识，未通过 COM 读取文字内容。

![T20 V10 + AutoCAD 2022：ok-use 精准点击后原生轴号 1/2/3、A/B 与尺寸](evidence/t20-okuse-native-axis-click.png)

证据：[保存后的 COM 回读](evidence/t20-okuse-native-axis-click.json)；[6 条原始轴线创建回读](evidence/t20-okuse-raw-dote-lines.json)。

**结论和边界：** T20 的 `TMultAxisDim` 在这批自建 `DOTE` `AcDbLine` 上确实通过真实对象点选生成了天正原生对象，说明首轮失败应限定在自动 `TAxisDim2p` 命令/坐标路径，不能外推为全部原生轴标注不可用。目前这是 ok-use 外部桌面工具与仓库 Python 函数配合的混合实测；未做成插件内置自动工具，未验证无人值守连续运行、异常自动撤销、任意样式/比例/大图或关图重开。默认 `plain_fallback=True` 仍用于自动命令失败后的普通图形兼容层，二者不混淆。

#### 2026-12-20 最终复跑：仓库 GUI 选择层完成原生 3×3

上一小节保留早期外部点击的部分结果；最终一轮在另一个独立图 `flow_axis_gui_01.dwg` 中调用本仓库的 `gui_select.run_select_command` 与 SendInput，由 ok-use 高完整性驱动执行，并通过 PIL 从新截图识别红轴像素。环境仍为 T20 V10.0 + AutoCAD 2022，不是其他版本。

1. 新建图后首读曾被 COM 忙拒绝；轴网创建在读取前加入有限瞬态重试，不吞真实类型错误。最终 `create_custom_axis_grid(annotate=False, x_offsets=[0,6000,12000], y_offsets=[0,5000,10000])` 成功，得到 6 条 DOTE `AcDbLine`（`E7`–`EC`）。
2. 新增 `gui_prepare_view` 最大化、ZOOM Extents/居中并确认前台；T20 文本 ZOOM 后 ActiveViewport 投影陈旧，所以显式 `screen_points` 使用新截图的物理像素，绕过世界→屏幕映射。DPI-unaware 曾造成 SendInput 归一化错误，SendInput 导入启用 DPI awareness；类型计数复用别名，`TCH_AXIS_LABEL` 正确定位 `TDbAxisLabelSet`。
3. **第一次竖向调用：** 向一次 `TMultAxisDim` 提交四个点，工具返回 `ok=false,before total=6 typed=0 → after total=11 typed=1,total_delta=5,typed_delta=1`，生成竖向完整标注。说明命令一次只处理一个方向，“两个方向”不能仅凭一个 `typed_delta=1` 算整单成功。
4. **重新准备并横向调用：** 再次最大化/居中/缩放、重新截屏取点，点底/顶轴，返回 `ok=true,before total=11 typed=1 → after total=16 typed=2,total_delta=5,typed_delta=1`。`save_drawing` 返回 `ok=true,saved=true`。最终截图清晰显示竖轴 **1/2/3**、横轴 **A/B/C** 均上下/左右双端，尺寸链 `6000+6000`、`5000+5000`。
5. **保存后、关闭重开独立回读：** 保存后 `handoff.collect_document` 得到 `AcDbLine 6 / TDbAxisLabelSet 2 / TDbDimension2 8`；两个标签集 handle `FC` 与 `103` 在 `AXIS` 层，范围覆盖完整方向，无 `T20-AXIS-COMPAT` 回退对象。关闭 owned 测试图后将保存的 DWG 副本交付证据，并由 CAD 以只读方式重新打开，独立遍历再次得到相同类型计数及 `DOTE 6 / AXIS 10`；副本 SHA-256 为 `fe477c25cd083f573ae7e0a4f8b5bc85bde9d35e26fc6fe26c993743c0022d66`。先前文件被占用时取 hash 失败，关闭后的证据副本取 hash 与重开均成功。原生文字内容由清晰截图人工辨读，未通过 COM 读取字符串。
6. **未验收的框选：** 曾试拖拽窗口选择，实际命令停在选择/残留缩放。用户要求停止耗时且无进展的试验；相关 `drag_box`、`screen_boxes`、参数和测试已全部撤回，不作为已支持功能。当前可靠路径仍是准确定位点选。

![最终 T20 V10 + AutoCAD 2022：最大化居中，仓库 GUI 层完成原生 3×3 轴号与尺寸](evidence/t20-okuse-gui-final.png)

证据：[最终截图](evidence/t20-okuse-gui-final.png)、[最终 DWG 副本](evidence/t20-okuse-gui-final.dwg)、[只读重开回读](evidence/t20-okuse-reopen-readback.json)、[第二方向原始 GUI 返回](evidence/t20-okuse-gui-final-second-direction.json)、[最终 COM 独立回读](evidence/t20-okuse-native-axis-complete.json)。这些证据记录了仓库 GUI 层和 SendInput 的实际生成/保存与只读重开验证；上层调度与像素检测由外部 ok-use/PIL 测试驱动提供，**不等于仓库已内置任意图纸自动取点器或完成插件自身 MCP 协议层端到端**。自动 `TAxisDim2p` 与普通回退保持原状；未验证其他比例/样式/构建、任意故障回滚。

#### 2026-12-20 再后续：内置一键工具完成 3×3 与非均匀 4×3

上一小节保留“逐方向、外部驱动取点”阶段的真实记录。此后仓库新增可选 MCP 工具 **`gui_annotate_axis_grid(zoom_factor=0.8, maximize=True, save=False)`**（`python/t20_arch_mcp/gui_axis.py`），上层只需一次调用。工具先验证当前 owned 对象和未标注条件，准备最大化/居中视图，用 GDI 新截图识别红色正交 `DOTE` 轴网，选择各方向最宽间距的端点点击位置，依次调用仓库 `gui_select.run_select_command` 执行竖向、横向原生 `TMultAxisDim`，并按原生类型独立回读。它不依赖 Pillow 分析截图，但这仍是对当前视图的有限视觉识别，不是通用 CAD 解析器。

1. **均匀 3×3（保存）：** 在独立可丢弃图 `night_grid_01.dwg` 中通过 `create_custom_axis_grid(annotate=False, x_offsets=[0,6000,12000], y_offsets=[0,5000,10000])` 建 6 条红色 `DOTE` `AcDbLine`。调用 `annotate_axis_grid(0.8, True, True)`，竖向点击 `[[646,727],[1351,727]]`，`total 6→11, typed 0→1, total_delta=5, typed_delta=1`；横向点击 `[[1088,430],[1088,730]]`，`total 11→16, typed 1→2, total_delta=5, typed_delta=1`。返回 `ok=true, stage="verified", outcome="completed", partial=false, saved=true`，最终 `AcDbLine 6 / TDbAxisLabelSet 2 / TDbDimension2 8`。截图显示竖向 1/2/3、横向 A/B/C 双向完整及总/分尺寸。再次调用（不保存）在同一已标图开始前返回 `ok=false, stage="precondition", outcome="not_started", partial=false`，错误为“图中已有原生轴号集；一键工具只处理未标注轴网，防止重复。”，未发送新点击。
2. **非均匀 4×3（不触碰上一图）：** 新建 `night_grid_02.dwg`，建 7 条 `DOTE` 线，轴距 x=0/3000/9000/15000、y=0/4000/9000。一次调用点击竖向 `[[508,449],[1488,449]]`、横向 `[[1141,438],[1141,722]]`；两方向各 `total_delta=5, typed_delta=1`，返回 `ok=true,completed,partial=false,saved=true`，最终 `AcDbLine 7 / TDbAxisLabelSet 2 / TDbDimension2 8`。截图显示竖 1/2/3/4、横 A/B/C 双向完整，总尺寸 15000/9000 与分段尺寸 3000/6000/6000、4000/5000 正确。轴号字符串由清晰截图人工辨读，COM 回读核验原生类型、数量、图层与句柄，未程序化提取文字。
3. **保存后只读重开：** 用独立验证脚本依次以只读方式打开两个保存的 DWG，逐实体回读并关闭，结果与保存前完全一致：`night_grid_01` 为 `AcDbLine 6 / TDbAxisLabelSet 2 / TDbDimension2 8`，`night_grid_02` 为 `AcDbLine 7 / TDbAxisLabelSet 2 / TDbDimension2 8`；两图轴号集在 `AXIS` 层，所有原始直线在 `DOTE` 层。原生文字未由 COM 提取。
4. **安全停步：** 已有原生轴号集、非 owned 图、缺少所需方向/线条或不是正交直线时不开始点击；竖向未达预期立即停止；竖向成功而横向失败会返回 `partial=true` 并保留现场，不自动重试或回滚。只有最终两方向验证通过且 `save=true` 才落盘。本轮实机两图均完整成功，没有触发横向失败现场；该分支由离线假件测试覆盖。
5. **仍未验收的范围：** 框选拖拽试验已撤回，不并入；不处理任意颜色、图层、比例、样式、遮挡、代理对象或大图；没有 MCP 协议层端到端，也没有自动撤销/回滚或任意故障保证。默认 `create_custom_axis_grid` 的 `TAxisDim2p`/普通兼容回退保持原状。

![内置一键工具在 T20 上一次完成非均匀 4×3 原生轴网标注](evidence/t20-okuse-oneclick-4x3.png)

**单方向完成后的安全续跑（2026-12-20 再后续）。** `gui_annotate_axis_grid` 新增 `resume=False` 参数，接口与 MCP 注册位于 `python/t20_arch_mcp/gui_axis.py`、`python/t20_arch_mcp/server.py`。`_axis_annotation_state` 只读回 `AXIS` 层原生轴号集与 `TDbDimension2` 包围盒，要求尺寸覆盖 `DOTE` 网格对应轴跨度并落在另一方向外侧，从而判定竖向/横向；不按图幅宽高比猜测。`_plan_start` 的续跑条件很窄：恰好 1 个轴号集、恰有一个方向 4 个尺寸且另一个方向 0 个；残缺半成品、内部或歧义尺寸、层不一致、轴号集数量异常都会停步。完整图（2 个轴号集、双方向各 4 个尺寸）返回 `ok=true,outcome="already_complete",saved=false`，无点击也不保存；默认 `resume=False` 仍拒绝已有轴号集的图。

1. **实机竖向已完成→续跑横向：** 在独立可丢弃图 `resume_grid_01.dwg` 建 6 条 `DOTE` 红色轴网（x=0/12000/24000，y=0/9000/15000），先只完成竖向后保存。只读几何回读该图已有 1 个轴号集（`F5`）和 4 个 `AXIS` 尺寸（`F6`–`F9`），分类 `vertical=4,horizontal=0`。
2. 在该图调用 `annotate_axis_grid(zoom_factor=0.8,maximize=True,save=True,resume=True)`：工具识别已完成竖向，只点击横向 `[[1143,403],[1143,767]]`，一次 `TMultAxisDim` 提交；`before total=11,typed=1 → after total=16,typed=2`，`total_delta=5,typed_delta=1`。返回 `ok=true,stage="complete",outcome="completed",resumed=true,partial=false,error=null,saved=true`。最终独立回读 `AcDbLine×6 / TDbAxisLabelSet×2(F5,FC) / TDbDimension2×8(F6–F9,FD,FE,FF,100)`，全部原生标注在 `AXIS`、6 条线在 `DOTE`，分类 `vertical=4,horizontal=4`。最大化的清晰截图显示上/下轴号 1/2/3、左/右轴号 A/B/C，以及竖向 12000/24000、横向 9000/15000 和对应分尺寸。
3. **幂等与保存重开：** 在同一完整图再次调用 `resume=True,save=True`：返回 `ok=true,outcome="already_complete",resumed=false,partial=false,saved=false`，前后所有标签/尺寸句柄一致，无新输入、无保存。保存后关闭该临时图并重新打开，独立只读回读仍为 `DOTE` 6 条、`AXIS` 2 个轴号集 + 8 个尺寸、方向分类 `vertical=4,horizontal=4`，与保存前一致。截图由最大化并居中的真实 T20 窗口获得；它是仓库函数直接调用，不是 MCP stdio 协议层 E2E。
4. **未实机分支：** “仅横向完整→只补竖向”只有离线假件测试；未声称已在实机该方向验证。没有自动回滚、自动修复残缺标注、任意轴线样式/比例/大图识别或框选能力。`T20_HOST_GUI=1` 导入 `server.py` 已核验该参数、能力报告与提示文本已暴露。

![续跑只补缺失横向后，T20 原生轴网标注完整且保存重开一致](evidence/t20-okuse-resume-complete.png)

证据：[均匀 3×3 截图](evidence/t20-okuse-oneclick-3x3.png)、[3×3 返回与防重复 JSON](evidence/t20-okuse-oneclick-3x3.json)、[3×3 DWG](evidence/t20-okuse-oneclick-3x3.dwg)、[非均匀 4×3 截图](evidence/t20-okuse-oneclick-4x3.png)、[4×3 返回 JSON](evidence/t20-okuse-oneclick-4x3.json)、[4×3 DWG](evidence/t20-okuse-oneclick-4x3.dwg)、[两图只读重开回读](evidence/t20-okuse-oneclick-reopen-readback.json)、[续跑结果 JSON](evidence/t20-okuse-resume-result.json)、[续跑后幂等返回 JSON](evidence/t20-okuse-resume-already-complete.json)、[续跑保存重开回读 JSON](evidence/t20-okuse-resume-reopen-readback.json)、[续跑完成截图](evidence/t20-okuse-resume-complete.png)。截图均由 ok-use 高完整性环境中的真实最大化 CAD 生成；命令层调用的是仓库自身 Python/GUI 函数，但不是 MCP stdio 协议层 E2E。

#### 2026-12-20 最终后续：插件自身 MCP stdio 端到端

本轮由 ok-use 高完整性 Python 的 MCP SDK 通过 `stdio_client` 启动仓库自身 `python -m t20_arch_mcp.server`（cwd=`python`，`T20_HOST_GUI=1`、独立状态目录、`T20_ALLOW_FOREIGN_DOC=0`、`T20_ALLOW_FOCUS_STEAL=1`），真实完成协议握手、工具调用、保存及关闭后独立只读重开。不是直接调用 Python 函数，也不是外部驱动替仓库实现 GUI 点选。

1. `initialize()` 成功，`list_tools()` 返回 **48** 个工具；`gui_annotate_axis_grid`、`gui_prepare_view`、`gui_click_targets`、`gui_select_command` 均可见。
2. 从前一个临时图关闭后的无活动文档状态新建本工具按调用方的 `create_test_drawing(save_path=...)`，返回 `template_used=C:\Tangent\TArchT20V10\SYS24x64\ACAD.DWT`。随后 `create_custom_axis_grid(origin='0,0', x_offsets=[0,6000,12000], y_offsets=[0,5000,10000], annotate=False, plain_fallback=False)` 返回 `ok=true`，6/6 条 `DOTE` `AcDbLine`（句柄 `351`–`356`）均在该层。
3. 首次 `gui_annotate_axis_grid(zoom_factor=0.8, maximize=True, save=True, resume=False)` 返回 `ok=true, stage="complete", outcome="completed", partial=false, saved=true`；竖向与横向各执行一次真实 `TMultAxisDim`，`typed 0→1→2`、`total 6→11→16`、每次 `total_delta=5`。最终回读 `AcDbLine 6 / TDbAxisLabelSet 2 / TDbDimension2 8`，全部标号集与尺寸在 `AXIS` 层，原生标注分别覆盖两个方向。截图为真实最大化居中的 T20 窗口。
4. 随后对同一保存图调用 `gui_annotate_axis_grid(zoom_factor=0.8, maximize=True, save=False, resume=True)`，返回 `ok=true, outcome="already_complete", resumed=false, partial=false, saved=false`；仅回读确认 2 个轴号集、8 个 `AXIS` 尺寸，无新输入或保存。`close_test_drawing(save=False)` 成功。
5. **保存后只读重开：** 独立验证脚本重新打开保存的 DWG，遍历模型空间得到 `ModelSpaceCount=16`，类型 `{AcDbLine:6, TDbAxisLabelSet:2, TDbDimension2:8}`，图层 `{DOTE:6, AXIS:10}`，再关闭该图；`ok=true`。原始轴号文字由清晰截图人工辨读，未由 COM 提取字符串；原生类型、数量、图层、句柄与包围盒来自 COM 回读。
6. **实机暴露并修复的问题：** MCP 工作线程直接调用 `gui_select`/`gui_axis` 的 COM attach 报 `AutoCAD.Application: (-2147221008, '尚未调用 CoInitialize。', None, None)`；现在 `gui_select` 通过专用 STA `_com` 的 `_window_target_impl()` 取窗口 HWND/PID，prepare/click/select/probe 均走该路径。无活动文档时旧 `get_active_document_info()` 失败导致 `template_for_autocad` 错选 T30 模板；现在新增 `acad_conn.get_application_info()`，按运行 `Caption` 的 T20/T30 family 匹配模板。新建 T20 图的异步初始化中，DOTE 层查询/添加、AddLine、Handle 与 Layer 回读/设层、Regen 与计数读取曾出现 `RPC_E_CALL_REJECTED (-2147418111)` 或图层 0 中间态；对这些单次 COM 读写加有界重试（主要 30×0.5 s），计数读取遇忙如实重抛，非忙错误不被掩盖，清理同样有限重试。

![插件自身 MCP stdio 在真实 T20 上完成 3×3 原生轴网标注](evidence/t20-mcp-stdio-e2e.png)

证据：[MCP stdio 截图](evidence/t20-mcp-stdio-e2e.png)（SHA-256 `0f13622e1286876603e1db4de821a8c0b8bf583ce4a348525c45fbabca0f235b`）、[完整调用结果 JSON（首次在 `gui_first`、幂等在 `gui_resume`）](evidence/t20-mcp-stdio-e2e.json)、[保存重开只读回读 JSON](evidence/t20-mcp-stdio-reopen-readback.json)；保存的 DWG 副本位于 `evidence/t20-mcp-stdio-e2e.dwg`（SHA-256 `8d2615dbc7def597a1029a2a09b12aae02de6455553465e4bf5ff6d7a2ed820c`，按仓库规则未纳入 Git）。

**范围：** 这证明仓库自身 MCP stdio 服务、原生轴网创建、一键原生 GUI 标注、可选保存、幂等续跑回读与关闭后重开形成闭环；仍不等于在 DSH 前端菜单/聊天中点击触发，也未将墙、门窗、车位纳入同一条实机全链路。真实前台桌面与 `T20_HOST_GUI=1` 仍是前提，任意样式/比例/大图、框选、自动回滚未覆盖。

### 3.4 车位布置与编号

在可丢弃的新图调用最终代码：

1. `create_parking_spaces([0,0], [30000,0])` 返回 `ok=true`，模型空间 0→24，新增 `POLYLINE × 12` 与 `BLOCKREFERENCE × 12`，耗时 2.02 s。
2. `_.ZOOM _E` 后调用 `number_parking_spaces([-100,-100], [29000,5400], [15000,-1000])`，返回 `ok=true, success=true`。命令探测实际使用 `TParkingNumber`；T20 注册表未找到 `TParkingNumber_C`。新增 `TDBTEXT × 12`，模型空间 24→36，耗时 2.48 s。
3. 独立查询到 12 个 `TDbText` 位于 `PKNG-SIGN` 层，句柄 `132`–`13D`。**没有读取实际文字字符串，因此不断言编号 A001 起或逐项正确。**
4. 先前同一路径曾出现首轮 `PostCommand` 静默未执行。`resolve_command` 以唯一标记执行 `getcname` 探测，主线程确认 COM 可接受调用，显式启用的重试在需要时以新一轮 COM 调用恢复；最终代码在新图成功。默认其他命令不重试，不能保证任意 AutoCAD 忙状态。

未覆盖：`_C` 变体、其他规格/尺寸、编号字符串/起始序号、不同选区、保存重开、打印。

## 4. 实机发现并修复的兼容问题

| 问题 | 实机表现 | 修复 |
|---|---|---|
| COM 属性 GET 标志错 | DISPID 有效仍报找不到成员 | raw COM GET 用 2，PUT 用 4；假件同步为真实标志 |
| DOTE 对象名 | 新增 LINE 后增量误报 0 | 通过 `normalize_type` 识别实际 `AcDbLine` |
| 诊断读取影响结果 | 标注后读 `doc.Name` 被 COM 拒绝，已完成结果被判失败 | 安全读取名称；保留真实图层/实体验证 |
| 轴网原生标注不可用 | T20 对自建 DOTE 线报选择无效 | 默认仅对失败方向回退普通 AutoCAD 标注；显式报告非原生 |
| 命令名版本差异 | T20 没有 `TParkingNumber_C` | 运行时探测 `TParkingNumber` 优先，保留 `_C` 候选 |
| 静默未执行的 PostCommand | 无实体增量、提示未变 | 唯一标记探测恢复；停车编号有限三轮、轮间新 COM 调用；默认行为不变 |

## 5. 回归与证据

- 历史离线回归：聚焦 `python/tests/test_t30_feedback.py` **51 passed, 9 subtests passed**；全量 `python/tests` **226 passed, 89 subtests passed**。上一轮在 ok-use 自带环境重跑 **236 tests，19.574 s，OK**。**内置一键工具完成后的重跑（2026-12-20）：** 以 ok-use Python 执行 `python -m unittest discover -s python\tests -p 'test_*.py' -q`，`T20_HOST_GUI=0`，实际 **250 tests，19.699 s，OK**；其中新增 `test_gui_axis.py` 与 `test_gui_select.py` 合计 **31 passed**。**续跑功能完成后的重跑（2026-12-20）：** 同一环境同命令实际 **259 tests，19.695 s，OK**；`test_gui_axis.py` 聚焦运行 **23 tests，OK**（新增方向包围盒分类、单方向续跑、完整幂等、异常层/计数/残缺停步和反向补标等假件测试）。**最终 MCP stdio 端到端完成后的重跑（2026-12-20）：** 同一 ok-use Python、`T20_HOST_GUI=0` 下全量实际 **268 tests，19.591 s，OK**；相关模块聚焦 **104 tests，15.118 s，OK**。本轮新增 `test_template_selection.py` 3 条，并在 `test_gui_select.py`、`test_t30_feedback.py` 扩展 MCP 线程 COM 路径、图层/Handle 读取忙重试与 `_dote_line_count` 异常回归。未做 pytest/subtests 计数；离线测试用假 COM/输入，不是实机替代。
- 测试使用假 COM/命令端口，不替代真实 CAD；以上实机测量与离线测试分开陈述。
- 保留证据：[首轮兼容标注截图](evidence/t20-axis-compat.png)、[首轮轴网结果 JSON](evidence/t20-axis-compat-result.json)、[早期部分原生 GUI 截图](evidence/t20-okuse-native-axis-click.png)、[早期原生点击后 COM 回读](evidence/t20-okuse-native-axis-click.json)、[逐方向阶段完整 GUI 截图](evidence/t20-okuse-gui-final.png)、[逐方向阶段 DWG 副本](evidence/t20-okuse-gui-final.dwg)、[逐方向阶段只读重开回读](evidence/t20-okuse-reopen-readback.json)、[最终 GUI 返回](evidence/t20-okuse-gui-final-second-direction.json)、[最终 COM 回读](evidence/t20-okuse-native-axis-complete.json)、[原始 `DOTE` 轴线回读](evidence/t20-okuse-raw-dote-lines.json)、[一键 3×3 截图](evidence/t20-okuse-oneclick-3x3.png)、[一键 3×3 JSON](evidence/t20-okuse-oneclick-3x3.json)、[一键 3×3 DWG](evidence/t20-okuse-oneclick-3x3.dwg)、[一键非均匀 4×3 截图](evidence/t20-okuse-oneclick-4x3.png)、[一键 4×3 JSON](evidence/t20-okuse-oneclick-4x3.json)、[一键 4×3 DWG](evidence/t20-okuse-oneclick-4x3.dwg)、[两图只读重开回读](evidence/t20-okuse-oneclick-reopen-readback.json)、[续跑结果 JSON](evidence/t20-okuse-resume-result.json)、[续跑后幂等返回 JSON](evidence/t20-okuse-resume-already-complete.json)、[续跑保存重开回读 JSON](evidence/t20-okuse-resume-reopen-readback.json)、[续跑完成截图](evidence/t20-okuse-resume-complete.png)、[MCP stdio 完成截图](evidence/t20-mcp-stdio-e2e.png)、[MCP stdio 调用结果 JSON](evidence/t20-mcp-stdio-e2e.json)、[MCP stdio 保存重开回读 JSON](evidence/t20-mcp-stdio-reopen-readback.json)、本地保留的 MCP stdio 保存 DWG 副本（按仓库规则未纳入 Git）、仓库测试。墙、门窗和车位数值来自当次真实工具返回及只读查询；临时驱动、测试日志交付前清理，DWG 是仅含测试轴网与原生标注的副本。
