# 从空白工程到多页验证

## 新建和隔离

1. 先用最小任务书记录用途、必须功能、使用者、允许放宽的条件、样机如何判定成功。把外设、线材、固件和台架一起列入范围。独立试跑只给新名称、要求和可写路径，子任务无需旧工程历史。主会话复算结果，指定一人操作现场。
2. 空工程的创建回执要区分已创建、已打开和部分成功。把窗口 ID、工程 UUID、板组、原理图文档和页 UUID 记在本轮操作记录中。看见窗口不等于连接器已绑定，重启后旧 ID 会失效。只认正确工程的唯一连接。其他窗口有未保存状态时不能经由丢弃改动来切换。
3. 先按[编辑器步骤](sch-editor.md)在独立目录备份，写入前查目标，写入串行，预演后按页或小批提交。中断先查实际落地差异，再补缺。导出和重载读回均要核实文件、UUID 及页数。原理图阶段以电路、逐页官方渲染和原生审查为终点，保持空 PCB，除非已具备并获准进入 PCB 阶段。

### 从空首页创建独立单板

- 先读 `easyeda health` 的标准输出，诊断文字另存。实跑的 dev.3 没有 `health --json`。应用进程出现到首页注册可能相隔几十秒。只看 `found.raw.windows` 的实时上下文，`autosave` 中可能仍有旧工程的 UUID。按配套技能有界复查，未连接时先做离线工作。
- 核实空首页后，用当前 CLI 帮助确认 `project create --window … --name … --open`。若创建与打开结果不同，先核已返回的 UUID，再查现状。不得重创同名工程或丢弃另一个窗口的未保存内容。
- 记录新一轮 health、project info、board list 和 doc list。实跑中 `result.projectName` 为空但回执的 `friendlyName` 和上下文正确，且已自动生成板组、原理图、P1 和 PCB1。先核绑定，再决定是否需要补文档。图页的父级是原理图 UUID，PCB 的父级是工程 UUID。页和原理图的编号不可互换。

```sh
python3 -B scripts/new_project.py "$NAME" before.json create.json after.json info.json boards.json docs.json
```

[新建工程回执核对](../scripts/new_project.py)只比较上述顺序的原始 JSON。在同一已验证窗口、单板单页的这条路径下，0 表示身份链匹配，2 表示范围不符或证据有缺口。重连、已有多个板组、空容器或待建图页另查实际绑定。回执不能证明文件从未修改、窗口状态仍有效或图纸为空。每次写前仍核 UUID 和当前内容。

## 资料、工作表和供电工况

从技能根执行。`R` 为设计输入目录。初始化不会替换现有目录。复制模板时先看项目有无同名文件。

```sh
python3 -B scripts/input_review.py files "$REF"/*.pdf "$REF"/*.zip
python3 -B scripts/project_flow.py check "$R" --stage architecture --revision "$REV" --hardware
python3 -B scripts/input_review.py power "$R/power-cases.json"
```

