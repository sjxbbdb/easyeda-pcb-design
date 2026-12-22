# 本地跟课工具

输入为有权处理的本地视频、已就绪的 faster-whisper 模型目录和单集时长。脚本不登录网站、不访问账号、不控制 EDA、不保存平台链接中的凭据。保留素材和识别中间件在私有临时目录。只外发自写笔记、时间点和最小统计。默认中文。

## 从选集到回看

1. 用浏览器或搜索工具找公开课，核实作者和单集。对本地整理的目录运行 `python3 choose_lesson.py metadata.json`，按 **单集** 1800–3600 秒及标题关键词筛选，合并同一 BV 与分集，仍需看课程是否有真实操作。输入如 `{"a":{"bvid":"BV1Uo61BGEUv","owner":"荣洋电子RYDZ","pages":[[18,35725840216,2034,"18.第一个DCDC模块的PCB布局布线设计"]]}}`。不将标题得分当作工程质量。
2. 在隔离解释器环境安装 [可选依赖](requirements.txt)。一次运行用一个不存在的新输出目录。下方以硬字幕在高度 81.5% 到 92.5% 的课堂为例。未确认硬字幕区域时去掉 `--ocr .815 .925`。若课程没有授权本地来源，只做允许的在线观察并说明实际覆盖。不要将相邻分集拼起来交作一集。

```sh
python3 -B follow_lesson.py --source "$MEDIA" --model "$MODEL" --out "$WORK" \
  --expected 2034 --seconds 120 --frames --ocr .815 .925
python3 -B ../lesson_cues.py "$WORK" --expected 2034 > "$WORK/check.json"
python3 -B relisten.py "$WORK" "$MODEL" 0
```

3. 运行器记录输入和模型文件 SHA-256，按 PTS 流式解码，约每 0.23 秒提取一次全图与局部变化，截取 16 kHz 单声道。按词中点处理 2.5 秒上下文。重复片段、平均对数概率低于 −0.65、连续语句超过 21 秒或空档超过 10 秒时，关闭 VAD 与提示再试一次。重试仍可能错，原句和复听均保留。回看清单单独保留超过 6 秒的识别空档。检测阈值来自这次试验，需按语言、素材和帧率调整。音频时间差超过 50 ms 或视频 PTS 跳跃超过 1 秒会中止覆盖确认，检查时间基准或重采样，勿删除异常记录。此处的 dBFS 是 100 ms 窗口均方根峰值，不是人声检测。
4. 私有输出含 `audio.f32`、`partNNN.json`、`retryNNN.json`、可选 `captions.jsonl`。在 `review-private.json` 按时间对照两路文本和硬字幕。加 `--frames` 后 `frames-private.json` 列出建议点及前后约 3 秒的目标和实际帧。检查 missing 列表，缺画面必须回源。视图切换前后可能超出 3 秒，按需向两侧延伸。大于 999 个时间块须另做命名与排序适配。复听程序的第三个位置参数为起始秒数，会向本地终端输出短片段文字。
5. `timeline.json` 与 `check.json` 是不带台词的时间轴，不证明语义准确，尚未逐段复查前不能发布学习结论。时间轴检查器使用标准库，可用项目根目录 `python3 -B -m unittest discover -s tests -p 'test_lesson_cues.py'` 回归。参见[跟课方法](../../references/course-to-checks.md)。

本次模型为 [Systran/faster-whisper-small](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120)，CPU int8，Python 3.12。分阶段跟完全课，统一入口另以约 60 秒样本复测。模型权重未随包分发。macOS 上 PyAV 和 OpenCV 同时加载可能出现同名 AVFoundation 类警告，曾在该环境跑完 OCR，仍需检查实际产物与进程退出码。如遇冲突应隔离 OCR 运行环境。

## 复核后生成时间轴

用 `python3 -B review_index.py "$WORK/timeline.json" reviewed.json index.html` 把已复核的原创笔记整理为可搜索页面。输入的 `reviewed.json` 包含 `url`（B 站公开分集标准链接）、`title`、`duration`（秒）、`author`、`scope`（实际复核范围）与 `sections`。每段从时间轴复制 start、end 秒数，另填 title、action、judgement 和 checked（按时间升序排列、已实际核看的秒数列表）。页面只包含这些笔记、回看时间、是否重试与原片链接。检查免不了依赖填报真实性，缺段、空笔记、越界时间和非标准链接会被拒绝。新建文件，避免覆盖旧证据。

## 分集清单与复核回执

运行 `python3 -B scripts/course/series_review.py plan.json receipts.json`，仅用标准库。两个文件都是按分集排列的数组。先冻结清单，再独立生成回执。最小虚构例子如下。

```json
[{"code":"A03","cid":"123","url":"https://example.org/lesson/3","seconds":100,"revisit":false}]
```

```json
[{"code":"A03","cid":"123","url":"https://example.org/lesson/3","expected":100,"video":{"frames":3000,"first":0,"end":99.97,"largest_step":0.034},"audio":{"frames":4688,"first":0,"end":100,"largest_step":0.022},"points":[{"time":45,"action":"检查修改后的标号"}],"lesson":"区分暂态与最终状态","verification":"在独立副本中调换两脚，核对检查是否失败","ocr":{"gaps":[[15,30]]},"gap_frames":[[24]]}]
```

时刻单位为秒，按实际时间戳计算。最大步长上限为音频 0.05、视频 1，起点不超过 1，末端与目录相差不超过 1.5。这些值面向本次格式，其他编码先核时间基准。无长间隔时 gaps 与 gap_frames 均传空数组。检查器只作结构校验，不能验证来源真伪、每秒语义、复核质量或硬件性能。退出 0 表示登记信息完整，2 表示需查缺漏。
