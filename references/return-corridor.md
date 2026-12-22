# 换层信号附近的回流核验

适用于嘉立创 EDA 专业版四层通孔板，顶层 L1 与底层 L4 之间的直线信号换层。先用[高速分段复核](high-speed-validation.md)查整条走线和参考面，再对每个换层点做局部检查。顶面邻层为 L2，底面邻层为 L3。先从实际叠层、铜区和信号路径确认参考网。内层有分区时按区域和信号分别运行。不能为了使检查通过，把电源参考改填成远处的地层。

## 准备

- 从同次保存、重载、重铺的版本取 PCB 回读、光绘、钻孔及 `route_cam.py` 收据。先处理错误板号、铜岛混网、缺口、泪滴失配和未确认的归档差异。查询文件里的过孔 ID 必须在本次回读中确认。
- 分别在 L2 和 L3 选择一个已核实接入相应主铜的金属化通孔作为锚点。脚本核对孔网、名义孔径和钻孔后孔环归属。若锚点设在错误分区，只能说明与错误分区的几何关系。要先用工程网表和 CAM 证实锚点用途。
- 从技能根目录执行。Python 需要 Shapely 2。输入按现有四层公制 Gerber 与直通钻孔适配器解析，命令仅读取，不放孔、不重铺、不调用编辑器。

```sh
python3 -B scripts/return_corridor.py board.json gerber.zip route_cam.json query.json > return.json
```

以下为[脱敏夹具](../tests/test_return_corridor.py)的完整参数。示例数值只用来重现几何对比。实际取值须根据厂商布局要求、叠层和项目工艺确定，在 `source` 中写明来源与采用理由。各参数单位为 mm。

```json
{
  "project": "fixture",
  "pcb": "test",
  "source": "synthetic sensitivity case, not a design limit",
  "nets": ["CLOCK"],
  "references": {
    "L2": {"net": "GND", "seed_via": "anchor"},
    "L3": {"net": "GND", "seed_via": "anchor"}
  },
  "radius_mm": 1.6,
  "probe_mm": 0.75,
  "min_width_mm": 0.06
}
```

## 判断与处理

1. 对每个选定网络枚举回读中的全部过孔。每面要求一条直段从孔心引出。从孔心沿走线取 `probe_mm` 处为观察点，位置应越过该孔的实际反焊盘。遇到分叉、偏心、缺面、首段太短或观察点落在信号盘内，输出 `inconclusive`，需复核实际换层和支线。不要通过加大忽略区消除告警。
2. 独立检查两侧从观察点到首段终点或搜索半径之间的线宽投影。若 `uncovered_mm2` 非零，先查实际分割、孔列或铜边。首段投影之外仍需整网检查。观察点与孔心之间的过渡、焊盘扇出和圆弧不由此项证明。
3. 先在钻孔后的指定内层取锚点所在连片，再以信号孔为圆心截取 `radius_mm` 内的铜，按 `min_width_mm` 的一半向内收缩，检查观察点和邻近回流孔的中径整圈是否仍在同一局部连片。查全局连通后再裁切，可识别邻近孤岛。先裁切再收缩，可识别必须绕出窗口的回路。半径是局部范围，不能解释成回流路径长度。孔环过薄或靠近窗口边界可能导致保守告警。按原始铜形和参数敏感性复核。
4. 同一参考网要求两层候选孔 ID 有交集。两边各找到一枚不同的孔仍标 `no_common_return_via`。`off_seeded_plane` 表示未接入所选铜片，`no_local_corridor` 表示在给定范围和宽度下未找到通道。存在局部通路的 `local_geometry_found` 只证明上述几何条件。芯片地、其他通孔焊盘、差分对对称性、并联路径和真实阻抗还需另查。
5. 从地参考切换到电源参考或两个参考网不同时，固定返回 `ac_return_review`，逐层保留候选并要求交流回流证据。优先调整层别或路径。仍需换层时，查实际旁路器件两端的网名与实装状态、到两片参考铜的接入、环路、有效频带和波形。严禁把不同电源和地用过孔短接。不能仅凭某个电容、两个近孔或统一电容值放行。
6. 退出码 0 表示本轮局部几何已找到且无额外归档项，1 表示有待复核项，2 表示输入或格式不支持。联用时保留上游各项非零状态。发现风险后先做候选和影响分析，修改后用新回读和两套同版光绘复算，重跑原生 DRC、整网路径和信号完整性验证。

## 方法依据与边界

- [嘉立创缝合孔](https://prodocs.lceda.cn/cn/pcb/place-suture-vias/index.html)与[重建铺铜](https://prodocs.lceda.cn/cn/pcb/place-copper-region/index.html)说明工具操作。实际复核对象是重铺并扣孔后的铜形。
- [KiStitch 的假设与限制](https://github.com/hatlabs/kistitch/blob/a4cb307e6dcb20b48d760c64fb4ed2f306c3e357/README.md#limits)提示了仅找最近地层的局限。这里显式指定两片参考网，使用局部连通和铜宽筛查，不复刻其路径距离、默认阈值和放孔算法。
- [KiCad Happy 换层检查](https://github.com/aklofas/kicad-happy/blob/6b9767e19979cdef91631573753b1547efdbeab9/skills/kicad/references/pcb-layout-analysis.md#layer-transitions-via-return-path)、[Altium Return Path](https://www.altium.com/documentation/altium-designer/pcb/design-rule-types/high-speed) 和 [TI SLLA414A §3.5](https://www.ti.com/lit/an/slla414a/slla414a.pdf#page=8)用于区分参考连续性、换层和交流回流。Altium 的导体边缘余量与这里的通道宽度是两个不同量。

## 两个参考网之间的电容路径

`scripts/bridge_candidate.py` 仅用于核查 L1/L4 间的直通孔。按同一批输入重算 `return_corridor.py`，另读网表和明确指定的两端贴片电容。只把电容靠近信号孔当初筛条件。两个焊盘都要在搜索圆内，所在面的钻孔后实铜分别能通到相应网络的孔环，而且是对应内层探测点已在本地找到的同一只孔。先裁切再内缩，拒绝借搜索圆外远端的铜绕回。两个不同参考网不能靠一只金属化通孔相连。

```sh
python scripts/bridge_candidate.py board.json board.zip board-route_cam.json \
  corridor.json fresh.enet capacitors.json > candidates.json
```

`capacitors.json` 需按本板的入料表项逐个填写，示例值只说明格式。

```json
{"source":"本版网表、贴装表和单体电容手册的版本标识","capacitors":{"C7":{"mpn":"实际制造商料号","value":"100nF"}}}
```

- 限于已确认的电容。脚本要求 ENET 的 `Add into BOM` 为 `yes`，并核对位号、唯一码、值、料号及两个参考网。实际装配变体、DNP 和偏压后的容值另查。不能把旁路电容当作高速差分线的串联电容。
- `witnesses` 只是几何候选，仍须核对上游条目、孔对回流、电源面切割、ESL、自谐振及电源阻抗。缺少候选可能由短线、多分支、起点偏移、搜索半径或参考面缺口造成。`partial_checks` 记录部分筛查原因，不是所有未通过路径的穷举。先区分不适用、信息不足和确切缺口，再选择缩短换层、改为同层或调整参考铜。严禁只为增加候选数量扩大判定窗口。
- 支持范围与上一节相同，另要求可匹配两面的焊盘闪光、金属化通孔和原生 ENET。有效结果固定返回 1，待工程复核。错误输入或超出能力返回 2。每次重铺后用新归档重新运行，保留两轮数据。
