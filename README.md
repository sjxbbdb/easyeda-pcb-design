# EasyEDA PCB Design

**面向嘉立创 EDA 专业版的硬件设计 Skill**，供 Codex 等支持 `SKILL.md` 的智能体使用。可以从立项一路做到首板验证，也可以只审一页原理图、比较两版布局或复核一份制造包。

**设计先查原厂手册，研习用来发现容易漏掉的问题。** 先按实际料号、封装和修订版核对推荐电路与勘误，再对照原理图、网表和 PCB。每条可复用经验都要说明适用条件、反例和仍需实测的部分。

> **当前使用环境**　Agent 框架为 **Codex**，模型为 **GPT-6.3 Astra**（`gpt-6.3-astra`）。离线 Python 脚本可独立运行，无需调用模型。

[安装到 Codex](#安装到-codex) · [每日自动研习](#每日自动研习) · [自迭代机制](#自迭代机制) · [五个项目的复核案例](#五个项目的复核案例) · [提示词示例](#如何调用) · [离线工具](#单独使用脚本) · [脚本索引](references/script-index.md) · [设计流程](SKILL.md) · [MIT](LICENSE)

| 想先做什么 | 从这里开始 |
|---|---|
| 看一个错误怎么被发现 | [运行离线演示](#先跑一次演示)，用合成数据检查错接和摆位 |
| 在自己的项目中调用 | [安装技能](#安装到-codex)，复制一条[只读审查提示词](#如何调用) |
| 让经验持续积累 | [设置每日研习](#每日自动研习)，按阶段复用个人知识卡 |
| 看本轮学到了什么 | [五项目对读](#五个项目的复核案例)，内置题库现有 **16 道练习、47 条来源记录** |

## 先跑一次演示

准备 Git 和 Python 3.10+。演示只使用标准库和仓库中的合成数据，无需安装嘉立创或登录账号。

```sh
git clone https://github.com/sjxbbdb/easyeda-pcb-design.git
cd easyeda-pcb-design
python3 -B scripts/demo.py --html placement.html
```

Windows 可将 `python3` 换成 `py -3`。用浏览器打开 `placement.html`，点击焊盘查看位号和网络。重复运行可换输出文件名，或省略 `--html placement.html` 只看终端结果。

|演示|应看到的结果|
|---|---|
|立项检查|空需求表被拦截。填入带验收条件的需求后通过|
|脚网检查|正常样例 7 个端点一致。故障样例中 C1 的 2 脚从 GND 误接到了 SIG|
|布局对比|把 C1 移到 U1 旁边后，供电端和地端到对应焊盘的中心直线距离各缩短 5.588 mm|
|独立压降算例|去掉一段共用窄颈后，负载一的直流压降减少约 28.7 mV|

![相同脚网的两个摆位，C1 从板中部移到 U1 左侧，两个端点的距离从 7.112 mm 缩短到 1.524 mm](assets/demo/placement.png)

上图展示顶视焊盘投影。距离缩短值得继续验证，还需要检查实际铜形、地孔、参考面和回流路径。压降算例使用独立输入，不能从移动电容的距离推算出来。

## 安装到 Codex

下面任选一种安装位置。仓库根目录就是技能目录，安装后应能直接看到 `easyeda-pcb-design/SKILL.md`。如果已有同名技能，先检查本地修改，避免覆盖自己的版本。

### 个人使用

macOS 和 Linux 可直接安装到用户技能目录。已经在上面克隆过的用户，也可将那份目录移动到同一位置。

```sh
mkdir -p "$HOME/.agents/skills"
git clone https://github.com/sjxbbdb/easyeda-pcb-design.git "$HOME/.agents/skills/easyeda-pcb-design"
```

Windows PowerShell 使用以下命令。

```powershell
New-Item -ItemType Directory -Force -Path "$HOME/.agents/skills" | Out-Null
git clone https://github.com/sjxbbdb/easyeda-pcb-design.git "$HOME/.agents/skills/easyeda-pcb-design"
```

### 仅供一个工程使用

将解压后的技能目录放进项目的 `.agents/skills/easyeda-pcb-design/`。使用 [GitHub ZIP](https://github.com/sjxbbdb/easyeda-pcb-design/archive/refs/heads/main.zip) 时去掉解压目录名中的 `-main`，检查有没有多套一层文件夹。

在项目里打开 Codex，输入 `$easyeda-pcb-design` 选择技能。CLI 和 IDE 扩展也可以用 `/skills` 查看。若没有出现，检查目录与 [Codex 技能文档](https://developers.openai.com/codex/skills/)，再重新打开会话。其他智能体请按各自的技能目录约定加载，保留相对路径。

### 已安装用户更新

通过 Git 安装时，在技能根目录先运行 `git status --short`。确认没有要保留的本地改动后，再运行以下命令。使用 ZIP 安装时，先备份旧目录，再将新版解压到同一位置。

```sh
git pull --ff-only
python3 -B scripts/study.py --check
python3 -B scripts/study.py --personal --check
```

两次检查分别核对内置题库，以及合并个人知识后的题库。遇到冲突时先保留原记录，按[复核与撤回](#复核与撤回)处理。已有定时任务会保留自己的提示和路径。移动目录前先暂停任务，更新后核对原任务的绑定，避免重复创建。

## 每日自动研习

首次在支持[本地定时任务的 Codex](https://developers.openai.com/codex/app/automations) 中交互使用这个技能时，智能体会先查重，再发起设置。**确认一次后，默认按你所在时区每天 09:00 运行**。如果首次调用就想开启，可以直接输入下面这句话。

```text
$easyeda-pcb-design 启用每天上午 9 点的本地硬件研习，先查有没有相同任务。
每天搜公开经验、验证并更新我的个人知识库。不要修改实际工程或推送到 GitHub。
```

**谁负责运行**　[桌面端定时任务](https://developers.openai.com/codex/app/automations/)负责唤起智能体。使用本地文件时需保持电脑开机、应用运行，并允许任务联网和写入 `~/.easyeda-pcb-design/`。使用安装者的模型额度。只下载仓库、运行 Python、执行只读审查或后台任务都不会主动创建定时任务。没有调度工具也能[手动完成一次研习](references/daily.md#每天执行)。

**如何管理**　对 Codex 说“查看每日硬件研习状态”“改到每天晚上八点”“暂停每日硬件研习”或“删除每日硬件研习，保留个人知识”。拒绝、暂停或删除后不会自动重建。任务是否生效，以宿主显示的任务 ID、状态、时间及运行记录为准。

## 自迭代机制

**每天自动积累个人经验，公开版本经过单独审核再发布。** 模型在设计时按阶段检索卡片。学习成果保存在文件中，换项目也可以复用。这个过程不训练模型权重，不自动改写安装目录和 GitHub 仓库。

| 步骤 | 智能体怎么做 | 留下什么 |
|---|---|---|
| 1 · 复习与选题 | 先回答一道旧题，再看最近的疑点。从周一到周日依次关注立项、方案、原理图、布局供电、高速射频、首板和交接 | 当天课题、上次的错误与待验证假设 |
| 2 · 找到原件 | 从 B 站、知乎、论坛、Reddit、YouTube 等找推荐和失败案例，追到 GitHub、Gitee、开源硬件社区、课程和厂商资料。可跨 EDA 研究 Skill、MCP、CLI、脚本和插件 | 来源地址、版本、许可与关键段落。课程标注实际看过的时间段，必要时回看画面 |
| 3 · 对照证据 | 区分使用需求、经验建议、作者演示、可读源码与实板记录。对公开项目核对具体提交、实现和测试断言，比较文件变化。器件判断回查原厂手册 | 适用条件、正例、反例、对照和证据缺口 |
| 4 · 验证与保存 | 由智能体判断证据是否相关。保存脚本检查重复项、来源和记录结构，并实际运行两项不同的随包测试 | 每天最多采纳一张个人卡。没有合适测试或无法核实时保留候选 |
| 5 · 应用与纠错 | 在下一次设计中按阶段和主题取用。周日检查本周缺口及各阶段覆盖情况。发现反例时撤回错误卡，保留历史 | 可查出处、能停用的知识卡和下一轮复习问题 |

**举例**　看到“给 SDA 加 4.7 kΩ”的建议，先确认电阻另一端接到有效的上拉电源，再核总线电容、上升时间和灌电流。[TI 的快速模式算例](https://www.ti.com/lit/an/slva689/slva689.pdf#page=5)中，200 pF 和 300 ns 对应的上界约为 1.77 kΩ。知识卡保留计算条件和反例，实际板按器件规格重新计算。参见[完整审查步骤](references/circuit-review.md#i2c-上拉先核两端再算阻值)。

### 个人知识与公开版本

- **个人知识库**保存在 `~/.easyeda-pcb-design/days/`。每日记录分为已采纳 `learned`、待验证 `candidate`、无新增 `no_change` 和受阻 `blocked`。已采纳卡片至少引用两个不同类别、不同地址的来源，其中包含原厂资料或指南，且有当天新增的出处。测试只覆盖其实际断言，不证明实物已经通过。
- **维护者更新**把可迁移的方法写进对应设计阶段，增加题卡或独立测试。在隔离副本核差异、验证正反例、检查打包结果并保留回退版本后，再单独发布。脚本、测试或共享规则的变更需单独审核。安装者通过[更新步骤](#已安装用户更新)获取新版。
- **来源边界**默认为公开资料。经授权下载的公开项目可单独留存，按提交和文件差异复查，不执行仓库里附带的程序。私有讨论需要另行明确授权并限定范围。公开包不含聊天读取器、个人会话、凭据或私人板档。仅把脱敏后的问题用于寻找公开依据。

### 复核与撤回

以下命令只读。第一条显示设置回执与任务模板，第二条查看今日课题和近期记录，第三条查看与 PCB 回流相关的内置和个人卡片。

```sh
python3 -B scripts/daily.py plan
python3 -B scripts/daily.py next
python3 -B scripts/study.py --personal --stage pcb --topic 回流 --reveal
```

若个人记录冲突或关联测试已变化，先去掉 `--personal` 仅使用内置库。核实后，用 `python3 -B scripts/daily.py withdraw YYYY-MM-DD` 停用指定日期的已采纳卡片，保留原始记录。请将日期换为实际记录日期。当天因断网受阻时可[补学一次](references/daily.md#断网后当天补学)。

[每日执行和入库格式](references/daily.md) · [日记录样例](assets/demo/daily.json) · [任务模板](assets/daily-task.md) · [来源筛选与复验](references/study-loop.md)

## 五个项目的复核案例

本轮从五个公开项目中整理出五道练习，覆盖转板、回流、上拉、采样和供电。下载仓库后，用浏览器打开 [`assets/demo/project-review.html`](assets/demo/project-review.html)，可调整地孔筛查距离、I²C 上拉阻值和分压输入电压。数据来自固定版本的公开记录和独立复算，网页无需联网。点击来源链接时才访问外部网站。

| 项目 | 可以带回设计流程的判断 | 使用位置 |
|---|---|---|
| KB84 | 两份记录的 222 组端点中，188 组网名不同。按完整物理脚集合比对，单列改名、分网和合网 | [转板核网](references/sch-review.md#网名变化分网和合网分开核) |
| LCEDA Layout Skill | 六层板回流筛查摘要只显示 20 项，完整清单有 93 个待查孔。先核参考网络，再按孔号核全量 | [布线比较](references/routing.md#比较两版走线前先核统计口径) |
| Litz EasyEDA | 检查电阻两端和电源状态，避免将串阻、下拉误判为 I²C 上拉 | [电路检查](references/circuit-review.md#i2c-上拉先核两端再算阻值) |
| 清平调 EDA | 改采样分压后，即使引脚连接不变，也要重算固件系数与告警阈值 | [变更复验](references/bringup.md#改采样链电阻时同步核固件) |
| Litz 核心 | 分别记录开关命令和实际供电，分清冷启动、复位和外部供电 | [供电状态](references/architecture.md#把关机命令和实际断电分两列) |

先回答，再查看带出处的答案。

```sh
python3 -B scripts/study.py --topic 项目对读
python3 -B scripts/study.py --topic 项目对读 --reveal
```

## 如何调用

把下面一段复制到 Codex，按实际需求替换器件、文件和范围。优先从小范围的只读任务开始。

**从零立项**

```text
$easyeda-pcb-design 设计一块 USB-C 供电的温湿度记录板。
先交付需求表、供电预算、接口和引脚分配、物料候选与首板测试方法。
把没有依据的选择列为待确认项。本轮只做方案，不创建或修改 EDA 工程。
```

**原理图审查**

```text
$easyeda-pcb-design 只读审查我提供的原理图 PDF、BOM 和逐脚网表。
按完整料号查原厂手册与推荐电路，再检查电源、复位、下载、去耦和接口电平。
逐条给出页码、位号、引脚、依据、风险、建议与复验方法。缺少证据的项单列。
```

**四层板布局与布线**

```text
$easyeda-pcb-design 只分析指定 PCB 的离线副本。保留板框、连接器和锁定件。
比较两种布局，核对开关电源热回路、去耦两端、USB 差分换层、射频净空和回流。
先给出移动清单与推荐布线顺序，标出仍需板厂叠层才能判断的参数。
```

**打样前复核**

```text
$easyeda-pcb-design 用同一版本的板档、DRC 报告、Gerber、钻孔、BOM 和坐标文件复核交付。
把裸板、贴装和首板实测分开列出。标记每个阻塞项的证据和复验动作，不上传或下单。
```

## 六阶段工作流

|阶段|交付物|对应文档|
|---|---|---|
|01 立项 `brief`|范围、工况、验收条件|[需求](references/requirements.md) · [立项模板](assets/brief.md)|
|02 方案 `architecture`|电源树、选型、引脚、库与封装|[方案与预算](references/architecture.md) · [资料依据](references/evidence.md)|
|03 原理图 `schematic`|模块电路、逐页图面、逐脚核验|[绘图规范](references/schematic.md) · [电路审查](references/circuit-review.md) · [核网](references/sch-review.md)|
|04 PCB `pcb`|结构、叠层、布局布线、制造输出|[布局](references/layout.md) · [布线](references/routing.md) · [电源、高速、射频](references/specialties.md) · [打样](references/acceptance.md)|
|05 首板 `prototype`|分段上电、接口与负载实测|[调试与验证](references/bringup.md)|
|06 交接 `release`|批次、变更、复验与回退依据|[记录和证据](references/trace.md) · [实测模板](assets/bringup.md)|

已有项目可从需要的阶段切入。立项检查只表示需求记录符合当前阶段，不能代替原理图、PCB 或样板验收。

## 单独使用脚本

以下命令从技能根目录执行。先用 `--help` 确认工具接受的格式。运行过程中请把真实项目文件和生成报告保存在仓库外的私有目录。

### 新建一份项目记录

将路径改为实际项目下尚不存在的子目录。`init` 会写入模板，拒绝覆盖已有目录。填写 `needs.tsv` 后再做第二步，字段示例见[演示需求](assets/demo/needs.tsv)。

```sh
python3 -B scripts/project_flow.py init ../design-notes --hardware
python3 -B scripts/project_flow.py check ../design-notes --stage brief --revision A --hardware
```

`gaps` 是本阶段缺口，`open` 是待定或后续检查。空表会返回 1。后续阶段沿用同一目录，替换 `--stage`。

### 复现一次错接

```sh
python3 -B scripts/sch_audit.py assets/demo/intent.tsv assets/demo/observed.tsv --mode readback
python3 -B scripts/sch_audit.py assets/demo/intent.tsv assets/demo/fault.tsv --mode readback
```

第一条返回 0，第二条有意返回 1。查看 `differences` 中的 `ref`、`pin`、`expected` 和 `observed`。替换自己的数据时，目标脚网应独立来自器件手册和设计意图。见[输入格式](references/sch-review.md#独立逐脚检查工具)。

### 复核布局和制造数据

```sh
python3 -B scripts/review.py assets/demo/placement-A.json --profile assets/demo/profile.json --candidate assets/demo/placement-B.json
python3 -B scripts/power_budget.py assets/power-example.json
```

换成自己的板时，先按[布局配置说明](references/tools.md)重新核对板名、坐标单位、网络分组和摘要。四层实铜检查只支持[列出的原生档与 CAM 格式](references/measurement.md)，部分脚本另有限制。遇到未知层、异形焊盘或不支持的孔型，保留未核验项。

### 几何、阻抗与测试

几何工具需要 Shapely，阻抗估算还需要 NumPy 和 SciPy。建议用独立虚拟环境。下面以 macOS 或 Linux 为例。

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r scripts/requirements.txt
python3 -B -m unittest discover -s tests -v
```

默认跳过两项需要兼容 EasyEDA CLI 的离线原理图演练。装好后可用 `HW_OFFLINE_CLI=1 python3 -B -m unittest discover -s tests -v` 运行。若有其他跳过项，请查看具体依赖。测试结果说明工具在指定用例上的行为。

## 连接嘉立创 EDA

如需在编辑器中建图、读写和重新检查，另行安装并按 [EasyEDA Agent 上游说明](https://github.com/zhoushoujianwork/easyeda-agent)配置 CLI、服务和连接器。这个仓库提供设计工作流与离线工具，不包含连接器。

```sh
easyeda --version
easyeda health
```

核实目标窗口、工程、板组和文档。若找不到目标窗口，只做离线分析。写入前备份并确认授权范围，改动后保存、重载、回读，再检查原生 DRC、连接和实际输出。具体见[现场操作](references/editor.md)和[原理图演练](references/sch-editor.md)。

## 继续学习与贡献

```sh
python3 -B scripts/study.py --stage pcb --topic 回流
python3 -B scripts/study.py --stage pcb --topic 回流 --reveal
```

先回答，再看原始依据、反例和适用限制。参见[研习流程](references/study-loop.md)和[本地跟课工具](scripts/course/README.md)。每日研习的范围和启用方式见[每日自动研习](#每日自动研习)。

欢迎提交可复现的问题和改进。请附工具版本、脱敏的最小样例、预期与实际结果。新增规则请标注原厂依据、适用条件和一个会误判的反例。不要提交私有工程、真实客户网表、令牌、课程原片或未经授权的资料。

## 许可

原创代码和文档使用 [MIT 许可证](LICENSE)。几何函数、稳压器演练样本及项目案例的授权范围见[第三方声明与出处](THIRD_PARTY_NOTICES.md)。本项目由社区独立维护，与嘉立创及 EasyEDA 无官方隶属关系。
