# 用表把需求追到实测

| 阶段名 | 这一步要把什么写清楚 | 复核依据 |
|---|---|---|
| 01 `brief` | needs.tsv 的使用场景、来源、必须项和可判定结果 | 需求确认记录与[立项表](../assets/brief.md) |
| 02 `architecture` | blocks.tsv、checks.tsv、pins.tsv、verification.tsv 把需求连到模块、引脚和验证计划 | 设计人员根据手册、方案预算、接口表和 BOM 复核 |
| 03 `schematic` | 落实图页位置、解决未知引脚、核对实际脚网和图面 | [审图记录](../assets/schematic-review.md)与当前版本回读 |
| 04 `pcb` | 按同步、结构、摆位、走线、制造逐项记录，不同检查各占一行 | [设计记录](../assets/design-log.md)、实际板图、独立检查及制造包 |
| 05 `prototype` | 把每个必需功能追到样板的工况和判据 | [实测记录](../assets/bringup.md)与原始数据 |
| 06 `release` | 核批次、变更、回归、批准范围与回退版本 | 同一实测记录的试产交接部分和放行依据 |

## 初始化

小改动直接复用现有记录即可。需要可机查的多轮记录时，从技能根目录运行以下命令。把 `work` 指向项目内将要新建的记录目录。初始化拒绝已有目录，不调用嘉立创。下例只在临时目录练习。

```sh
base=$(mktemp -d "${TMPDIR:-/tmp}/eda-demo.XXXXXXXX")
work="$base/design"
python3 -B scripts/project_flow.py init "$work" --hardware
```

[project_flow.py](../scripts/project_flow.py) 建立四份 Markdown 模板、evidence 目录和下表中的五张 UTF-8 TSV。完整项目在初始化和检查时都加 `--hardware`，从方案阶段开始检查硬件映射。轻量模式省略该参数，初始化会少一张 verification.tsv，检查只看基础追溯。旧目录缺表时只补[空映射表](../assets/verification.tsv)，保留原记录。保留首行，按表头填写。每个表内 ID 唯一且不含空白或逗号，关联多条需求用英文逗号分隔。不要用单元格内换行分割条目。

| 表 | 一行写什么 | 脚本实际检查 |
|---|---|---|
| needs.tsv | id、priority、status、origin、scenario、requirement、criterion | 优先级 must/should/could。状态 confirmed 已确认、derived 有依据的推导、assumed 假设、deferred 延后。来源含日期或手册条款。必要项缺判据、仅假设或被延后时指出缺口 |
| blocks.tsv | id、needs、implementation、source、location | 需求归属、实现与参考来源，从原理图阶段检查定位。每个需要追踪的功能块各一行。source 具体到图号或设计计算，location 写页、器件/脚、PCB 或固件位置 |
| checks.tsv | id、needs、due、method、procedure、expected、status、revision、evidence、sha256 | due 为计划完成阶段。每项独立的检查、分析、演示、实测或场景验证各一行。status 为 planned、pass、fail 或 blocked。已记录结果的版本和证据摘要必须可复查 |
| pins.tsv | ref、pin、state、net、source | 已确定的实际脚号与预期网络，NC 留空网名。未定脚另见[逐脚工作表](multi-page.md#资料工作表和供电工况) |
| verification.tsv | block、refs、due、checks、rationale | 模块 ID 唯一。映射的检查与该行到期阶段一致。必需硬件功能要有首板或交付期的验证安排 |

### 位号或引脚还没定时

保留已知模块及其检查计划，在 rationale 中注明缺什么资料、影响哪些判据。位号未分配时，verification.tsv 的 refs 留空并保留该列的制表符。方案检查出现 `no component references`，表示这部分方案仍待定。位号已分配但没有对应的已连接脚时，提示 `missing connected pins for …`。只有纯管理项可在方案阶段用 `-` 省略器件。不得编位号、网名或删除模块来求通过。

实际位号和脚号已知但接法未定时，按[工作表约定](multi-page.md#资料工作表和供电工况)记录。核查 `open` 中的未定脚，原理图阶段前解决。每个已映射器件仍需有真实连接。工具不能发现未登记的引脚或判断连接是否符合手册。

## 从一句要求开始

下面是教学例子，条件仅属于此演练。按上节初始化后，可直接运行。文件里原有正式内容时不要追加演练数据。

```sh
printf 'R01\tmust\tconfirmed\t示例任务书第1条\t已知主机和线材\tUSB两种插向均能下载并启动\t两种插向均写入校验成功并输出目标版本号\n' >> "$work/needs.tsv"
printf 'B01\tR01\tUSB数据及启动链\t教学例的接口分配表A，仅供表格演练\t接口页与MCU页\n' >> "$work/blocks.tsv"
printf 'T01\tR01\tschematic\t审查\t逐脚查两种插向到主控的网及复位下载链\t两种路径符合器件参考图且无误接\tplanned\t\t\t\n' >> "$work/checks.tsv"
printf 'T02\tR01\tprototype\t实测\t两种插向分别下载同一镜像并重启\t校验与版本均正确\tplanned\t\t\t\n' >> "$work/checks.tsv"
printf 'U1\t1\tnet\tVBUS\t教学图F1局部示例\nU1\t2\tnet\tGND\t教学图F1局部示例\n' >> "$work/pins.tsv"
printf 'B01\tU1\tprototype\tT02\t检查样板在两种插向下的下载与启动\n' >> "$work/verification.tsv"
python3 -B scripts/project_flow.py check "$work" --stage architecture --revision demo-A --hardware
```

示例只列两个电源脚，缺少数据和启动脚，无法判断 USB 功能。此时两项检查都在 open。未到期的计划可保持开放，已知失败即使提前发现也要处理。T01 通过需求 ID 追踪，T02 还通过模块映射追踪。换成 `--stage schematic` 时 T01 到期仍 planned，应出现 gaps 并返回 1。真正检查完成后，将原始证据保存在记录目录内，使用相对路径，例如 `evidence/T01.json`。填 status、revision 和以 `shasum -a 256 "$work/evidence/T01.json"` 计算的 64 位十六进制摘要。多份证据可用便于复查的清单并另核清单中每个文件。升版后旧结果会提示复验，禁止只改 revision 来消掉告警。

改版时先确定最早受影响阶段，记录哪些结论失效。修改需求和判据后重查模块与所有相关检查，更换料号后重查脚位、封装、贴装和样机工况。保留旧证据，按新版本逐项复核。

**判读。** 退出 0 代表已配置的表格检查无 gaps，仍须复核 open 及未列出的要求。1 表示缺口或失败，2 表示格式、路径等导致未完成。它无法理解一段文字是否充分，不判断测试是否合理，也不能证明文档真伪、现场完成、法规符合或生产放行。对必需功能明确安排相应的实物或使用场景验证，不能用一份设计文档勾掉全部测试。
