# 公开项目中的工程做法与源码

[从推荐帖追到原仓库，核版本和反例](study-loop.md) · [新一批开源方法的实战复核](specialties.md)

2026-12-12 核对。下列 12 个仓库补充[首轮七个来源](evidence.md)。按具体任务取用。表内短码是本次实际读取的 Git 文件对象 SHA 前九位，可判断上游文件是否变化。它们不是提交号。上游声明、读过源码、本地跑过的检查、实物验证分别记录。

## 直接复用的代码

从 [jackwang988 的 geometry_audit.py](https://github.com/jackwang988/jlceda-pcb-ai-workflow/blob/main/scripts/geometry_audit.py#L20-L75) 提取三个无依赖函数，保留在 [clip_geometry.py](../scripts/clip_geometry.py)。上游文件对象为 `f2f1a8f0c0fd56fc170df22efaf093d496581b47`。完整保留 [MIT 声明及第三方材料边界](jlceda-geometry-LICENSE.txt)。未引入其平台规则库、第三方引文、安装流程或编辑器权限。

- `box` 排除非有限数、布尔值和零面积框。用来检查焊盘与窗口输入。
- `crossing` 判断两条线段在内部相交。仅统计同面、不同网络的直线候选，共端点、重合和跨面不计入。
- `wire_hits_body` 用 Liang–Barsky 裁剪判断线段是否穿入矩形内部。原程序也处理原理图，本项目把输入改成 PCB 焊盘外框，按试算半线宽和净距外扩。相切不报，不能据此判间距达标。
- 对照[上游测试](https://github.com/jackwang988/jlceda-pcb-ai-workflow/blob/main/tests/test_geometry_audit.py)（6d673b538）和[证据输入](https://github.com/jackwang988/jlceda-pcb-ai-workflow/blob/main/references/geometry-evidence.md)，在[本地用例](../tests/test_review.py)加入相切、异面、重复物理焊盘、越界、错误网名和负载组合。只运行了本地测试。

## 其余 11 项的适用条件

下列来源只迁移设计判断或测试思路。本轮读取了各仓库 LICENSE。easyeda/easyeda-cli-skill 标注 Apache-2.0，表内其余仓库标注 MIT。引用文档、外部资产和依赖需另查。本 Skill 不安装这些工作流，不调用它们的 CAD 写入命令。

| 来源和文件对象短码 | 适用做法 | 不直接套用的部分 |
|---|---|---|
| [ericshang98 原生工程读取](https://github.com/ericshang98/hw-review/blob/main/parse_epro2.py) 18532d0a1 | 按文档分开 PCB 和封装。自写解析器按板名选择，使用物理焊盘 ID 关联网络并校核变换 | 不混合多个 PCB，不将空记录当作新焊盘，不漏掉相同脚号的独立焊盘 |
| [mccartyp 规划](https://github.com/mccartyp/pcb-place/blob/main/skills/pcb-plan/SKILL.md) 612d294fc、[摆放](https://github.com/mccartyp/pcb-place/blob/main/skills/pcb-place/SKILL.md) 302b869d1 | 先建立机械关注件、电源组和功能路径，比较时单列接口移动与拥塞变化 | 离线摆位可视为几何试验，不能把接口平移当成已获结构认可 |
| [Keitark 连接器与扇出](https://github.com/Keitark/pcba-design-skills/blob/main/.agents/skills/pcb-layout-review/references/connector-stack-and-fanout.md) ff758662c | 复核 FPC 触点面、排线插入方向与弯折、USB 舌片、外壳和定位柱、同轴扣具。先量密集脚的出口再摆阻容 | 原点在板内不能证明连接器可插拔。需另看插头、屏背板及外壳包络 |
| [Novin3dp 布局至布线](https://github.com/Novin3dp/claude-KiCad-pcb-designer-skill/blob/claude/wonderful-noether-tswpeg/skills/kicad-pcb-autorouter-workflow/SKILL.md) f1693f018 | 区分能放下、能扇出、能接参考面三件事。用窗口脚本比较打孔前后通道，保留关键出口 | 本项目无权自行改板时只做假设占位。BGA 扇出和 KiCad 自动修线流程不移植 |
| [nengjiazhi-stack 检查器](https://github.com/nengjiazhi-stack/jlc-pcb-layout-skill/blob/main/jlc-pcb-layout/scripts/check.py) 13d8ca4f9 | 对缺少铜记录、无网孔、未知支路单列待核项。检查能否看到物理证据，再解释结果 | 不用缺数据时的零值评优。不用默认线宽表替代工厂工艺和实际铜厚 |
| [ZJUZhiyuCai 布线检查范围](https://github.com/ZJUZhiyuCai/kicad-routing-review/blob/main/docs/coverage.md) 7a3295cb1 | 把端点直线、实际中心线与外露铜面分开。修整短折线前核对线宽变化、焊盘并入和差分回流 | 不以 45°、过孔少或折点少直接判电气可靠。当前未实施直线合并和串扰仿真 |
| [Molinzzj 回流和分区](https://github.com/Molinzzj/general-pcb-routing-skills/blob/main/skills/pcb-routing/references/return-path-crosstalk-and-shielding.md) f6ed2051c | 每段时钟和 USB 说明相邻参考面，L4 快信号另列出来叠看 L3 铜区 | 不强制固定孔数、跨电源分区电容或一律 3W。先按 [TI §3.4–3.5](https://www.ti.com/lit/an/slla414a/slla414a.pdf#page=6)检查真实回流 |
| [hminhphi 工况定义](https://github.com/hminhphi/kicad-pcb-workflow/blob/main/skills/pcb-current-check/SKILL.md) d81b04883、[求解实现](https://github.com/hminhphi/kicad-pcb-workflow/blob/main/skills/pcb-current-check/scripts/current_check.py) 1496dab4d | 先分出电源源端、负载和工况。用自写串并联压降估算找共享瓶颈，每段只计算一次铜损 | 原仓库的二维双层铜模型不能直接代表本板的四层分区。本地模型不解铜面电流场 |
| [aklofas 证据与置信度](https://github.com/aklofas/kicad-happy/blob/main/skills/kicad/SKILL.md) 08080e558 | 区分数据手册、脚名、同网、几何和实测证据。使能脚与电源脚都接 3.3 V，去耦归属须按引脚功能核实 | 仅按同网最近脚会把复位脚当电源脚。不要把 接地配置脚当作 GND 引脚 |
| [daishuge 设计复核](https://github.com/daishuge/pcb-skill/blob/main/skills/pcb/SKILL.md) 9b811e030 | 用独立输入和反例验证检查器。对照上一次编辑器回读的物理 ID、面、脚网、坐标和外框 | 不沿用购买、外发和系统设置流程。结果只用于本次授权范围 |
| [EasyEDA CLI 读回时序](https://github.com/easyeda/easyeda-cli-skill/blob/main/SKILL.md) c6c791b4c | 编辑操作后核对文档状态，再取网表、飞线与检查结果。现场和本地归档分开报告 | 该项目针对海外客户端。本机按已安装的嘉立创工具和实际接口执行，离线工具不会发出编辑器命令 |

## 有分歧时如何决定

1. GPS 馈线下需要连续的参考地。ESP 模组的天线区域按自身要求净空。前者见 [MAX-M10S 集成手册 §4.4](https://content.u-blox.com/sites/default/files/MAX-M10S_IntegrationManual_UBX-20053088.pdf#page=80)，后者见[乐鑫模组布局](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32s3/pcb-layout-design.html)。禁铜区尺寸按当前板框和器件图纸核对。
2. 控制地和功率地的局部处理服从 [TPS63802 §12](https://www.ti.com/lit/ds/symlink/tps63802.pdf#page=28)。优先让输入输出旁路、开关段和反馈路径各自合适，避免据此把 L2 切成两块。
3. 引进新检查时，先写明输入、单位、阈值出处和适用层，再用一例已知缺陷及一例不应报警的输入测试。涉及开源代码保留版本与许可。没有可重复验证的数值保留为复查提示。
