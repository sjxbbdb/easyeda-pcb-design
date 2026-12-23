# 审图、改错、同步

## 先分清三个问题

1. **这张图应该这样接吗。** 以需求、原厂手册、参考设计、状态表及计算为依据，检查[各模块电气](circuit-review.md)。逐脚写目标，优先独立于编辑器输出。只用已有图生成期望值，最多能证明没有新增差异。
2. **编辑器实际这样接了吗。** 检查所有器件实例和物理脚号到网及 NC，另核局部真实直连、交叉与逻辑。跨页、电源域和隐式连接在全工程层面复核。
3. **读图者能看懂吗。** 分别看导出的整页与高密区域，追线并记录指向具体对象的结果。报告中分开给电气、操作、几何、视觉及未验证项。

## 外部工具说“全部识别”时

把原厂手册、工程中的实装料号和工具实际采用的模型逐一对上。分三步查覆盖，结果分别记录。

1. **器件。** 按页和位号核对实装、未装、未识别及重复项。缺失项必须能追到原图，不能只看匹配率。
2. **替代。** 列出原料号、映射后的型号、替代原因和有效范围。开发板模型代替裸芯片、通用稳压器代替实装芯片时，逐项复核供电、使能、压差、启动、稳定性和引脚定义。未证明等效的参数不能用于选型或定值。
3. **端点。** 对比转换前后每个关键网的 `位号.物理脚号` 集合，列出丢失、合并、重命名和额外连接。供电源与负载、地、裸露焊盘、射频与跨页端点单独查。工具有意省略的对象也要写明哪些结论无法得到。

