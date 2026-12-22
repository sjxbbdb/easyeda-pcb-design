# 从现场读回到受控写入

本次使用 EasyEDA Pro 桌面版、`easyeda-agent` 技能、`easyeda` CLI、daemon 和连接器。命令在 CLI 1.17.1-dev.3、宿主 4.1.126 环境整理。新环境先看实际版本、帮助和 action schema。本技能包不捆绑宿主、插件或账号。没有兼容接口时继续离线分析，现场修改保留为待办。

## 1　认板与备份

```sh
easyeda --version
easyeda health
easyeda actions --help
easyeda project doc --help
easyeda pcb dump --help
```

从实时结果设置 WIN、PROJECT、PCB。分别用窗口 ID、工程 UUID、PCB 文档 UUID。先对照工程名、板名、文档类型、活动标签、前台可见性和项目关联。多个窗口可能同名，逐一看实际文档，同一块板的坐标或铜不同则先定位用户正在编辑的版本。连接器出现 windows 为空、断线或版本不兼容时，检查 daemon、插件与窗口状态。恢复后全部重读，不沿用旧图元 ID。

下列是分阶段命令。按本次权限和目标逐行选择，检查命令返回码、回包与输出文件。特别注意 `--doc` 可能切换文档，用户不允许改变视图时只读已经处于目标页的窗口，或者使用离线快照。

```sh
: "${WIN:?}" "${PROJECT:?}" "${PCB:?}"
out=$(mktemp -d)
easyeda project doc --window "$WIN"
easyeda pcb stackup show --window "$WIN" --doc "$PCB"
easyeda pcb drc-rules --window "$WIN" --doc "$PCB"
easyeda pcb outline-get --window "$WIN" --doc "$PCB"
easyeda pcb dump --window "$WIN" --doc "$PCB" --include-copper --out "$out/before.json"
easyeda project export --window "$WIN" --project-uuid "$PROJECT" --out "$out/before.epro2"
```

核实 dump 的 capture、availability、partial、器件、层数、走线、过孔、区域、铺铜边界和实际填充。保存 `.capture.json`。任何 unknown 都不能自动当空清单。原生归档可能不含未保存编辑，需与当前活动板比较已有轨迹及最后手改。先确认有可用的回退点，再进入本次已授权的变更。

## 2　工具与动作选择

| 目标 | 本机入口或 typed action | 关键动作 |
| --- | --- | --- |
| 原理图 | `sch read`、`sch check`、`sch drc`、`sch nets`、`sch netlist`、`sch export-image` | 按页核对几何、实际脚网、跨页网络和渲染图。已有图不要以全清代替排查 |
| 同步 | `pcb import-changes --schematic` | 核对源原理图 UUID、目标板 UUID、关联关系与受影响项。在授权后执行一次，回读位号、唯一 ID、焊盘及网络。弹窗或超时先判定已导入哪些项 |
| 板框与孔槽 | `pcb outline-get`、`pcb outline-set`、`pcb outline-round`、`pcb region`、`pcb slot`、`pcb mount-holes` | 先看各自帮助。圆角矩形工具无法表达所有开槽，孔型按制造图选。禁布区与机械铣槽分别建立 |
| 层与规则 | `pcb stackup show`、`pcb.stackup.set`、`pcb config`、`pcb drc-rules`、`pcb diff-pair list/create` | 从现场读层 ID、信号层或内电层类型和网类。确认电气规则后写入差分对。不要用放宽净距来清掉告警 |
| 摆位 | `pcb.component.modify`、`pcb.components.move`、`pcb group move`、`pcb layout-lint`、`pcb silk-align` | 按锚点、层和角度核对物理焊盘移到哪里，保留锁定组。单独改位号时不要改件的放置点 |
| 布线 | `pcb.line.create`、`pcb.via.create`、`pcb.route.delete`、`pcb net-path` | 单网小批，删线只发经核实的具体图元 ID。保护所有既有布线、固定铜和泪滴。绝不对待保留板整板 rip-up |
| 铜区 | `pcb.pour.create/delete/rebuild`、`pcb.fill.create/delete`、`pcb.region.create/delete` | 分别对应动态铺铜、固定铜、规则禁布。区分 source 边界和 poured 实铜。重排优先级时按层核对唯一性及连续性 |
| 原生复查与输出 | `pcb drc`、`pcb check`、`pcb stage-snapshot`、`pcb export-gerber`、`pcb export-placement`、`project export` | 记录调用窗口和文档、原生结果、导出物摘要、层序和回读日期 |

表中斜杠表示可分别选择的操作，例如 `pcb diff-pair list` 或 `pcb diff-pair create`。`pcb.` 开头的操作用 `easyeda apply` 的 action 或 `easyeda call`。其余命令前加 `easyeda`。先核对当前实际命令。若缺少指定功能，记录受影响的检查和可用替代路径，勿虚构成功。

