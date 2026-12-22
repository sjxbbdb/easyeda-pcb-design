# 如何选择工具

所有相对路径以仓库根目录为起点。第一次使用可直接运行 `python3 -B scripts/demo.py`。表中命令行脚本可用 `--help` 核对实际参数，库函数通过对应入口调用。一个工程只跑与交付物相关的检查。

|现在要回答的问题|从哪里开始|继续检查|
|---|---|---|
|立项后还缺哪些证据|[项目与阶段](trace.md) · [project_flow](../scripts/project_flow.py)|[input_review](../scripts/input_review.py) 复核模块、功能脚和计划覆盖|
|换料或地址冲突有何影响|[方案](architecture.md) · [part_overrides](../scripts/part_overrides.py)|[i2c_addresses](../scripts/i2c_addresses.py) 与 [pin_modes](../scripts/pin_modes.py)|
|电源有多少余量|[电路](circuit-review.md) · [压降](../scripts/power_budget.py)|[固定分流基准](../scripts/shunt_budget.py) · [BQ25628 限流网络](../scripts/bq25628_ilim.py)|
|图面调整是否改了电路|[审图](sch-review.md) · [sch_audit](../scripts/sch_audit.py)|[pin_relations](../scripts/pin_relations.py) · [跨页路径](../scripts/check_paths.py) · [网表变更](../scripts/enet_changes.py)|
|如何用嘉立创画一页原理图|[绘图与排版](sch-editor.md) · [离线演练](../scripts/sch_example.py)|[预览](../scripts/compose_preview.py) · [新工程核对](multi-page.md)|
|开槽与器件朝向是否正确|[结构基准](edge-notches.md) · [edge_notch](../scripts/edge_notch.py)|[notch_film](../scripts/notch_film.py) 与 [封装校验](footprint-review.md)|
|哪个摆位更好出线|[样例及配置](tools.md) · [review](../scripts/review.py)|[通道上界](../scripts/channel.py) · [联合扇出](joint-fanout.md) · [固定铜](fixed-fanout.md)|
|走线候选可否执行|[候选生成](route-plan.md) · [route_plan](../scripts/route_plan.py)|[分批复核](routing-batches.md) · [route_guard](../scripts/route_guard.py) · [route_receipt](../scripts/route_receipt.py)|
|差分和高速接口怎么量|[高速核对](high-speed-validation.md) · [并行段](../scripts/paired_paths.py)|[串联元件](../scripts/series_pairs.py) · [间距](../scripts/lane_spacing.py) · [截面估算](../scripts/impedance.py)|
|参考铜改变了什么|[回流通道](return-corridor.md) · [变化对比](../scripts/reference_change.py)|[过渡](../scripts/transition_copper.py) · [局部窗口](specialties.md#在四层实铜上复核)|
|实铜是否与意图一致|[解析适用条件](measurement.md) · [film_check](../scripts/film_check.py)|[逐网分组](route-groups.md) · [局部连接](../scripts/land_path.py) · [变化范围](../scripts/scope_check.py)|
|能否交裸板或交贴装|[制造验收](acceptance.md) · [丝印](../scripts/legend_check.py)|[泪滴](../scripts/teardrop_delta.py) · [钻孔](../scripts/through_drills.py) · [装配窗口](../scripts/assembly_windows.py) · [贴装资料](../scripts/mount_process.py)|
|怎样开启、复习或撤回每日经验|[每日研习](daily.md) · [本机设置与记录](../scripts/daily.py)|[定时任务模板](../assets/daily-task.md)与 `study.py --personal`|
|如何把失败案例变成复用经验|[首板验证](bringup.md) · [研习流程](study-loop.md)|[题库工具](../scripts/study.py) · [课程资料处理](../scripts/course/README.md)|

## 数据边界

- 目标脚网来自手册和设计意图，回读来自独立导出。只核一份文件的自洽性无法发现同源错误。
- `.epro2` 原生档、编辑器回读 JSON、脚网表、布局计划、Gerber 与钻孔文件各有用途。工程板名、UUID、材料、单位和时间点均需确认。原生和制造数据应来自同一次保存。
- 几何工具可能只接受特定四层映射、直线、表贴焊盘或普通通孔。读各页适用范围和失败提示。解析失败需补证，不能把未支持对象先删掉再验收。
- 脚本生成的命令、计划、图面或报告先保存在工程外的私有目录。执行现场写入前看[编辑器操作](editor.md)，核实对象和授权。
