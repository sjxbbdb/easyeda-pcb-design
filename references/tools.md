# 离线复核与输入配置

在技能根目录运行。以下布局示例只用 Python 3.10 以上标准库。项目交付流程见[分阶段记录](trace.md)，命令按任务查[脚本索引](script-index.md)。

## 两个摆位的差异

[样例输入](../assets/demo/)由三个虚拟器件组成。两份快照使用同一组网络、位号和板框，B 将 C1 横移到 U1 旁。运行后用浏览器打开输出文件，可切换层面、查看焊盘并展开原始数据。报告包含文件名、脚网、摘要和焊盘坐标，只在受控位置保存。

```sh
python3 scripts/review.py assets/demo/placement-A.json --profile assets/demo/profile.json --candidate assets/demo/placement-B.json --html > placement.html
```

去掉 `--html` 获得 JSON。`comparison.cap_delta_mm.C1` 的两个值均为 −5.588 mm，分别是供电端及地端到所选目标的中心直线距离变化。连通性、闭环电感和实际线长必须另查。JSON 没有原生铜证据，报告保留待查提示。

## 建立自己的检查配置

先核原理图、料号、预期脚网、板框、原点和尺寸。以下命令将摘要输出到终端，不更新任何基线。

```sh
python3 scripts/review.py assets/demo/placement-A.json --fingerprints
python3 scripts/review.py board.epro2 --board PCB1 --fingerprints
```

对照独立证据确认后，复制[示例配置](../assets/demo/profile.json)到自己的工程目录。修改下列字段，并以 `--profile` 指定。不要只为消除差异而更新摘要。

|字段|检查口径|
|---|---|
|`pin_sha256`、`device_hash`、`outline_hash`|三种摘要绑定脚网、器件名称和板框。后两项按 `json` 或 `epro2` 区分|
|`board_mm`、`antenna_mm`|板框宽高和可选净空矩形。单位 mm，左下原点，顶视投影，矩形为左下和右上坐标。外接框不能替代真实槽口|
|`anchors`、`models`|关注的器件位号与型号核对字符串。关注件以外的移动另查|
|`rails`、`local`、`fast`|电源、局部回路、关键信号。可补 `loads`、`rf_nets`。本脚本限定四层 L2 GND 和 L3 电源的分析假设|
|`groups`|每组列出网络和端点序列。用焊盘间直线检查潜在阻挡，不推断真实走线路径|
|`bypass`|双端电容的供电端、地端对应目标脚。要求电容为 1 和 2 脚，地网名为 GND|
|`mounting`|可选，按 `[x,y,孔径]` 列出预期锁定空网机械孔，单位 mm。未识别的空网孔单独报告|

四层 JSON 使用 [演示格式](../assets/demo/placement-A.json)，坐标及焊盘尺寸为 mil。原生 EPRO2 需要 `--board` 明确指定名称或 UUID。支持直角摆放、特定表贴封装、内层 15/16。解析器范围见[实铜复核](measurement.md)。设置 `--width-mm` 与 `--clearance-mm` 可一起扩大障碍范围。输出中的投影交叉数仅作相同规则下的候选比较。

## 试算扇出和预留孔

```sh
python3 scripts/channel.py board.epro2 --board-name PCB1 --profile project.json --side L1 --direction x --window 3 4 8 9 --width 0.15 --gap 0.15 --reserve 5 7 0.6
```

窗口和预留孔按毫米输入，`--reserve` 为中心和占位外径，可重复。脚本计算贯穿整个窗口的平行直通上界。已有走线、铜区、转弯、阻抗、回流和加工限制需另查。

## 供电压降

```sh
python3 scripts/power_budget.py assets/power-example.json
```

复制[教学工况](../assets/power-example.json)填写实值。同电压域、同方向的共享段使用相同 id。每个负载的 out 和 return 分列去回段，先合计各段电流，再计算每条支路压降，铜损按段仅计一次。预算为全路径 mV。未提供预算时余量为空。充电与放电分工况建模，跨转换器按各端实际电流建立独立模型。

- strip 用成品铜厚 µm、有效宽度 mm、长度 mm。via 用实际导通长度、成品内径 mm、孔壁厚 µm 和并联数量。extra 用已知等效电阻 mΩ。
- 按 R=ρL/A 估算，孔壁截面为 πt(d+t)。参考 [current_check.py 中的铜电阻率](https://github.com/hminhphi/kicad-pcb-workflow/blob/main/skills/pcb-current-check/scripts/current_check.py#L47)。默认 0.0172 Ω·mm²/m，按温度和材料调整。平面扩散、孔间均流、接触、电池内阻和动态压降需要单独核实。
- 示例中 0.8 A 和 0.4 A 两条支路共用 5 mm 长、0.2 mm 宽、18 µm 厚的窄颈。去掉这段后两支各减少约 28.7 mV。电流和尺寸均为教学假设，禁止据此确定工厂线宽或最大电流。

## 更新和复测

完整命令和依赖见[自检](measurement.md#自检)。

指纹按 Python 默认 json.dumps 的 UTF-8 结果取 SHA-256。脚网为排序的（位号、脚号字符串、网名）三元组列表，保留重复。器件清单为排序的（位号、器件名）对。原生与 dump 的器件名、板框表示可能不同，因此分别保存各自指纹。板框分别取原生 11 层 POLY 的 path 列表与 dump 的 outline.points。
