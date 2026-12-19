# Shared-05 · Compatibility & Integration Correction

以 Shared-04 的 `b82e8f651df7fe3b456a064e623807f571833916` 为基线。产品代码提交为 `a686d623de8a4ca8e0f33d637156703ff232adef`。只更新离线共享执行分支，保留 QCSF-6 **PARTIAL**。见[架构](ARCHITECTURE.md)、[本机结果与限制](RESULTS.md)、[逐视频配对表](paired.csv)、[机器检查点](CHECKPOINT.json)和[运行说明](../../../video_observer_offline060/docs/SHARED04.md)。

## 只核验已提交记录

在当前目录运行以下命令。需要 Python 3.12，离线核对不需要多媒体库、原片或模型。

```bash
python3.12 -S -B checkpoint05.py
python3.12 -S -B test_checkpoint05.py
python3.12 -S -B paired05.py | cmp - paired.csv
```

检查输入清单、安装锁、结果文件摘要、跨版本帧序、PNG、时钟、重复查询、整段 DACF、精确定位边界、失败和生命周期回执。可设 `CSV` 指向原始 `runs.csv` 的绝对路径，额外检查原表 SHA-256 与提取值。原表含 240 行，包括另外两个工具。仅提取公开样本身份、时长、尺寸及两条 VisuReach 路径的对照字段。不提交私有原表、源视频、解码图像、问题集或证据账本。

## 从零复跑

测试环境为 Linux x86-64、AMD EPYC 9V74、CPU 0–8、Python 3.12.16、Node 24.24.0、npm 11.21.3、FFmpeg/FFprobe 7.1.6-0+deb13u1、Git 和 util-linux taskset。需要 FFmpeg 支持 libx264、AAC、HEVC、FFV1、PNG 以及 /proc 中的 PSS 信息。保留根目录 npm 包的相对结构。依赖沿用 [Shared-04 锁](../shared-04/requirements.txt)。运行前确保本地 Git 有上述基线及 rc.4 的提交 `0199b3f23847a7d263353f0034f9a7e7a5f9cb33`。浅克隆需先取回这些对象。

```bash
umask 077
P=/absolute/new/private/directory
mkdir "$P"
python3.12 -m venv "$P/venv"
. "$P/venv/bin/activate"
python -m pip install -r ../shared-04/requirements.txt
export Q5_EW="$P/ew" Q5_PL="$P/pl" MEDIA="$P/media"
git clone https://github.com/AporiFell/EvidenWeft.git "$Q5_EW"
git -C "$Q5_EW" checkout --detach 323df669bb806984e18c25b3a75756504d646491
git clone https://github.com/AporiFell/PrediLoom.git "$Q5_PL"
git -C "$Q5_PL" checkout --detach 9e212088c930bce2e02d24ef74dbc337ab0a0726
python -B originals05.py "$MEDIA" --download
bash replay05.sh "$P/run"
```

仅在具备数据集访问权时使用下载选项。已有文件可按 `cases.json` 的样本名放入 `MEDIA`，如 `LVB04.mp4`，再去掉 `--download`。脚本将核对全部 60 个 SHA-256。公共镜像及版本在 `originals05.py` 中。镜像的可用性可能变化，字节不匹配会停止复跑。本次有 57 份从这些镜像取回，另 3 份沿用此前相同 SHA-256 的原始媒体文件。没有带入其任务状态。所有工具调用均在本机执行，无模型请求。

`replay05.sh` 在指定的新目录建立两个分离的 Git 工作树，打包并检查当前插件，执行 JSON-RPC 和直接宿主测试。原片目录之外的工作目录应为空且私有。脚本保留工作树供核验。新结果写在 `$P/run`，用 `--emit` 生成独立检查点，避免把新计时当成旧记录的逐字节重现。调度器固定同一原片的 CPU，独立队列的开始时间及系统缓存随运行环境变化。

## 回执索引

| 入口 | 记录 | 用途 |
| --- | --- | --- |
| originals05.py、inventory05.py | cases.json、results/streams.json | 核对原表身份，保留所有视频轨及附件标记 |
| schedule05.py、compare05.py | results/rc4.jsonl、04.jsonl、05.jsonl | 每条路径各 60 个独立进程和新缓存目录，失败记录照录 |
| repair05.py | results/repair.jsonl | 从 rc.4 新任务独立读取旧版失败五片的完整时钟 |
| tail05.py | results/tail.jsonl | 针对全量测试中相对 rc.4 增时最大的共同样本，04 与 05 同时起跑并交换 CPU 组 |
| interleave05.py | results/interleave.jsonl | 固定每条队列的中间样本，对三条路径交错复测 |
| init05.py、reverse05.py | results/init.jsonl、reverse.jsonl | 进程阶段诊断，另有五核正反序复测 |
| layout05.py、lazy05.py | results/layout.jsonl、lazy.jsonl | 多轨选择、封面拒绝、缺少可用分析库的故障边界 |
| multi05.py、long05.py | results/multi.jsonl、long.jsonl | 真片多轮、完整扫描及 #644 的固定 12 轮序列 |
| Shared-04 的 controls04、fallback04、scope04、lifecycle04 | results/controls.jsonl、fallback.jsonl、scope.json、lifecycle.json | 兼容回退、证据、Scoped Exclusion、隔离与取消 |

`paired.csv` 中的时间、CPU 单位为秒，峰值资源单位为 MiB，块读写为字节。`*_pct` 是相对对照的百分比变化，负数表示耗时或 CPU 减少。失败的行保留实耗，比较格留空。
