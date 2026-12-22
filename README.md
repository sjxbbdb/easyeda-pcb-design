# EasyEDA PCB Design

**面向嘉立创 EDA 专业版的硬件设计 Skill**，供 Codex 等支持 `SKILL.md` 的智能体使用。按六个阶段整理设计流程，并提供可独立运行的 Python 脚本，用来核对脚网、比较布局、复查布线与制造数据。

> **当前使用环境**　Agent 框架为 **Codex**，模型为 **GPT-6.3 Astra**（`gpt-6.3-astra`）。离线 Python 脚本可独立运行，无需调用模型。

[安装到 Codex](#安装到-codex) · [每日自动研习](#每日自动研习) · [提示词示例](#如何调用) · [离线工具](#单独使用脚本) · [脚本索引](references/script-index.md) · [设计流程](SKILL.md) · [MIT](LICENSE)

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

## 每日自动研习

首次在支持[本地定时任务的 Codex](https://developers.openai.com/codex/app/automations) 中交互使用这个技能时，智能体会先查重，再发起设置。**确认一次后，默认按你所在时区每天 09:00 运行**。如果首次调用就想开启，可以直接输入下面这句话。

```text
$easyeda-pcb-design 启用每天上午 9 点的本地硬件研习，先查有没有相同任务。
每天搜公开经验、验证并更新我的个人知识库。不要修改实际工程或推送到 GitHub。
```

|环节|每天做什么|
|---|---|
|复习与选题|回看近期未解决的问题。按周轮换立项、方案、原理图、四层板布局布线、高速与射频、首板和交接。周日检查漏学日期和各阶段覆盖情况|
|检索与核实|先搜 B 站、知乎、Reddit、YouTube 等公开分享，追到原仓库、技能文件、测试与许可，再查原厂资料|
|验证与入库|记录正例、反例与对照。通过来源检查并实际跑通两项关联测试后，将新卡写入个人知识库。没有可靠结论时只记候选或阻塞|
|回到设计|后续使用技能时，按阶段读取内置与个人经验。旧经验与新手册冲突时优先复核手册，可单独撤回有问题的卡片|

**运行条件**　需保持电脑和桌面应用运行，允许本地任务联网、调用模型及写入 `~/.easyeda-pcb-design/`。会使用安装者的模型额度。以桌面应用中显示的任务状态、时间和运行记录为准。单独使用 Codex CLI 或 IDE 扩展时请到桌面应用设置。仅下载、运行 Python、只读审查和后台任务不会触发首次提案。没有调度工具时仍可做[单次研习](references/daily.md#每天执行)。

**如何管理**　对 Codex 说“查看每日硬件研习状态”“改到每天晚上八点”“暂停每日硬件研习”“恢复每日硬件研习”或“删除每日硬件研习，保留个人知识”。拒绝、暂停或删除后不自动重建。断网恢复后可说“补学今天没完成的硬件研习”。移动或卸载技能前先停任务。自动更新限于个人知识和复盘记录，程序改动保留为候选。默认不改安装代码、不读写实际工程、不推送 GitHub。

```sh
python3 -B scripts/daily.py plan
python3 -B scripts/daily.py next
python3 -B scripts/study.py --personal --stage pcb --reveal
```

以上命令只读。`plan` 提供本机设置回执和调度模板，`next` 查看今天的课题与复习题。仅有回执不能证明调度成功。可查看[完整日记录样例](assets/demo/daily.json)和[每日任务执行与撤回](references/daily.md)。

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

原创代码和文档使用 [MIT 许可证](LICENSE)。随附的几何函数和稳压器演练样本保留各自的[第三方许可及出处](THIRD_PARTY_NOTICES.md)。本项目由社区独立维护，与嘉立创及 EasyEDA 无官方隶属关系。
