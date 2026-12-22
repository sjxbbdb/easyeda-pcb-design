# 立项、画图、验证资料和取舍

2026-12-13 增补。官方行为以对应安装版本为准，链接指向可复查资料。社区仓库 default branch 可能变化。借鉴方法与直接打包的文件分别列出。PCB 社区检索与代码出处继续见[原有专题](community.md)。

## 用于决定怎么做的依据

| 查阅资料 | 采纳的方法 | 需要自行判断的边界 |
|---|---|---|
| NASA [利益相关方与使用情境](https://www.nasa.gov/reference/4-1-stakeholder-expectations-definition/)、[系统工程手册附录 C 和 D](https://www.nasa.gov/reference/system-engineering-handbook-appendix/)、[验证与确认](https://www.nasa.gov/reference/2-4-distinctions-between-product-verification-and-product-validation/) | 先记录使用目标和异常，再写可验证要求，双向追踪每个设计结果与验证证据。按图纸合格和实际场景好用分别检查 | 对小硬件项目保留有用字段，不照搬大型项目审批和文档数量 |
| 嘉立创 [导线与全局网名](https://prodocs.lceda.cn/cn/schematic/place-wire/index.html)、[网络标签](https://prodocs.lceda.cn/cn/schematic/place-net-label/)、[跨页连接](https://prodocs.lceda.cn/cn/schematic/place-off-page-connector/) | 检查网络作用域、跨图页对象与全局名，输入、输出、双向的显示样式要和实际功能对照 | 不把 KiCad 或其他编辑器的网络语义直接搬入。图上看起来连上仍须追脚网 |
| 嘉立创 [原理图规则](https://prodocs.lceda.cn/cn/schematic/design-design-rule/)、[边界与格点检查](https://prodocs.lceda.cn/cn/schematic/design-check-drc/)、[转板及封装检查](https://prodocs.lceda.cn/cn/schematic/design-update-convert-schematic-to-pcb/index.html) | 逐页查偏格、出框、器件和封装 ID、脚号及变更选择 | 部分越框和不参加检查的对象仍需独立验证。同步前查同一板组与已有铜 |
| [乐鑫原理图检查表](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32s3/schematic-checklist.html)、[WROOM-1 数据手册](https://documentation.espressif.com/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf) | 分开检查芯片和模组、存储组合、启动绑带、复位和供电 | 按实际后缀核对可用脚，不能把芯片外围再装到集成模组上 |
| TI [逻辑数据手册读法](https://www.ti.com/lit/an/szza036c/szza036c.pdf)、[稳压器基础](https://www.ti.com/lit/an/snva020b/snva020b.pdf)、[TPS63802 实例](https://www.ti.com/lit/ds/symlink/tps63802.pdf) | 逻辑门限按保证值算余量，电容选型与稳定条件、参考电路及实际布局联查 | 不采用万能电容组合和通用线宽。特定器件参数仍回具体型号手册 |
| [OSHWA 硬件资料组织](https://oshwa.org/resources/sharing-best-practices/)、[JLCPCB 贴装坐标](https://jlcpcb.com/help/article/pick-place-file-for-pcb-assembly)、[Tektronix 测量参考](https://www.tek.com/en/documents/application-note/probing-techniques-accurate-voltage-measurements-power-converters-oscillos) | 保留可编辑源与 BOM，贴装核坐标面别和旋转，波形记录测点、参考与探头 | 用户工程不自动开源或上传，实测须满足仪器和电路适用条件 |

## 实际读过的公开技能

| 文件 | 采用 | 调整 |
|---|---|---|
| [Keitark 立项](https://github.com/Keitark/pcba-design-skills/blob/main/.agents/skills/plan-electronic-product/SKILL.md) 及[问题表](https://github.com/Keitark/pcba-design-skills/blob/main/.agents/skills/plan-electronic-product/references/intake-checklist.md) | 工作状态、异常、接口、供电、产量和约束分栏 | 只问未解决且影响方案的事项，现有项目不重复访谈 |
| [Hardware Design Toolkit 需求](https://github.com/ctresb/hardware-design-toolkit/blob/main/skills/product-discovery/SKILL.md) 与[系统方案](https://github.com/ctresb/hardware-design-toolkit/blob/main/skills/specs-engineer/SKILL.md) | 从用户行为到决策记录、引脚和电源预算、候选 BOM | 保留中文、小项目按需写表，不强求固定数目候选或使用另一套工具链 |
| [Hardware-Copilot hw-plan](https://github.com/Natchpai/Hardware-Copilot/blob/main/.claude/skills/hw-plan/SKILL.md) 与[规格](https://github.com/Natchpai/Hardware-Copilot/blob/main/.claude/skills/hw-plan/references/spec.md) | 分开记录产品要求、实施任务和证据，适应工程及非工程用户 | 加入需求 ID 到模块和测试的离线对照，以及版本和本地文件摘要。未运行其 hooks |
| [Keitark 图面整理](https://github.com/Keitark/pcba-design-skills/blob/main/.agents/skills/schematic-humanizer/SKILL.md) 与[视觉复核](https://github.com/Keitark/pcba-design-skills/blob/main/.agents/skills/schematic-humanizer/references/visual-audit-checklist.md) | 保留可追踪的近端实线、远端命名、整页与密集区双重审查 | 使用 EasyEDA 的真实引脚、旗标、导出和重载语义。几何整理与改电路分开授权 |
| [easyeda-agent](https://github.com/zhoushoujianwork/easyeda-agent) 本机 v1.17.1-dev.3 | 参考安装包的 design-flow、part-selection、schematic-data、schematic-placement、schematic-wiring、auto-layout-sop、project-import、pcb 等章节，并以当前帮助和离线运行核命令 | 局部短桩方法仅用于需要的端口和标记。旧 fanout 的全引脚贴标签、跳过机械及散热脚或任意脚本写编辑器不作为通用步骤 |

上述外部工作流仅用于综合方法。直接随包提供的[布局样本](../assets/ldo-layout.json)来自本机 easyeda-agent v1.17.1-dev.3 的 `library/modules/ams1117-3v3.layout-input.json`，保留[原 MIT 许可](easyeda-agent-LICENSE.txt)。该包的模块目录只标注离线布局与组合已验证，PCB 和实物没有验证。脚表和两张离线预览用于同一练习。原有几何代码另见[对应许可证](jlceda-geometry-LICENSE.txt)。