## 3　坐标与候选

内部统一 mm、正面透视和 y 向上。把本项目基准原点换算到编辑器 mil，再用 `Xmil = Ox + Xmm / 0.0254`，Y 同理。壳体图、镜像装配图和 SVG 屏幕坐标要单独换算。区分封装 anchor、bbox 中心、焊盘中心、板框中心线与线宽外包框。正反两面都用实读焊盘坐标，不能把底层再镜像一次。未确认原点前用两个已知焊盘交叉标定。

- 板上移动器件先比较整组，锁定有机械意义的参考点。本例先生成组内位置和旋转的候选表，检查焊盘与通道，再给每个实际 primitiveId 生成 `pcb.component.modify` 的 patch，字段为本次真正改变的 x、y、rotation、layer。移动已布器件时检查旧线是否还在原处。旋转会改变外框，按外框定位要先转后读再移动。
- 布线候选示例见 [route-plan.md](route-plan.md)。使用实读同网引脚、有效线宽和显式换层。预演预期的增加量，列出允许替换的图元集合、受影响的铜区与依赖泪滴。若用多种候选，分开保存输入和计划，不复用队列。
- 同一窗口的调用串行。写入前重复 health 和重新读板，把当前板身份和语义几何与原快照核对。直接哈希用于绑定原输入文件，不要把每次采集的时间戳当成几何变化。审阅计划及预演输出后，仅对已授权且通过预检的候选执行下一步。

```sh
: "${PLAN:?}" "${WIN:?}" "${PCB:?}"
easyeda apply "$PLAN" --dry-run --window "$WIN" --doc "$PCB"
```

预演不会捕获全部实体碰撞。核对无误且用户要求实际修改时，再执行 `easyeda apply "$PLAN" --yes --window "$WIN" --doc "$PCB"`，保留 journal 和 stdout、stderr。不能在日志或计划里保存令牌。

## 4　每批回读

```sh
round=$(mktemp -d)
easyeda pcb dump --window "$WIN" --doc "$PCB" --include-copper --out "$round/applied.json"
```

检查图元增删、网络、尺寸、坐标和锁定件。重铺和保存只用于写入流程。对已确认无严重冲突的阶段执行以下检查点。同面共线段可能由宿主合并，按路径几何验收，并确认原泪滴仍引用有效对象。

```sh
easyeda pcb pour-rebuild --window "$WIN" --doc "$PCB"
easyeda pcb drc --window "$WIN" --doc "$PCB" --json
easyeda pcb check --window "$WIN" --doc "$PCB" --json
easyeda pcb save --window "$WIN" --doc "$PCB"
```

仅在保存结果明确为布尔 `saved: true` 且没有外部并发修改后再重载。检查返回的 reloaded 与 activeRestored 是否为目标板，核对状态和新快照。

```sh
easyeda doc reload "$PCB" --window "$WIN" --json
easyeda pcb dump --window "$WIN" --doc "$PCB" --include-copper --out "$round/reloaded.json"
easyeda pcb stage-snapshot --window "$WIN" --doc "$PCB" --out "$round/stages" --stage saved --fit-mode board
easyeda pcb layout-lint --window "$WIN" --doc "$PCB" --json
easyeda pcb drc --window "$WIN" --doc "$PCB" --json > "$round/drc.json"
easyeda pcb check --window "$WIN" --doc "$PCB" --json > "$round/check.json"
```

未布完时比较未连通网络的变化和新增违规，不能要求此阶段清空所有飞线。若出现真实短路、非目标板变化、失效引用、漏孔或剪断关键线，定位来源，回退本批或从可核实备份另开副本修复。并发更新时保留用户修改。超时后不能盲目重放，先重新读取 journal 和实际状态。

## 5　路径和导出

```sh
easyeda pcb net-path --window "$WIN" --doc "$PCB" --from "$START" --to "$END" --net "$NET" --json
easyeda project export --window "$WIN" --project-uuid "$PROJECT" --out "$round/board.epro2"
easyeda pcb export-gerber --window "$WIN" --doc "$PCB" --unit mm --out "$round/gerber.zip"
easyeda pcb export-placement --window "$WIN" --doc "$PCB" --unit mm --format csv --out "$round/placement.csv"
```

`net-path` 的 `--through` 检查指定焊盘顺序，`--layer` 限定单层，排除过孔。图算法找到一条路径不排除并联旁路，显示断开也可能因铺铜或异形焊盘未纳入。按 [验收步骤](acceptance.md) 解析导出物。会话中也使用了官方动作 `pcb.export.gerber`，按返回的 artifactPath 和文件摘要核对 ZIP。输出应复制到确定目录，不能依赖工具临时文件长期存在。