- 检查 PDF 签名与尾部、PNG 签名、ZIP 项目与 CRC、SHA-256。只读，不解压执行。对照实物料号、封装后缀、修订和原厂图号另做内容检查。网页 200 可能得到 HTML。一个压缩包内的原理图、板和 BOM 可能有三套修订号。资料获取失败时记录厂家直链和实际验证范围。
- `pins-work.tsv` 和 [pins.tsv](../assets/pins.tsv) 同表头。工作表可用 `net`、`nc`、`unknown`、`logical`。前者和逻辑针位需网名，NC 和未知脚留空。逻辑针位只用于未锁定线束的接口假设。每个脚要给原厂出处或尚待确认的原因。确定的子集进入 pins.tsv，工作表若存在必须一起检查。架构阶段列出未定项，原理图阶段起阻塞。只有表头、同一脚冲突、缺少真实连接均要修复。原理图完整意图另含外围器件，按实际符号脚建立，保留从手册到符号的转换表。
- [完整项目初始化](trace.md)自动提供 [verification.tsv](../assets/verification.tsv)。旧记录缺表时再单独复制空模板，保留已填内容。未分配位号见[待定项的填法](trace.md#位号或引脚还没定时)。按模块一行，将 block 与 blocks.tsv 的 id 对齐。refs 和 checks 可用逗号分列位号及检查 ID，due 与对应检查一致，rationale 写验收理由。只有纯管理项才能用 `-` 省略位号，并在 architecture 验收。完整产品的必需硬件需求要能追至 prototype 或 release。文档审核通过不能消除硬件实测缺项。
- 电源输入见[算例](../assets/rail-example.json)。同一中间电源的并联分支各列输出电压、效率与负载电流。每个末端负载只计一次。下游稳压器已计入父级预算时不能再列；若父级未包含下游，先将其按效率折算。active 填负载名列表或 all，charge_W 是充电支路消耗的源转换后功率，bus_V 为中间电压，source_eta 是入口到中间总线效率，limit_A 为该工况实际允许的入口电流，未知填 null。报告源端需求和余量。超额、未知返回 1，输入错误返回 2。另查静态电流、冷启、关断反灌、插拔、充电抢占、掉压和热，不能用平均预算替代。USB 源宣告能力与板上实际限流两者取严。
- 对一个 SDMMC 主机带两槽、多种显示与相机时钟共享等情形，先看软件驱动对并发、互斥、DMA、缓冲区和时钟的限制，再写持续负载验收。分配了不同引脚仍需要实测。

## 从库符号到正式图页

- 区分芯片管脚序号、GPIO、符号编号、封装焊盘和机械触点。原生库同号多焊盘是常见现象。用原厂封装图逐个对位置、数量、间距及电气归属。双面触点座要画主板→排线正反面→转板→负载的针位表，查两端上拉、掉电与单端供电。例，如果转板已有 1.8 V 复位上拉，母板同阻值上拉至 3.3 V 会让静态点约为 2.55 V，须查绝对最大值和拉低能力。
- 按真实端点和旋转计算首段，检查 USB 外壳上下脚的错位引出。近端滤波并联到芯片供电与地，版图看环路与路径。并联组共享一条有网名的主线，分支从实际端点按几何相接，避免每段重复赋同名。形成连接树后可重读整组验证，防止继承失效和误并。检查重复网名警告时先导原生 PDF，再改图和重新验证。
- 用 `sch frame apply/check` 为手工功能区加标题。图签写入成功也可能落在纸外。由 `sch list --include-page-primitives` 取该页纸张属性的完整原值，使用 `sch attribute-move`，设置 `ownerType=sheet`，只移动 Name、Description 或 Drawed 的坐标。保留必填字段可见。核对图框、图签、位号、网络名和器件属性是否越界以及跨分区。
- 引脚相同仍可能料号或标值错误。先定器件身份、网络意图和关键连接，再读回。不能把出错的读回反生成期望。拆掉 0 Ω 测流位后，稳压器、输出电容与反馈上臂应保持局部闭环。门控电阻要确保控制器与负载分处两网。分别验证两种装配选项和掉电方向。

## 可重放的对账

```sh
A=assets/path-example
python3 -B scripts/check_paths.py "$A/pins.tsv" "$A/paths.json" "$A"/page*.json
python3 -B scripts/check_paths.py "$INTENT" "$CONSTRAINTS" "$READBACK"/page*.json --archive "$PACKAGE"
```

[两页合成样例](../assets/path-example/paths.json)仅演示字段。真实输入为同一次保存重载后逐页的 `sch list --include-pins --include-wires --include-bbox` JSON，每页文件名唯一，且每个目标图页均在内。先复核工程和页表再运行。每个 groups 子数组列出必须同网的端点，各子数组相互隔离。可在 parts 中按位号核对 supplierId、manufacturerId、footprint、value、addIntoBom。repeatedPadNumbers 按位号、焊盘号给出批准的总数量，大于 1 的项要写依据。传入原生包时，脚本通过符号的封装 UUID 比对封装 PAD.num。仅支持技能的 [board_data 读取器](../scripts/board_data.py)可解析的原生包。匹配不涵盖实际接触方向、几何尺寸及 PCB 焊盘网。

检查脚本比较命名网和显式 NC，列出单脚网供核实，不能裁决隐含连接、匿名局部网络、穿越器件的模拟行为或跨项目数据。保留原生全页 connectivity、`sch nets --strict`、逐页 `check --strict`、`layout-lint --strict`、`bridge-check`、`drc --strict` 和官方网表。最后把每个图页的检查结论与测试缺口分开列出。仍须运行项目自身的审查和实测流程。
### 替料时核对上电采样和运行功能

替换具体器件前，将原料号、候选料号、封装图、上下电顺序、各脚在未供电、采样、运行、复位和故障期间的状态并排比较。特别检查从模式输入切换到推挽输出、开漏状态脚切回总线、默认屏蔽中断、使能复位和运行中重新采样。查看寄存器是否持续更新，不能从寄存器可读推出它跟踪外部变化。

同号引脚复用检查可运行 `python scripts/pin_modes.py 原理图.enet 替料约束.json 回读A.json 回读B.json`。它先验证全板物理焊盘和网络，再比较指定器件的手册定义与实际电源网。配置包含 `project`、`pcb`、`ref`、`original`、`candidate`、`source`、`mode`、`rails` 和 `pins`。rails 将已核实的每个直连电源网标为 high 或 low。pins 必须列出全部脚号。示例中的第 3 脚是采样后输出。

```json
{"3":{"function":"PORT/DEBUG_N","phases":{"start":"input","running":"push_pull"}}}
```

角色为 input、hiz、open_drain、push_pull、supply、ground、passive、analog_io 或 nc。脚号变化的替料须先建立新映射。脚本只查给定角色与直连电源的部分冲突，无法推断引脚属性、上拉阻值、漏电、地址时序、器件内部偏置或耐压。脚本返回 1 时按输出和原厂原文复核。零命中仍需要完整手册审查。

USB-C 的 Rd、默认电流、已配置、挂起、电量不足恢复、无电池和同连接内通告降档分开列证据。对只在 Attached.SNK 时报告一次的器件，轮询不能代替动态通告跟踪。把限流之外的检测支路、TVS 漏电和上电瞬态计入总输入。检查弱源下控制器能否先于大负载工作，按最低许可状态设计复位和掉电行为，台架复核控制失效、超时、重插和反灌。