[Litz 公开映射测试](https://github.com/Litz-Sim/litz-easyeda/blob/de9cb2c39701df2f29a41b5769f43e5dade00bbd/tests/mapper.test.ts#L272-L361)同时断言未映射数为零、ME6210A33M3G 使用 AMS1117 类模型、ANT 未进入输出端点。该测试描述模型的取舍，不证明两个器件可互换，也不代表真实板上天线断开。

## 现场逐页

按[采集流程](sch-editor.md)绑定唯一现场。页码和 UUID 成对记录。下例各命令独立保存退出状态及原始输出。只读任务略过保存、重载与同步，按实际权限选择是否允许切页。

```sh
round=$(mktemp -d)
easyeda sch layout-lint --project "$PROJECT" --doc "$PAGE" --strict --json > "$round/lint.json"
easyeda sch check --project "$PROJECT" --doc "$PAGE" --strict --json > "$round/check.json"
easyeda sch bridge-check --project "$PROJECT" --doc "$PAGE" --json > "$round/bridge.json"
easyeda sch drc --project "$PROJECT" --doc "$PAGE" --json > "$round/drc.json"
easyeda sch export-image --project "$PROJECT" --scope page --page "$PAGE" --format pdf --out "$round/page.pdf"
easyeda sch connectivity --project "$PROJECT" --page "$PAGE" > "$round/page-ir.json"
python3 -B scripts/sch_audit.py "$PAGE_PINS" "$round/page-ir.json"
```

核 `result.findings`、检查覆盖、器件/引脚/导线清单、告警归属和关键电路。严格布局逐活动页做。SDK DRC 可能仅返回布尔或汇总，警告不一定导致非零退出。检查返回 `blocked` 或未覆盖时不能记成 0 个错误。检查视图未显示的 DNP、未转 PCB 件、电源单元和自定义封装也要人工核对。

| 症状 | 定位方法 | 正确的返修动作 |
|---|---|---|
| pin-exit | 从引脚世界坐标朝外的向量，检查首段和末段是否沿轴离开，核镜像与吸附 | 改姿态或外围位置，重测后先直出再拐。禁止从脚背后穿出 |
| wire-through-body | 逐段检查路径与本体、外置文字、其他元件脚和标记的实际交集 | 调整回路或增加正交过渡，避免仅凭整条折线外框判断 |
| 标记反向或重叠 | 看引线、锚点、方向、文字朝向和真实信号方向 | 使用非零短桩，必要时错开长度或先竖后横。重新读标记所挂导线和真实网络 |
| 器件出框或标题遮挡 | 对照 SVG 内框、图签、模块框、笔画、标题及全部可见文字 | 缩短支路、重排、拆完整模块。部分越框也要检查，不能只看 DRC |
| peripheral-not-direct | 追指定核心脚到对应外围的连续物理线树。排查两个孤立同名标签 | 恢复局部实连或依据真实功能纠正归属，不靠取消分组绕过 |
| 误接、浮脚、重名或漏 NC | 查异网端点、T、共线接触、旧旗标、同名跨页、引脚未吸附、歧义或断头 | 用稳定实例核实受影响分支的所有端点，局部修正后全页追网。禁止把未知改 NC 来清零 |

### 目视怎么做

- 整页按实际纸幅检查功能顺序、空白、图签、版本、标题、输入输出方向与跨页索引。小块看核心脚、拐角、交叉、分支、标签朝向、位号和参数有无压字。密集区放大查看，逐条追到两端，尤其极性、差分、易混相邻脚和上下拉。
- 交叉先在图中定位，再查相交两段端点、节点库存和两侧真实脚网。检查无关网络不会借同名或旧短桩相连。黑白打印预览确认不依赖颜色辨别极性和选配状态。
- 每页留下官方导图位置、区域、读图结论和剩余问题。只有几何数据就标“尚未目视”。更新文字、批注或位号后也应重导、重看受影响的页。

## 每批写后与跨页

1. 保留上述证据。必要的修正回到源数据做。稳定后 `easyeda sch save --project "$PROJECT" --doc "$PAGE"`，核实返回布尔 `saved:true`。只有已保存、无并发冲突后运行 `easyeda doc reload "$PAGE" --project "$PROJECT" --json`。重新取全量快照，重做本页检查和渲染。异常重连先比对已写部分，不能重复建件。
2. `easyeda sch connectivity --project "$PROJECT" --all-pages > "$round/all-ir.json"` 和 `easyeda sch nets --project "$PROJECT" --all --json`。按页清单核覆盖，检查同名不同域、拼写、极性、单端网络、多驱动以及跨页端点。`easyeda sch netlist --type kicad --project "$PROJECT"` 可作第二种输出，按回执取文件，核格式转换的局限。
3. `easyeda sch connectivity-diff "$out/before-ir.json" "$round/all-ir.json"` 查实际变更。纯排版要求连接、元件身份和属性不变。改电路仅允许预期差异。`easyeda sch design-diff "$out/checked-plan.json" "$round/page-ir.json" --exit-code` 比对同页，关注 coverage.unverified。退出 3 代表目标或证据问题，不能解读为已同步。
4. 把跨页信号记入[逐页记录](../assets/schematic-review.md)。以屏幕时钟为例，从发送脚查到缓冲器输入，再从缓冲器输出查到连接器。核供电方向、引脚编号与参考地。

## 独立逐脚检查工具

在方案阶段，按 BOM 的实有位号逐件列出手册脚数和明确 NC。按唯一的“位号、脚号”对求和，重复焊盘数另记。后续将这一独立小计传给脚网比对。例如 1 枚五脚芯片加 6 个双脚件有 17 脚，含 1 个 NC，已连 16 脚。

```sh
python3 -B scripts/sch_audit.py pins.tsv readback.json --planned-pins 17 --planned-nc 1
```

参数只用于有相应计划的检查。若 `plan_differences` 非空，工具返回 1。检查设计范围、漏件或重复统计，修正原计划并保留理由。即使两张表都漏了同一器件，这一步仍能发现数量不符。总数相等仍逐脚核网，未分配焊盘本身无法证明设计上的 NC。

[sch_audit.py](../scripts/sch_audit.py) 用 UTF-8 TSV。目标列为 `ref pin state net source`，制表符分隔。state 为 `net` 时填精确网名，`nc` 时留空网名并写明依据。普通脚填手册图号或决策编号。重复位号和脚号组合拒绝。先核源表是否完整，禁止从实际快照反抄来证明参考电路正确。

```sh
python3 -B scripts/sch_audit.py "$INTENT" "$OBSERVED_IR"
python3 -B scripts/sch_audit.py "$INTENT" "$OBSERVED_IR" --baseline "$BEFORE_IR"
python3 -B scripts/sch_audit.py "$INTENT" "$READBACK_TSV" --mode readback
```

默认模式接受 EasyEDA 1.4 connectivity 或含该字段的组合计划。后者只能检查计划。脚号、位号及网络逐字比较。`readback` 供独立读取的同口径表使用，列同目标前四列，允许实际状态 `unknown`、`open`，两者都不会匹配 NC。结果 0 表示表内一致，1 表示差异，2 表示格式、证据或支持范围有问题。含 issues 的输入需先看原始问题，不能删记录求通过。重复的层次网名、多单元共用位号、复杂复用或不完整数据另查原生导出。默认只查脚网，脚本不查实际渲染、电气指标或端点之间真实线树，不代替原生 diff。

**只改排版时加上 --baseline。** 对照同一范围的两份独立 1.4 源数据或组合计划，除脚网外还会识别现有的实例 ID、库器件、脚名与类型、封装、标值及部分属性差异。按位号对齐，不比较坐标。看 pin_changes、attribute_changes 和 unverified_fields。缺少属性时另取真实库、BOM、原生实例及封装证据。返回 0 不能证明缺失字段一致。离线练习中将 C2 从 10 µF 改为 100 pF，连线完全相同，只有带基线的对照会报告标值变化。单纯删除 C2.1 的线而保留目标连接时则由 compose 的真实线树检查发现。两项不能互代。

对照两份逐脚表时用 `--mode intent-pads`。输入均为 UTF-8 TSV，表头依次如下。原理图表中明确不接填 `明确未接 NC`。PCB 侧空网仅能证明未分配网络。脚号与物理焊盘数分开比较，同号多片焊盘不能丢失。

```text
页码	位号	脚号	脚名	保存重载后的网络	焊盘数量	原理图与 PCB 实际焊盘对比
位号	脚号	网络	实物焊盘数	与既有逐针表相符
```

可复现的正反例见 [test_intent_pads](../tests/test_hardware_flow.py)。通用四列表直接用 `--mode readback`。

## 同网与分网核验

先写出必须同网和必须分网的端点，再用独立读取的脚表核查。以 [TI TPS5450 第 3 页](https://www.ti.com/lit/ds/symlink/tps5450.pdf#page=3) 为例，0.01 µF 自举电容跨 1、8 脚，输入旁路跨 7、6 脚，6、9 还要同地。检查电容两端各自连到目标，再验证两目标不短接。自举、输入旁路、输出储能、反馈和去耦的接法分别按功能判断。检查电流回路还需查看实际铜形和回流。

用[脚网关系检查工具](../scripts/pin_relations.py)运行 `python3 -B scripts/pin_relations.py rules.tsv readback.tsv`。规则文件以制表符分隔，列名和示例如下。

```tsv
ref_a	pin_a	relation	ref_b	pin_b	source
U1	8	same	C1	2	https://www.ti.com/lit/ds/symlink/tps5450.pdf#page=3
U1	1	different	U1	8	https://www.ti.com/lit/ds/symlink/tps5450.pdf#page=3
```

实读表沿用 [sch_audit](../scripts/sch_audit.py) 的 readback 四列 `ref pin state net`，制表符分隔。状态 net 有网名，其余 nc、open、unknown 网名留空，关系所需端点遇缺项或非 net 一律报未决。退出 0 仅为指定关系通过，1 有冲突或未决，2 输入错误。检查使用同一设计范围内的规范网络 ID，先解析跨页和本地网。执行前按版本、装配选项和器件变体分表。升级替代料时还要查额定值、脚序、启动模式、极性与其他未列端点。该工具不能发现未声明的误连、同名异网或跨元件的反灌路径。

### 网名变化、分网和合网分开核

同一版本把独立意图表分别与原理图导出、PCB 脚表对照。可先用[嘉立创网表对比](https://prodocs.lceda.cn/cn/schematic/netlist-comparison/)导出差异。记录引脚属性与导出网表各自的值。[同一脚重复时后写覆盖、直接网名优先](https://github.com/Litz-Sim/litz-easyeda/blob/de9cb2c39701df2f29a41b5769f43e5dade00bbd/src/schematic.ts#L186-L221)可能隐藏冲突。在建立索引前先查一个物理脚被分到不同网络的情况。多铜片同脚、网桥和跨页作用域先核实，保留所有焊盘实例。

1. 列缺脚、多脚、NC 变化和未决脚。空值不能自动转成 NC。剩余端点用位号和保留前导零的脚号标识，逐网列出完整端点集合。
2. 从旧到新映射，一网分成多组要查断开。从新到旧反查，多网合成一组要查短接。两边漏了同一端点时，用手册与独立脚数计划发现遗漏。先把有意改线和位号调整列作授权差异。
3. 集合一一相同而名称不同，标为别名候选。继续查极性、功能命名、差分配对、网类、阻抗规则和固件绑定。保持原有精确网名检查，不能自动放行或改名。

[KB84 的分组方法](https://github.com/xiaotian-R/kb84-ai-eda/blob/2d35f4830bfb0e014e4e06284a4b9f8dc55b7d7b/reproduce/03_%E5%B7%A5%E5%85%B7%E4%B8%8E%E6%8E%A5%E5%8F%A3/compare_nets.py#L41-L67)可作对照。按 KB84 contributors 的[硬件网表](https://github.com/xiaotian-R/kb84-ai-eda/blob/2d35f4830bfb0e014e4e06284a4b9f8dc55b7d7b/hardware/N32H473_KB84_PCB_V1_5/netlist.json)和[验证记录](https://github.com/xiaotian-R/kb84-ai-eda/blob/2d35f4830bfb0e014e4e06284a4b9f8dc55b7d7b/verification/evidence/copper.json)独立统计，222 组已分配网络里有 188 组名称不同，端点集合均相同。另有 13 个空值单列。按[项目分类许可](https://github.com/xiaotian-R/kb84-ai-eda/blob/2d35f4830bfb0e014e4e06284a4b9f8dc55b7d7b/LICENSE.md)归纳。分组一致只证明记录对应，实铜连通、端点设计和空脚用途分别验收。

## 到 PCB 的交接

保存原生工程、图纸、BOM、逐脚表、未决事项、固件映射以及机械和网络约束。若授权转板，备份目标 PCB，确认板组 UUID、原理图文档与目标板绑定，先查变更清单、封装、DNP 和已有走线。特别关注同名换件、焊盘减少、网络重命名、封装方向、用户锁定件与关联 ID。

用 `easyeda pcb import-changes --window "$WIN" --doc "$PCB" --schematic "$SCH" --no-ensure-board` 对已绑定的板导入。不要为填满属性栏盲加 `--sync-attrs`。导入可能返回成功却没有预期增量，须比较前后 uniqueId、位号、料号、所有物理焊盘网络、安装面、孔、封装及飞线。未完成先查绑定和导入范围，禁止反复同步。再按[板级工作流](editor.md)保存重载和复验。

### 从当前原理图对照到物理焊盘

同一工程内有多个板组时，先用板组清单和页面 UUID 确认目标原理图与 PCB 的归属。保持用户修改，记录活动页。在对应原理图下导出 enet，返回原 PCB 后回读并比较编辑前后状态。历史逐脚表的电气网络可能仍相同，但封装变更会影响同号焊盘数量和机械脚编号。

```sh
python scripts/enet_lands.py fresh.enet round-A.json round-B.json --project "$PROJECT_UUID" --pcb "$PCB_UUID" > enet-lands.json
```

只读比较 enet 2.0.0 与一个或多个同版抓取。按器件唯一编号和位号双重定位，对每个物理焊盘核对脚号与网络。同号焊盘逐个列出。输出保留空网，需另核 NC、固定脚和工艺孔。符号未列出的额外图元仅接受明确无网、非金属化的圆形通孔，核验后仍要核对钻孔表。多批输入须有相同的物理编号、层和网络映射。另查厂家引脚功能、实际封装几何、光绘和电气连通。脚号和网络全部一致仍可能有原理图设计问题。

## 逐脚与局部铜对照

改封装、散热片网络、端子名或铺铜避让时，先按[封装修订步骤](footprint-review.md)核实图纸，把手册要求和双侧回读交给 [module_recheck.py](../scripts/module_recheck.py)。未同步时保留待复验项。若检查后改过铜，重新取证复查。

`python3 -B scripts/module_recheck.py "$NORMALIZED" --board "$BOARD_FILE"` 读取离线 JSON。退出 0 表示给出的检查未发现差异，1 表示有问题，2 表示输入或依赖不全。参考 [合成正反例](../tests/test_module_recheck.py)。启用几何时需 Shapely 2。文件格式如下。

- `expected`、`schematic`、`board` 各为独立的 `[{pin,net}, …]`，pin 采用位号与物理脚号组合。expected 另需逐条 source，热片等加 role。来源用具体器件图号。多个热片分焊区、连接器壳脚按物理实例建立映射，不能删掉不一致行。三表均不接受重复项或空名。这里不支持靠同名 NC 自动推断悬空。
- `board_sha256` 为送检文件摘要，`checked_sha256` 为上一次核查锁定的文件摘要。只在重跑检查之后更新。压缩包重打包也会使摘要改变，需要辨明原因。外部规则、网表和叠层文件也要单独锁定。
- 可选 `legends` 各行含 pin、declared_net。可选 `witnesses` 各行含 board_sha256、pin、fill_net、layer、min_mm 和 outline、fill、pad 三个 GeoJSON Polygon/MultiPolygon，统一为同版同层同原点的毫米实形。导入前另验镜像、弧段离散误差、减铜极性和观测范围，保留原始文件。临界间距需回查解析几何与 CAM 精度。
- 脚本不能确认来源真实性、原理图与 PCB 提取完整性或审核人是否重写了历史摘要。空的可选清单表示未检查。局部证据只说明指定铜形与给定焊盘，不替代整板开短路、原生检查、制程与实测。

## 复用旧板时先审查增量

在技能目录中运行 `python3 -B scripts/enet_changes.py before.enet after.enet intent.json`。使用同一工程、同一原理图的两个独立保存导出，先核实两个文件对应的板组。只支持 enet 2.0.0、原位换值、改网与新增位号。删除、改位号、同位号换唯一编号、原器件更换封装 ID、原有脚号或脚名改变、原设计规则变化都需要专项核查。把基线哈希、批准的设计变更与器件库资料写成独立计划。禁止从改后网表反推计划再当成核对依据。

示例中的空字符串仅表示导出网表没有网络。须另从页面回读该脚的 NC 标记。

```json
{
  "project": "工程编号",
  "baselineSha256": "原网表文件的SHA256",
  "intent": {
    "pins": {"U1": {"3": ["", "EN_PERIPH"]}},
    "changes": {"R1": {"Add into BOM": ["yes", "no"]}},
    "added": {
      "R2": {
        "pins": {"1": "EN_PERIPH", "2": "GND"},
        "attrs": {"Supplier Part":"C25744","Manufacturer Part":"0402WGF1002TCE","Value":"10kΩ","FootprintName":"R0402","Add into BOM":"yes","Convert to PCB":"yes"}
      }
    }
  }
}
```

工具检查原位号及唯一编号、上述六个物料属性、原器件脚名和改网、约束组以及默认网络规则的增量。缺失物料字段按 null 读取。新增器件完整填写列出的属性。新位号的唯一编号由编辑器分配，须在转板后用 `enet_lands.py` 单独配对。退出码 0 仅说明所列变化符合计划。仍要复核原理、手册、图面、电流、上电、BOM 和物理焊盘。重新导出原生包，比较非目标文档及共用库，检查重复项目中文档 UUID 相同但工程编号不同的情况。

### 独立修订版同步

- 复制工程后，同一对板图和原理图编号可能同时存在于多个工程中。核项目编号、活动窗口和板绑定，保留导入前完整原生工程及板快照。只按项目或窗口的唯一身份执行单次导入。命令报错先按目标工程的库名和来源记录查是否已创建，替换失败还要回读型号、符号、焊盘编号和本地库映射。
- 保存重载前后的差异分开记。不可见属性只有在键和值均确认隐藏、无边框、编号内容一致且只把位置复位到原点时才可单列。对微小小数变化逐项统计字段、单位和最大值。不得为此放宽写前的精确比对。
- 用 enet_lands 核验每个焊盘后，再按原坐标查旧线、过孔和 TEARDROP 的引用对象。导入可能只重命名线网，仍把已改为 NC 的引脚接到原线路。断开分支应逐一核端点，不按电源网名整网删除。重铺复核所有内层。用 route_cam 和 cam_groups 检查同次输出的实际铜组，并保留原生 DRC 仍未消除的条目。
