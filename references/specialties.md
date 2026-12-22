# 从电路到实铜的专题实战

下面按设计时做决定的顺序使用。原仓库、作者分享、实用反馈、讲义页码和本地对照用例见[证据索引](../assets/study.json)，可用 `python3 scripts/study.py --stage pcb --reveal`。先按器件与工艺重核约束。举例数值只属于原案例。

## 电源与原理图

**01 立项。** 把“支持 USB”拆成供电、数据、上电时序和断电行为。每个关键模式写端口能力、初始状态、最小功能、峰值负载持续时间及通过标准。覆盖插入、拔出、低电量、无电池、两路同时存在、休眠和故障恢复。像 [pcb-requirements](https://github.com/Thap678/ai-pcb-workflow-easyeda/blob/33236fff4dd1e94f6fba99eb904ab47fa0c59d70/skills/pcb-requirements/SKILL.md) 一样追踪需求、电流预算与验收。载流和热设计按铜厚、孔壁镀厚、散热与温升核定，不采用固定每孔电流或每路必加灯的做法。

**02 方案。** 从每个输入沿正向和可能的体二极管、保护钳位、掉电输出反向追到第一个汇合点。逐个状态查隔离器件、门限、迟滞、切换压降和欠压复位。两口加一路降压时，三源开关有八种组合，其中四种同时至少有两路。单源仍查未供电端。先证明隔离再做插拔实验。[TI 供电切换课程](https://www.ti.com/video/series/power-mux-deep-dive-training.html)与[TPS212x §9.3.6](https://www.ti.com/lit/ds/symlink/tps2121.pdf#page=15)说明具体器件的功能。若上游已经短接，后级选通无法补救。

**03 原理图。** [原始分享与错脚反馈](https://www.reddit.com/r/KiCad/comments/1rotq1f/claude_code_skill_for_full_kicad_design_reviews/)启发了换脚反例。根据实际订货号重建独立引脚表，封装方向、地脚、NC 与裸露焊盘逐个核对。即使脚数、网数都正确仍做同脚号比对。

[分流基准](https://www.ti.com/lit/wp/slpy003a/slpy003a.pdf#page=3)按电阻馈电、负载并联的直流工作点筛查。取最小可用电流 `(Vin_min − Vk_max) / R_max − Iload_max`，与手册在目标条件下保证调节所需电流的上界比较。再反过来查最大电流。负载含支路及偏置，勿重复计入。输入脚、工作点或温区不符就先补证。

课堂反例由[原工程 U8](https://github.com/physicsexpert/Master-chapter-EasyEDA-Professional-Edition-course-open-source-materials/tree/main/%E5%98%89%E7%AB%8B%E5%88%9B%E5%B7%A5%E7%A8%8B)绑定的 [YFSEMI 手册第 1 页](https://atta.szlcsc.com/upload/public/pdf/source/20211230/94EA76606731071F336A0C78CD912A4F.pdf)核对。25 °C、K 与 REF 相连，最低调节电流典型值 0.45 mA、最大值 1 mA。按 2.495 V 目标值算，3.3 V 经 1 kΩ 空载只有约 0.805 mA，已无保证。目标电压本身有测试条件。不能据此推断输出一定失效。10 µF 的稳定性、ESR、温区、实际负载、压差和耗散仍需单验。

```sh
python3 scripts/shunt_budget.py --vin-min-v 3.3 --vin-max-v 3.3 --vk-min-v 2.495 --vk-max-v 2.495 \
  --r-min-ohm 1000 --r-max-ohm 1000 --load-min-ma 0 --load-max-ma 0 --ik-required-ma 1 --ik-limit-ma 10
```

示例 10 mA 是练习上限。预期返回 1，短缺 0.195 mA。返回 0 仅代表给定电流窗口成立，2 代表参数无效。选型以实际工作上限、降额和稳定区为准。

## 布局和布线

**04 先摆再试通道。** 锁定结构和线缆运动区。按器件图画每个关键模块的能量路径与回路，标出供电脚、地脚、平面入口、禁止穿越区、潜在耦合对象、探测点。至少比较原摆位和一个有针对性的候选。长支路、回流改道或必须割裂参考面时，先试旋转、交换同功能件位置或调整模块边界。改引脚前回到方案与原理图。参看[布局与铺铜](https://github.com/LJ951/jlc-easyeda-pcb-routing/blob/7ba193bd087f1a789f3f6aa1623b98387c4f3fb5/references/layout-ground-pour-rules.md)和[去耦到实际电源脚的审查](https://github.com/aklofas/kicad-happy/blob/84dd153ff6bb4f9489d8d2d1876bdc94b338bda1/skills/kicad/references/pcb-layout-analysis.md#L393)。

|专题|先确认|摆位与布线|会漏掉的反例|
|---|---|---|---|
|开关电源|按开关不同状态分别描电流路径，圈出变化最快的闭环|先放决定高频回路的电容、IC 与续流器件，缩小环路，检查两端回流。开关铜同时满足电流和热要求，控制面积。输出取样和 FB 远离开关铜与电感，翻面也看投影|只量到电源脚，忽略地脚绕行。把[降压示例](https://www.ti.com/video/4810557378001)直接套到升降压。用 [TPS63802 图 12-1](https://www.ti.com/lit/ds/symlink/tps63802.pdf#page=28)时应分别核两个开关节点与控制地汇合点|
|四层板|查实际层序、铜厚、介质和邻近铜的网络|[ESP32-P4 指南](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32p4/pcb-layout-design-esp32p4.html)给出具体推荐。顶层看 L2，底层看 L3。优先给高速线完整地参考。底层下方若为分区电源，先尝试改面或改走廊|L3 叫 PWR 也可能局部铺 GND。另一个内层连续不能自动补上相邻层缺口。[叠层课](https://www.ti.com/video/6307565241112)的示例有信号边沿条件|
|高速差分|按接口与板厂叠层定阻抗、组内和组间时延，预留调节区|先保证连续参考及自然并行，再看扇出、器件焊盘、过孔、对称性和长度。两地面之间换层核两端地孔连接。同一连续物理参考面与不同参考网分别判断|[双地层讨论](https://electronics.stackexchange.com/questions/610671/mipi-dsi-differential-pair-layout-guidance)里的建议有前提。地孔不会直接接通不同电源。查[参考转换讲义](https://www.ti.com/video/6307562268112)与[TI 图 3-9、3-10](https://www.ti.com/lit/an/slla414a/slla414a.pdf#page=10)，未经依据不要跨电源加电容|
|射频|区分辐射区、馈线和模块本体，查天线及模组各自文件|先放射频口和匹配件，再定走线、地共面间隙、下层连续地、过孔及连接器过渡。隔开时钟、热源、DC/DC 与数字线|[MAX-M10S §4.4](https://content.u-blox.com/sites/default/files/MAX-M10S_IntegrationManual_UBX-20053088.pdf#page=81)的 RF_IN 11 脚走 50 Ω 馈线，不要照搬辐射区净空到馈线下方。观察到覆铜也不能证明阻抗匹配|

去耦电容是并联支路。优先形成短且宽的引脚到电容连接及低电感返回。手册要求就地引入时检查平面引出、电容焊盘、芯片焊盘的拓扑，必要时用[实铜检查](measurement.md)比较旁路。不要用距离或串行画线顺序推断高频电流全部流经电容。

## 在四层实铜上复核

`scripts/film_check.py` 支持其原有的四层 EPRO2 和同版公制 Gerber、钻孔格式。先无配置核文件、板名与映射，取 `pin_sha256` 和 `outline_sha256`。再在对应探针 JSON 中加入 `layout_windows`，不沿用别板坐标。使用 Shapely 2。以实物顶视坐标和毫米输入。未重建可靠网名、缺层、未支持孔型或格式时停止相关裁决。

```sh
python3 scripts/film_check.py board.epro2 cam.zip --board PCB1
python3 scripts/film_check.py board.epro2 cam.zip --board PCB1 --probes local.json
```

```json
{
  "pin_sha256":"按当前引脚表核对后填写",
  "outline_sha256":"按当前板框核对后填写",
  "via_margin_mm":0,
  "layout_windows":{
    "ribbons":[{"id":"pair","source":"示例截面","face":"L4","ref":"GND","margin_mm":0,
      "strips":[{"net":"DP","a":[1,1],"b":[5,1],"width_mm":0.2},{"net":"DM","a":[1,2],"b":[5,2],"width_mm":0.2}]}],
    "ports":[{"id":"in","source":"示例输入旁路","pins":["U1.1","C1.1","C1.2","U1.2"],"supply":"VIN","ground":"GND"}],
    "proximity":[{"id":"victim","source":"示例两网投影","a":["L1","SW"],"b":["L4","FB"]}]
  }
}
```

- `ribbons` 每项一根或两根等向、平行、首尾截面对齐的直线。设实际铜应覆盖的最小宽度。检查线下、两线中间及自定外扩范围，扣实际圆钻孔。区分 `covered / gap / margin`，孔邻域内外均保留原始告警。曲线、拐角、参考转换和未采样段另验。返回 1 表示需看问题列表，2 表示无法完成，0 仅表示所选检查项未报问题。
- `ports` 用同面芯片电源脚、电容电源端、电容地端、芯片对应地脚的顺序。返回焊盘边距、同面铜岛关系、通过两个不同地孔连至共同 L2 铜岛的候选。几何边距不等于布线路径。共孔、孔中盘、狭颈和其他回流方式另查。`proximity` 测两网全铜 XY 最近处与重叠，含焊盘。没有自动设定通用安全间距。
- 三类均须提供列表，可有两类为空。执行 `python3 -m unittest discover -s tests -p 'test_layout*.py'` 检查参考层选错、线间缺铜、过孔屏蔽、错误焊盘和地孔等反例。

**05 首板与 06 交接。** 记录条件、测点、探头和带宽。需要时验证压降、上电波形、眼图、射频匹配和接收灵敏度。参考[改版对照](https://github.com/studio-edul/pcb-layout-skill/blob/62921624db3dffdb0afa097f6b270f68acde3c4d/skills/pcb-layout-design/scripts/baseline_diff.py)，将锁定件的物理中心、角度、面别、外形和禁区纳入改前改后对比。角度跨 360° 取短差，镜像须先统一坐标。相同铜面积仍需查位置变化。按[制造交付](acceptance.md)与[首板验证](bringup.md)把每项结果绑到板版次。
