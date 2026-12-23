# VisuReach 视频选择题实测

[DeepSeek 官方 API 三套评测指南](SUITE_zh.md) · LongVideoBench、Video-MME、MLVU Dev 的目录、批处理和独立计分。

在 Linux 仓库根目录执行 `python -m benchmark`。每次运行固定一个模型、一份题单和一种工具条件。每题启动独立的 MCP stdio 进程，使用新的 VisuReach 缓存。驱动负责绑定视频和登记问题，模型自主选择工具并给出一个选项字母。默认使用 DeepSeek Chat Completions 的流式接口。无需 DSH 账号或第三方模型 SDK。

## 1. 准备题目

以下命令使用当前云环境的路径。其他机器需要 Python 3.12、Node.js 24、FFmpeg、FFprobe 和 [IC-01 配置](../video_observer_offline060/docs/SETUP_zh.md)。配置 JSON 至少指定绝对路径 `pythonPath` 和 `evidenweftPath`，后者使用[绑定版本](../docs/ALGORITHM_BINDING.md)，不指定其他开发仓库。程序关闭下载并覆盖缓存位置及实验条件。

按 [Video-MME](https://github.com/BradyFU/Video-MME) 的许可取得题目和视频。使用无字幕条件。支持 [Hugging Face](https://huggingface.co/datasets/lmms-lab/Video-MME) 的单个 Parquet 文件、按视频嵌套 `questions` 的 JSON 数组，或每行一题的 JSONL。Video-MME 优先使用 video 字段指定的相对路径，否则使用 `videoID.mp4`，只有官方模板编号时使用 `video_id.mp4`，请将 `--media` 指向存放这些文件的目录。多分片需先合并为统一题单。只在读 Parquet 时需要 PyArrow。

```bash
cd /workspace/dsh-VisuReach
source /workspace/venv/bin/activate
# 在新环境读 Parquet 前执行，当前云实例已安装
python -m pip install pyarrow==27.0.0
questions=/workspace/data/videomme/test.parquet
media=/workspace/data/videomme/data
python -m benchmark check "$questions" --media "$media"
```

自定义 JSONL 示例，路径相对媒体目录。也可以使用带字母前缀的选项。必须有可用的金标、唯一问题 ID 和本地视频。检查命令不联网，会按视频内容计算 SHA-256。

```json
{"id":"demo-1","video":"smoke.mp4","question":"视频时长是多少？","options":["3 秒","5 秒","10 秒","30 秒"],"answer":"A"}
```

## 2. 小样本试跑和批量实测

在环境设置中安全配置 `DEEPSEEK_API_KEY`，允许 HTTPS 访问 `api.deepseek.com`。把 `MODEL` 设为账户当前可用的模型 ID。不要在配置、命令行参数和日志中写密钥。执行 run 会产生费用并发送问题、选项和工具结果。只有在素材许可允许的情况下才提交。

- `--mode text` 仅开放元数据和数值分析，适用于支持工具调用的纯文本模型。此时观察帧数恒为零，只能当作文字对照。
- `--mode vision` 还开放原帧提取，向接口提交 PNG。先确认所选模型同时支持工具调用、流式应答和 base64 image_url。接口不支持时不会静默切换模式。其他兼容服务用 `--endpoint https://主机/完整路径/chat/completions`，非官方主机只读取单独的 `QA_API_KEY`。
- `--condition A` 为时间导航对照，`B` 增加证据查询和数值比较。两组都只开放 [session.py](session.py) 中明确列出的工具子集，排除重开视频、下载、字幕、ASR、裁切、拼图与 PrediLoom。每个结果的 tools 保存实得工具名。保留片内烧录文字。

```bash
: "${MODEL:?请先设置模型 ID}"
mode=text  # 确认接口支持图片后改为 vision
common=("$questions" --media "$media" --config /workspace/visureach.json --model "$MODEL" --mode "$mode")
python -m benchmark run "${common[@]}" --limit 1 --out /workspace/qa/pilot
```

检查 pilot 的 results.jsonl，确认模型使用、图片输入、失败原因及费用符合预期。调试用素材应来自开发分区。以下两轮会分别跑完整题单，适用于独立准备的评测集。正式评测前按需重新指定 questions 与 common。控制同一模型、题单、缓存条件与预算，重复实验时轮换 A/B 的执行顺序。

```bash
for arm in A B; do
  python -m benchmark run "${common[@]}" --condition "$arm" --max-calls 8 \
    --out "/workspace/qa/$arm" || break
done
python -m benchmark compare /workspace/qa/A /workspace/qa/B --costs elapsed_s total_tokens
python -m benchmark compare /workspace/qa/A /workspace/qa/B --costs peak_pss_mib
```

默认串行，每题 600 秒，最多 8 次模型工具调用，每次模型请求最多生成 2048 Token。可用 `--timeout`、`--max-calls`、`--max-tokens` 调整。预算按工具调用计，最多调用模型 1 + max_calls 次，历史消息和图片会重复计费。单次并行请求的工具数超出剩余预算时整批拒绝。普通失败继续下一题，HTTP 400/401/402/403/404/422/429 保存当前失败后停止。没有自动重试。原命令加 `--resume` 校验配置、源码和题单，仅继续尚未写入的题。已经记录的失败不重发。中断时未落盘的当前题可能重复计费。改变参数或重测失败样例请用新目录。

## 3. 官方评分

带 video_id 的完整运行自动导出 video_mme.json，response 保留原始最终输出，无回答留空。使用 [Video-MME 官方说明](https://github.com/BradyFU/Video-MME/tree/9be3eb1e1d1789259524ee27f2054da538c535c5#evaluation) 推荐的 [评分脚本](https://github.com/thanku-all/parse_answer/blob/afd52cfe3dde5b3685e0d4f760c10c756860c758/eval_your_results.py)，执行前校验脚本 SHA-256。脚本要求每个入选时长组有 300 段视频，驱动另检查每段 3 题。使用未改动的官方数据、时长和类别字段。完整成绩需包含 short、medium、long 全部 2700 题。单时长结果须标注分区。驱动不会上传成绩。

```bash
scorer=/workspace/scratch/eval_your_results.py
# 当前实例已经准备好脚本。新环境只需提取该版本一次。
if ! test -f "$scorer"; then
  mkdir -p /workspace/scratch
  git clone --bare https://github.com/thanku-all/parse_answer.git /workspace/scratch/parse_answer.git
  git -C /workspace/scratch/parse_answer.git show afd52cfe3dde5b3685e0d4f760c10c756860c758:eval_your_results.py > "$scorer"
fi
python -m benchmark official /workspace/qa/A --scorer "$scorer"
python -m benchmark official /workspace/qa/B --scorer "$scorer"
python -m benchmark compare /workspace/qa/A /workspace/qa/B --official --costs elapsed_s total_tokens
```

official.txt 为上游报告，official.json 用同一提取函数记录未舍入的官方准确率 official_accuracy、可提取答案的覆盖率 coverage 和官方判对数除以全题数 official_correct_over_all。上游脚本会忽略无法提取 A–D 的回答，也可能从解释性文本中提取字母。请同时报告覆盖率和失败率。compare 默认采用下述严格计分，传 --official 才采用官方计分。

## 4. 结果口径

输出目录需在仓库外。保留原始题单及许可，结果含标准答案、模型最终输出和工具参数，勿公开未脱敏记录。程序不保存 API 密钥、推理内容、完整 API 报文或 PNG。

- **run.json** 保存题单与源码签名、模型、预算和实验条件。**results.jsonl** 每题落盘，含问题 ID、源 SHA、选择、逐次工具参数、PTS、源帧序号、证据 ID、图片哈希和模型各轮用量。**summary.json** 记录准确率、失败分类、按时长/领域/题型分组的结果和各指标的有效数、均值、最近秩 P95 与和。只有 complete 为真才覆盖整份指定题单，limit 仍然是子集。
- **QA** 按问题等权，正确数除以已记录题数。仅接受单个合法字母，忽略首尾空白和大小写。无效输出和异常计错，答错但格式正确不计运行失败。官方成绩需使用官方完整划分、同一字幕条件及官方脚本确认，本地子集和自定义题单只报告本地准确率。
- **时间** elapsed_s 从单题开始到会话清理完毕，含冷缓存启动、开片、推理和工具往返，不含批量预检、结果落盘。first_response_s 从单题开始到第一段非空内容、推理或工具增量，api_ttft_s 从首次发请求算起。空角色、保活行不计。未响应记空。
- **调用与观察** host_calls 是驱动开片和登记目标，tool_calls 是模型触发并进入处理的调用数，含错误。returned_frames 只计 MCP 实际附件。observed_frames 统计新增附件随后随请求获得完整正常模型响应的次数，unique_frames 按同一视频的 PTS 去重。image_inputs 另计成功请求重放的历史图片。复用引用、元数据、仅解码和请求失败均不增加观察数。API 接受图片不能证明模型理解了内容。
- **用量** 逐轮累计服务端 usage 中的输入、输出和总 Token。缺报的项目记空，已有逐轮数保留。CPU 为本地驱动和已回收子进程的用户态加内核态秒数。Linux 每约 100 ms 采样进程树 smaps_rollup，同一时刻求和后取 RSS/PSS 峰值（MiB）。含驱动及采样开销，可能漏掉短进程，不含服务端算力。跨题比较内存用 mean 或 p95。
- **Pareto** 仅比较相同题单和视频内容的完整运行。最大化准确率，同时最小化所选各项的每题均值。另一点在所有轴不差且至少一轴更优时，该点被支配。完全相同的点均保留。全部失败或所选成本缺测的运行列入 excluded。比较前核查失败率，避免把快速失败误读为节省资源。可选轴见 `python -m benchmark compare --help`。

## 离线回归

云实例已准备 3 秒测试视频。其他环境可用 FFmpeg 的 testsrc2 生成同规格样片。测试替换 HTTP 响应，实际运行 Node 与 Python 视频处理链，不发起付费调用。

```bash
mkdir -p /workspace/media
ffmpeg -n -loglevel error -f lavfi -i testsrc2=size=320x240:rate=15:duration=3 -c:v mpeg4 /workspace/media/smoke.mp4
VR_TEST_SCORER=/workspace/scratch/eval_your_results.py VR_TEST_CONFIG=/workspace/visureach.json VR_TEST_MEDIA=/workspace/media \
  python -m unittest discover -s tests -p 'test_video_qa.py' -v
```
