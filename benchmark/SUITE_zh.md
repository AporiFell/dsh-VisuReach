# 使用 DeepSeek 官方 API 批量评测三个视频 QA 数据集

在 VisuReach 仓库根目录运行。默认采用各数据集的无外部字幕、单选题条件。每题独立会话，允许模型自主决定是否查证。三套题分别计算分数和资源成本，避免用同一个分母混合不同任务。

| 数据集 | 推荐观察方向 | 输入与计分 |
| --- | --- | --- |
| [LongVideoBench](https://github.com/longvideobench/LongVideoBench) | 长视频中的指代、事件关系、跨时段推理 | 验证集，按题准确率，另按时长组和问题类别报告 |
| [Video-MME](https://github.com/BradyFU/Video-MME) | 短中长视频、领域差异、随时长变化的资源成本 | 标注版 900 视频、2700 题，使用上游推荐脚本，另报回答覆盖率 |
| [MLVU Dev](https://github.com/JUNJIE99/MLVU) | 细节定位、计数、顺序、剧情及主题推理等 | 七类选择题，按类别准确率的算术平均值 M-Avg 评估 |

## 准备

按数据集条款取得视频和标注，并确认允许提交给所用 API。单独准备开发样例。评测视频和未脱敏结果均放在仓库外。当前环境的 Python 虚拟环境、VisuReach 配置和评分脚本已准备好。新机器先按[基础说明](README.md)准备依赖。

```bash
cd /workspace/dsh-VisuReach
source /workspace/venv/bin/activate
bash benchmark/prepare.sh /workspace/qa-scorers
```

prepare.sh 仅提取固定 Git 提交中的评分源码，校验 SHA-256，已存在的脚本只校验。需要访问 github.com。数据目录默认如下，可以用 DATA_ROOT 替换 /workspace/data。

```text
/workspace/data/
  LongVideoBench/lvb_val.json
  LongVideoBench/videos/<video_path>
  videomme/test.parquet
  videomme/data/<videoID>.mp4
  mlvu/json/1_plotQA.json 至 7_topic_reasoning.json
  mlvu/video/<任务名>/<video>
```

- [LongVideoBench 数据](https://huggingface.co/datasets/longvideobench/LongVideoBench) 使用原生 candidates 和从 0 开始的 correct_choice。也支持 option0 至 option4 的平铺格式。无金标测试集不能本地计分。运行结束导出 longvideobench.json，按问题 ID 保存原始回答。
- [Video-MME 数据](https://huggingface.co/datasets/lmms-lab/Video-MME) 的文件名可在准备时调整。单独运行也支持嵌套 JSON，详见[基础说明](README.md)。
- [MLVU 标注](https://github.com/JUNJIE99/MLVU/tree/bc1a68d1efbcdb949a20a83677e1e8b4ec9f3e79/data) 与 [Dev 视频](https://huggingface.co/datasets/MLVU/MVLU) 按原始七个文件读取。支持 plotQA、needle、ego、count、order、anomaly_reco、topic_reasoning 子目录，也支持带数字前缀的对应目录或扁平 video 目录。每个文件必须唯一匹配。未纳入生成题、MLVU Test 新增题型或外部裁判。

## 执行

将 DEEPSEEK_API_KEY 安全绑定到 api.deepseek.com，设置 MODEL 为账户支持的实际模型 ID。套件固定使用官方 Chat Completions 端点。MODE 必须明确指定。vision 要求模型同时接受工具、流式请求和 image_url 原帧。text 是无图片对照，观察帧数恒为零。请勿以纯文本分数代替视觉实测分数。

```bash
# 只预检，不发起 API 请求
bash benchmark/suite.sh check
# 也可只看标注问题，无需视频
python -m benchmark check /workspace/data/mlvu/json --dataset mlvu --annotations-only

# 小样本，每套最多一题。以下命令开始计费
export MODEL="替换为实际模型ID"
export MODE=vision
LIMIT=1 OUT_ROOT=/workspace/qa/pilot bash benchmark/suite.sh run

# 确认试跑的图片、费用和响应正常后，再分组跑完整评测
ARM=A OUT_ROOT=/workspace/qa/A bash benchmark/suite.sh run
ARM=B OUT_ROOT=/workspace/qa/B bash benchmark/suite.sh run

# 离线评分和相同题单之间的 Pareto 比较
OUT_ROOT=/workspace/qa/A bash benchmark/suite.sh official
OUT_ROOT=/workspace/qa/B bash benchmark/suite.sh official
for name in longvideobench video-mme mlvu; do
  python -m benchmark compare "/workspace/qa/A/$name" "/workspace/qa/B/$name" \
    --official --costs elapsed_s total_tokens
done
```

套件在第一次付费请求前依次预检全部输入，包含读取原片计算哈希。单个数据集启动时再次校验。默认 MAX_CALLS=8、TIMEOUT=600 秒、ARM=B。可设 VR_CONFIG、SCORERS 指定配置文件及评分器根目录。输出在 OUT_ROOT 下按数据集分开，原命令重跑会续接未记录题。改变预算、模型或样本范围时请使用新输出目录。仅运行一套时可用 [run 命令](README.md) 加 --dataset longvideobench、video-mme 或 mlvu。

## 复核结果

每个数据集的 summary.json 使用严格单字母口径，全部已记录题计入分母。参考评分在 official.json。子集只作流程验证。计分不会再次请求模型，也不会上传成绩。查看 [资源指标定义](README.md#4-结果口径) 和逐题 results.jsonl。

- **LongVideoBench** 使用其推荐的 [lmms-eval 评分函数](https://github.com/EvolvingLMMs-Lab/lmms-eval/blob/b328f2b282eca509fe9f78a15b29748cf48a404a/lmms_eval/tasks/longvideobench/utils.py)。上游对无法解析的非空回答可能随机选择，本驱动将随机种子固定为 0。接口失败或空输出直接计错。coverage 表示非空最终输出比例。
- **Video-MME** 使用 [官方推荐脚本](https://github.com/thanku-all/parse_answer/blob/afd52cfe3dde5b3685e0d4f760c10c756860c758/eval_your_results.py)。coverage 表示可提取答案的比例。每个入选时长组需有 300 段视频，每段 3 题。
- **MLVU Dev** 使用[原始评测模板](https://github.com/JUNJIE99/MLVU/blob/bc1a68d1efbcdb949a20a83677e1e8b4ec9f3e79/evaluation/multiple_choice_evaluation/choice_bench.py)的 check_ans，要求七类齐全，失败计错。coverage 表示非空最终输出比例。原始 2175 题中，6 题重复匹配金标，2 题找不到金标，4 题存在空选项，1 题题干为空，类别有重叠。预检按任务名和从 0 开始的行号列出问题。重复金标取上游最后匹配项，空选项保留位置。空题干及无匹配金标的 3 题记 invalid_annotation，不调用模型，保留在分母中。其他版本以实际预检为准。

参考评分仅加载校验过的评分函数，不需要下载推理模型或安装 GPU 框架。离线回归可执行以下命令。

```bash
VR_SCORERS=/workspace/qa-scorers VR_TEST_CONFIG=/workspace/visureach.json \
VR_TEST_SCORER=/workspace/qa-scorers/eval_your_results.py python -m unittest discover -s tests -v
```

## 多帧请求的传输方式

默认使用 inline，原图随请求及历史消息一并发送。若网络代理对大请求有大小限制，可在启动前设置 `export IMAGE_TRANSPORT=files`，或给单套 run 增加 `--image-transport files`。此模式只支持 DeepSeek 官方端点和 vision 模式，需选择支持 file 块的模型。变更传输方式请使用新输出目录，单独保留先前失败记录。

驱动通过 [Files API](https://api-docs.deepseek.com/guides/files_api/) 逐帧上传原始 PNG，使用文件 ID 代替内联图片，同一题内按 PNG 哈希复用。每次上传设置一小时过期，结束时主动删除。results.jsonl 的 files 字段记录上传和确认删除的文件数，不保存 ID。上传确认不计为观察，仍需模型成功响应。文件上传和清理时间计入任务耗时，api_calls 只计模型推理请求。使用前确认素材可发送给该服务并允许临时存储。

### 超时与 CPU

超时终止整个进程组时，尚未被父进程回收的视频处理进程可能无法进入 getrusage 的子进程累加值。结果同时记录 cpu_waited_s 和 cpu_sampled_s。前者由 getrusage 得到，后者在采样内存时按进程树累加用户态、内核态和已回收的子进程时钟，并扣除该题开始前的基线。正常题用前者，超时题用两者中的较大值作为 cpu_s 估计，可能漏掉最后一次采样之后的工作。
