# 第三方材料与归属

本仓库的 [MIT 许可](LICENSE)适用于原创内容。下表所列材料保留上游作者、版权及许可声明。

|材料|来源与范围|许可|
|---|---|---|
|[clip_geometry.py](scripts/clip_geometry.py)|[jackwang988/jlceda-pcb-ai-workflow](https://github.com/jackwang988/jlceda-pcb-ai-workflow/blob/main/scripts/geometry_audit.py) 的 `box`、`crossing`、`wire_hits_body` 几何函数。取用文件的 Git blob 为 `f2f1a8f0c0fd56fc170df22efaf093d496581b47`|[上游 MIT 声明](references/jlceda-geometry-LICENSE.txt)|
|[ldo-layout.json](assets/ldo-layout.json) 与配套的 [TSV](assets/ldo-pins.tsv)、[自动预览](assets/ldo-auto.svg)、[手动预览](assets/ldo-manual.svg)|[zhoushoujianwork/easyeda-agent](https://github.com/zhoushoujianwork/easyeda-agent) v1.17.1-dev.3 的 AMS1117-3V3 离线练习输入 `library/modules/ams1117-3v3.layout-input.json`，以及围绕该输入整理的脚表和预览|[上游 MIT 声明](references/easyeda-agent-LICENSE.txt)|

许可附件中“本项目”“本技能包”等字样指各自的上游项目。此处未打包上游连接器、扩展美化模块、第三方规则库或厂商文档。材料适用边界详见[来源说明](references/sources.md)和[社区方法](references/community.md)。

外部课程、规范和器件手册以链接指向原始发布者。外部工具和 Python 依赖由使用者单独安装，遵循各自许可。

## 公开项目复核案例

[练习题库](assets/study.json)和[交互页](assets/demo/project-review.html)采用独立编写的讲解、重新统计的结果和条件算例。项目快照、应用程序、工程原件与原始测量文件均未随包分发。

- [KB84 contributors · KB84 AI + EDA](https://github.com/xiaotian-R/kb84-ai-eda/tree/2d35f4830bfb0e014e4e06284a4b9f8dc55b7d7b) © 2026 KB84 contributors。对硬件网表和公开验证记录重新分组、统计和中文归纳，调整了呈现方式。按[分类授权](https://github.com/xiaotian-R/kb84-ai-eda/blob/2d35f4830bfb0e014e4e06284a4b9f8dc55b7d7b/LICENSE.md)，原软件为 MIT，硬件为 CERN-OHL-P-2.0，原创文档和验证记录为 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。
- [LCEDA Layout Skill 的 Board2](https://github.com/staystrongluo-eng/lceda-layout-skill/tree/8ae211422cc296a98d94315be5f0fe1424819390/cases/case4_foc_board2) 仅用于核对统计口径。未确认该版本有明确的再分发许可，未引入其代码、图像或板档。
- [清平调 EDA](https://github.com/2160763843a-cpu/qingpingdiao-eda/tree/bc4c236b6007629763c34d5c9c8a70708dd3a5c3)（MIT）、[Litz](https://github.com/Litz-Sim/litz/tree/74233fed370dda0adfbe9c6047aaedb00f285901) 和 [Litz EasyEDA](https://github.com/Litz-Sim/litz-easyeda/tree/de9cb2c39701df2f29a41b5769f43e5dade00bbd)（Apache-2.0）用于比较实现、测试与适用边界。未引入这些项目的源代码。
