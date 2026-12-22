# 参考资料与适用边界

项目判断以实际器件型号与修订、厂商硬件集成指南、板厂工艺和项目要求为准。若它们彼此冲突，应指出冲突，列出满足条件的选择。社区经验用于补盲和安排检查顺序。以下为 2026-12-12 读取的公开资料，链接可能随仓库更新。

## 器件与物理约束

- [u-blox MAX-M10S 集成手册 UBX-20053088 R05 §4.4 第 80–81 页](https://content.u-blox.com/sites/default/files/MAX-M10S_IntegrationManual_UBX-20053088.pdf#page=80)给出射频隔离、地、馈线和热源要求。本地副本是 102 页的 R05。若在线版本更新，按小节标题定位。5 mm 隔离原文没有指定封装外框或焊盘边界。分别量测并注明几何口径，不把配套 ESD 和天线座也隔开 5 mm。第 73–79 页还涉及供电与带外干扰。
- [乐鑫 ESP32-S3 PCB 指南](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32s3/pcb-layout-design.html)用于模组边缘净空、装机条件和 USB。与 [WROOM-1 模组图](https://documentation.espressif.com/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf)配合，核对 ESP 天线和裸露焊盘地阵列。
- [TI TPS63802 §12 图 12-1](https://www.ti.com/lit/ds/symlink/tps63802.pdf#page=28)和[评估板](https://www.ti.com/lit/ug/slvubh9b/slvubh9b.pdf)用于输入输出旁路、控制地、功率地和反馈取样。局部地连接遵循原厂，不在整板地层切槽。
- [TI BQ24079T](https://www.ti.com/lit/ds/symlink/bq24075t.pdf)、[TPS60255](https://www.ti.com/lit/ds/symlink/tps60255.pdf)、[背光评估板](https://www.ti.com/lit/ug/slvu241/slvu241.pdf)、[MAX98357A](https://www.analog.com/media/en/technical-documentation/data-sheets/max98357a-max98357b.pdf)分别用于电源路径、飞跨电容和桥接输出。
- [TI SLLA414A §3.4–3.5](https://www.ti.com/lit/an/slla414a/slla414a.pdf#page=6)解释连续参考面、换层和参考面变化。按实际板型迁移回流原理，不直接搬用高速 USB 芯片的长度限制。

## 首轮七个公开 Skill 中吸收的做法

后续补充的源码、回归用例、许可及采纳理由见[社区方案与代码来源](community.md)。具体脚本示例见[离线复核](tools.md)。

| 源文件 | 本项目怎么用 | 迁移时的边界 |
|---|---|---|
| [LuweiLiao 模块工作流](https://github.com/LuweiLiao/jlceda-skill/blob/main/skills/jlceda-pcb/references/module-workflow.md) | 每颗器件写明服务的焊盘、出口、回流、同组对象。串阻两侧网名分开追踪 | 与共用电源同网的器件可能分属不同模块 |
| [sanityARO PCB PR](https://github.com/sanityARO/pcb-pr-skill/blob/main/SKILL.md) | 按端点组判断拥塞，先处理局部扇出、器件朝向与阻挡线，再扩大调整范围 | 试布只在授权范围内进行 |
| [LJ951 地与铜区](https://github.com/LJ951/jlc-easyeda-pcb-routing/blob/main/references/layout-ground-pour-rules.md)及[专项布线](https://github.com/LJ951/jlc-easyeda-pcb-routing/blob/main/references/broad-routing-enhancements.md) | 铺铜后复查窄颈、孤岛、换层回流以及去耦地端 | 不套用默认线宽、孔径及缝合孔间距。不同参考网络间换层需验证实际回流 |
| [zhbi98 叠层与电源](https://github.com/zhbi98/pcb-layout-design/blob/main/references/stackup-return-power.md)及[射频](https://github.com/zhbi98/pcb-layout-design/blob/main/references/signal-and-interface.md) | 每组关键线指定邻近参考层。分清馈线下方的地和辐射天线净空 | L4 相邻 L3，不能按隔层的 L2 自动判通过 |
| [ChengminLi 电气网络表](https://github.com/ChengminLi/AI-PCB-layout/blob/main/power-pcb-design/references/electrical-net-table.md) | 分开记录节点电压变化、支路峰值和回路电流变化；关注不同工作组合 | 只迁移分析方法，不引入功率变换器专用的高压规则 |
| [studio-edul 摆放检查](https://github.com/studio-edul/pcb-layout-skill/blob/main/skills/pcb-layout-design/scripts/placement_check.py)、[基线比对](https://github.com/studio-edul/pcb-layout-skill/blob/main/skills/pcb-layout-design/scripts/baseline_diff.py)、[制造输出检查](https://github.com/studio-edul/pcb-layout-skill/blob/main/skills/pcb-layout-design/scripts/gerber_check.py) | 先保留基线，量外框、跨面投影和变更，再以制造数据做第二次核对 | 矩形与栅格检查有精度限制。此仓库只参考方法 |
| [drandyhaas 布线规划检查](https://github.com/drandyhaas/KiCadRoutingTools/blob/main/.claude/skills/plan-pcb-routing/scripts/route_plan_check.py) | 查漏掉的网络、为何换层、是否误用内地层、阻抗计算是否有叠层输入 | 只迁移检查思想，KiCad 路由器的命令及层名不能用于嘉立创工程 |

公共资料仅用于核对和提炼。对照物理设计再看 [OpenCalc V5 的四层 PCB](https://github.com/CoryPearl/opencalc/blob/main/hardware/pcb/opencalc_pcb_V5/opencalc_pcb_V5.kicad_pcb)。其 3.3 V 整面供电思路适合更少的电源域，多电源域设计还需处理功放和背光等独立分支。
