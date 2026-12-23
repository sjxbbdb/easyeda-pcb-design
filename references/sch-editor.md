# 嘉立创专业版原理图操作

本机命令按 `easyeda-agent v1.17.1-dev.3` 核对。运行时以安装态帮助、`easyeda actions` 和 `easyeda-agent` 当前参考为准。下列片段按任务选用。离线模式无需连接现场，不能向其他窗口试写。原生操作只用受控 CLI、typed action 和 apply，不用直接写数据库、任意桥接代码或手改回读。

## 分清操作入口和目标

- 本技能现有的 `easyeda health` 和 `easyeda actions` 属于配套的 easyeda-agent。[官方命令行客户端](https://prodocs.lceda.cn/cn/api/guide/cli.html)使用 `lceda-pro` 或 `easyeda-pro`。先确认可执行文件、版本、当前帮助、操作权限及真实文档标识。两套接口的命令、会话和回执不可混用。一个入口离线不能推断另一个也离线，不能因此绕过原授权或另开同名工程。
- 接手文件先确认格式。`.epro2` 是归档，`.eprj3` 是展开工程目录中的项目文件，`.eprj2` 是客户端数据库。仅支持 `.epro2` 的读取器不能直接套在另两种格式上。优先使用已授权的原生导出，保留版本和目标板组。不要用改扩展名或直接改数据库来转换。
- 官方 CLI 的顶层 `ok`、方法实际返回值、磁盘文件和重新打开后的工程内容分开检查。只读操作不保存或切换模式。写操作先确认目标，编辑器回读、保存及独立复查仍遵循原验收流程。

## 先跑一张离线样例

在本技能根目录运行。兼容 CLI 装好即可，不需要打开嘉立创。

```sh
out=$(mktemp -d)
python3 -B scripts/sch_example.py "$out/ldo"
python3 -B scripts/sch_audit.py assets/ldo-pins.tsv "$out/ldo/manual-plan.json" --baseline "$out/ldo/auto-plan.json"
```

打开[自动排版预览](../assets/ldo-auto.svg)和[调整后预览](../assets/ldo-manual.svg)对照。两幅随包简图由本机练习生成，也可重新运行并打开输出的 auto.svg 和 manual.svg。前者由 `sch lib-layout` 自动摆放。后者从同一份实测元件的 anchor、引脚和外框整体平移，不旋转，不改网。在[生成脚本](../scripts/sch_example.py)中看 `authored` 如何把输入支路、输入和输出各自的地、输出电容组画清楚。电容上下端各落在对应的同一根干线上。U1 的两只 VOUT 分别保留，不能漏掉散热端。两组源数据都走 `sch compose`，对照 `expectedPinNets`、原始连接和[练习脚表](../assets/ldo-pins.tsv)。简化图由对应的模块几何生成，不能以重新排布的另一幅图验收同一方案。

这个样例用于学操作与排版。源自 [MIT 许可的 easyeda-agent 样本](sources.md)，原始器件来源和适用边界随样本保留。练习脚表来自样例，不能作为独立电气背书。自动版存在左侧电源和地朝向不便阅读的问题，调整后两个输出电容在同一排。预览会简化元件，标值或位号可能贴近引线。`sheet-bbox-fallback` 只按纸张外框计算。还需官方导图核文字和内框，不能把样例的纸张、坐标、占位工程或未核的电气参数用于生产。脚本仅接受固定样例，不下发队列。

## 1　创建或定位

```sh
easyeda --version
easyeda health
easyeda project create --help
easyeda sch compose --help
easyeda sch compose schema > "$out/schema.json"
```

`out` 是本轮独立目录。先查用户已有工程、绑定、活动页和未保存工作。已有项目避免重建。需要新建且已授权时用以下对应操作，每步读回再继续，示例里的变量来自前一步真实返回。

| 场景 | 入口 | 确认点 |
|---|---|---|
| 新工程 | `easyeda project create --window "$WIN" --name "$NAME" --open` | 工作区、是否创建、打开、部分成功及工程 UUID。若创建成功但打开失败，定位原工程，不重复建 |
| 新的空工程无板组 | `easyeda board new --project "$PROJECT" --name "$BOARD"` | 同时创建板组、原理图、首图页及 PCB。回读 verified 和对应的三个文档标识。纯原理图需求先考虑已有图纸，若不得建 PCB 就不使用此操作 |
| 已有工程 | `easyeda board list --project "$PROJECT"`、`easyeda sch pages --project "$PROJECT"`、`easyeda doc ls --project "$PROJECT" --json` | 记录板、原理图文档 SCH、页 PAGE、PCB UUID 的关联。两窗口同名则核实各自最新内容，无法唯一路由时按窗口隔离 |
| 追加、命名页 | `easyeda sch page-new --project "$PROJECT" --schematic "$SCH"` 和 `easyeda sch page-rename --project "$PROJECT" --page "$PAGE" --name "$TITLE"` | 父文档和图页不是同一个 ID。先确认本次没有自动增页 |

## 2　采集和源数据

用 `easyeda health` 核对 `WINDOW`、`PROJECT` 与 `PAGE`。每张图页使用独立目录。导出时把窗口与目标工程 UUID 成对指定，先确认当前版本 `project export --help`。本次 v1.17.1-dev.3 要求显式指定窗口。保存后 `doc reload` 回执里的 `reloaded` 和 `activeRestored` 是 UUID，分别对照要重载的页和应恢复的活动页，另查 `saved` 布尔值。`--doc` 和跨页读取会切换活动页，不允许改变视图时用用户提供的快照。保存改前原生包，不对只读任务执行 save 或 reload。

```sh
out=$(mktemp -d)
easyeda project export --window "$WINDOW" --project-uuid "$PROJECT" --out "$out/before.epro2"
easyeda sch connectivity --project "$PROJECT" --all-pages > "$out/before-ir.json"
easyeda sch list --project "$PROJECT" --doc "$PAGE" --include-device-identity --include-pins --include-bbox --include-wires --include-page-primitives > "$out/page-before.json"
easyeda sch designator-geometry --project "$PROJECT" --doc "$PAGE" --out "$out/refs.json"
easyeda sch sheet-geometry --project "$PROJECT" --doc "$PAGE" --json > "$out/paper.json"
easyeda sch export-image --project "$PROJECT" --page "$PAGE" --scope page --format svg --out "$out/page.svg"
easyeda sch sheet-geometry --from-svg "$out/page.svg" --json > "$out/borders.json"
```

核实回执中实际产物位置及非空内容，必要时改用其返回路径。只读 `sch read` 只提供语义概要，`sch list --all-pages` 可能缺非活动页引脚。精细几何逐页采集。按原厂 MPN/封装核 `easyeda lib by-lcsc --lcsc "$CNO"` 的候选。放置使用 libraryUuid 与 deviceUuid，编辑实例使用 primitiveId，原理图到 PCB 核 uniqueId。不能互换。

在目标副本中建立下列数据，完整示范见[四件布局输入](../assets/ldo-layout.json)。比对现场 `sch compose schema`，不要猜字段。

- `connectivity` 是 1.4 逐脚连接。components 保存稳定 ID、位号、器件库身份、页、完整 pins。nets 用稳定 ID、名称和范围。connections 用 componentId、pinNumber、netId。明确 NC 用 `noConnected:true`。已知悬空和采集不明分别保留，未知不能补成 NC。
- 实测值包括每种姿态的锚点、外框、引脚端点与朝向、位号框和纸张内框及图签占位。原理图 y 向上，1 raw 为 0.01 英寸，5 raw 对齐本机连接网格。10 raw 可作视觉节拍，不挪动合法的半格引脚。PCB 的 mil 和原理图的 raw 分开处理。
- `layoutModules` 为自动摆放定义核心、专属外围、attachTo 脚、各网策略。`lib-layout` 的输出才是 `compose` 所需的 modules、placements、wires、flags，也可自行从实测数据计算。模块只整体平移一次，端点和文字同步移动。`sheetBorder` 为实测绘图内框，`keepouts` 包含图签。缺测时标出范围。
- 一般布局可用 `sch layout-plan --zones`、`sch layout-sheet-plan`、`sch layout-render` 分区试排。`--lib` 读取 Lib 输入。局部预览或 `--diagnostic` 结果不能代替完整页或成功计划。不要把示例的电容值、库 UUID 或外框替换几个字符串就当新产品设计。

### 放件前先看空页

新图纸也可能有可见的 `Name`、`Description` 或绘制人属性。在录入图签后，查看真实页属性、纸张边界、图签格和整页预览。核当前 CLI 的 `sch check` 与 `sch attribute-move`，如需移动文字，用实际对象 ID 与原值作保护，保持公式、标值、可见性和位号。属性写入后再取放件基线。原生图签可能多次呈现同一字段，逐处查看。

实跑中两个图签属性的 y 值为负，编译与脚网对账均通过，现场严格检查仍在保存前报告 `out-of-sheet`。此时引脚、线和属性可能已经改变。先读实际图面和脚网，再定点修复并完整复核。不能把失败的队列当作全未写入，也不能把位号外框当作所有可见文本的范围。实际导图中还要查长型号穿过模块边框、换行压格。

### 编译和预览用不同输入

- 对照本机 `sch compose schema`。在 v1.17.1-dev.3 实跑时，连接表 `components[].device` 用 `libraryUuid` 和 `deviceUuid`，采购编号另留在 BOM。`keepouts[]` 直接写 `minX/minY/maxX/maxY`，不要嵌套 `name/bbox/hard`。校验拒绝字段时，修订源文件后重新编译，不改受保护的执行队列。
- 单模块、单框、完整 1.4 连接表的已编译计划可以用[预览转换脚本](../scripts/compose_preview.py)。`componentIds` 和 `pinStates` 位于预览的 layout 层，由计划中的位号、组件身份和明确 NC 生成。不要用图元 ID 猜组件身份。转换保留每个器件、引脚、导线和标记的几何，输出到新文件。缺脚、网名冲突或未知脚时拒绝。

```sh
python3 -B scripts/compose_preview.py "$PLAN" "$out/preview-input.json"
easyeda sch layout-render --from "$out/preview-input.json" --out "$out/preview.svg"
```

此预览只看局部布局。仍须检查图框和图签、运行完整现场检查、保存重载并复核原生导图。多模块沿用 `layout-plan --zones` 对应的完整输入。

## 3　离线编译和执行

```sh
easyeda sch lib-layout --from "$SOURCE" --out "$out/composition.json"
easyeda sch compose --from "$out/composition.json" --out "$out/plan.json"
python3 -B scripts/sch_audit.py "$PAGE_PINS" "$out/plan.json"
```

`PAGE_PINS` 仅包含本页目标引脚。已有完整自编模块时从 compose 开始。核读计划、纸张边界来源、全部模块、连接和未验证项。先小范围试一页。下列队列示例针对已核实的空白目标页。源文件、页与当前快照必须一致。

```sh
easyeda sch compose --from "$out/composition.json" --before "$out/page-before.json" --out "$out/checked-plan.json" --playbook "$out/queue.json"
easyeda sch apply "$out/queue.json" --project "$PROJECT" --doc "$PAGE" --dry-run
```

- 已有页尽量局部修改。确需整页重排且已有明确权限、完整备份并查清其他图元时，同一批绑定件使用 `--replace --preserve-instances`。这仍会重建绘图内容，提前核对注释、图框和其他对象能否保留。不能拿 `--replace` 作为出错重试选项。
- 同时改引脚连接时另加 `--connectivity-edits`。按 schema 填原始 before 和 source 的 SHA-256 以及每个变化脚的 componentId、ref、pinNumber、pinName、前后 net 和 noConnected。更换器件不走保留实例的改网流程。
- 现场重读工程和受保护目标未变，检查动作范围和预演后，已授权才用 `easyeda sch apply "$out/queue.json" --project "$PROJECT" --doc "$PAGE" --yes`。保留 journal。每批检查是否出现弹窗、部分写入或错误，失联后先重采，不盲重放。
- 对小批局部动作，`sch place --lib … --uuid … --designator … --x … --y …` 使用实测姿态和单位。`sch autoconnect --pin U1:3 --kind power --net +5V --dry-run` 只演示候选短桩，实际网络由手册确定。`sch wire --points '[[100,200],[120,200],[120,220]]' --net EXAMPLE` 只展示局部折线格式，实际点取自端点。`sch no-connect --designator U1 --pin 23` 只用于明确未接的真实引脚。这些片段选用时补 `easyeda`、工程和页绑定。不要用全引脚扇出替代闭合的功能电路。
- 完成后进入[逐页复验](sch-review.md)。只有离线编译成功时不得宣称已经画进工程。
