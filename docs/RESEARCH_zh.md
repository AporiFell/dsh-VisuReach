# VisuReach 研究与架构

[返回使用指南](../README_zh.md) · [English](RESEARCH.md) · [集成发布状态](../RELEASE_READINESS.md) · [品牌素材](../assets/brand/)

[dsh-video-storyboard](https://github.com/SAOS-3624/dsh-video-storyboard) · [watch-skill](https://github.com/oxbshw/watch-skill) · [对照说明](https://github.com/AporiFell/EvidenWeft-Archive/blob/main/BASELINES.md#中文) · [评测报告](https://github.com/AporiFell/EvidenWeft-Archive/blob/e78cdabf09af45101ff4cc1f4b5b4337db8edf12/bm02/benchmark/BENCHMARK.md) · [诊断数据](https://github.com/AporiFell/EvidenWeft-Archive/blob/e78cdabf09af45101ff4cc1f4b5b4337db8edf12/bm02/benchmark/PARETO_DIAGNOSTICS.json) · [计价规则](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)

[用量明细](https://github.com/AporiFell/EvidenWeft-Archive/blob/main/TOKEN_USAGE.md) · [复现范围](https://github.com/AporiFell/EvidenWeft-Archive/blob/main/REPRODUCIBILITY.md#中文) · [EvidenWeft](https://github.com/AporiFell/EvidenWeft) · [PrediLoom](https://github.com/AporiFell/PrediLoom) · [EvidenWeft-Archive](https://github.com/AporiFell/EvidenWeft-Archive) · [归档索引](https://github.com/AporiFell/EvidenWeft-Archive/blob/main/INDEX.md)

[Issues](https://github.com/AporiFell/VisuReach/issues) · [测试流程](https://github.com/AporiFell/EvidenWeft-Archive/blob/main/WORKFLOW.md) · [Release](https://github.com/AporiFell/VisuReach/releases) · [VisuReach](https://github.com/AporiFell/VisuReach)

下方评测使用 CP04 研究版本。成绩仅适用于报告中的测试条件。

[视频 QA 实测驱动](../benchmark/README.md) 通过独立 MCP 会话比较时间导航与证据查询。评测端保存标准答案，模型端只收到问题、选项、开片信息和授权工具结果。每题核对 PNG 附件与 PTS 回执，并分别登记接口接受和历史重放。合成片的回归使用模拟 API，不能据此推断公开测试集成绩。

[三套评测](../benchmark/SUITE_zh.md)分别使用 LongVideoBench 验证集、Video-MME 无字幕条件和 MLVU Dev 七类选择题。参考计分与严格按题计分分别存档，跨工具组只比较相同题单与原片哈希。

## 工作原理

```mermaid
flowchart LR
    V[本地视频] --> I[证据目录]
    I --> A[Agent 选择区域或时间区间]
    A --> F[回源读取原图或重采样]
    F --> E[比较并记录证据]
    E --> Q{是否需要更多证据?}
    Q -->|是| A
    Q -->|否| R[有证据支持的观察结论]
```

这是概念流程图，并非实际界面截图或录制的演示。

- **先检索再观察：** 建立证据目录，保留 D1–D6 独立提名、图 1／图 2、时序线索和未观察区间。
- **按需回源：** 通过真实源 PTS 读取原尺寸帧，比较裁切区域，或针对片段请求重采样。
- **证据可追溯：** 区分原图、派生图、测量和文字来源，保留裁切父链、对象候选、状态链和观察修订；几何结果与身份假设分别记录证据范围。
- **按需扩展：** 可选 OCR、ASR 和语义检索；独立研究配置提供 AMR 自适应局部细化。

## 基准评测

**BM02 Preview 02** 对 3 个完整观察产品进行评测，覆盖 7 项冻结任务、4 个视频来源和 63 次正式观察。

**对照产品与选择依据。** dsh-video-storyboard（P1，v0.8.3）是采用镜头感知分镜压缩及局部放大的 DSH 原生插件；watch-skill（P2，v1.4.3）通过 MCP 提供持久化视频索引、证据检索与回查。两者均支持 Agent 自主选择工具和继续观察，技术路线互补，且延续 BM01 的冻结对照。P1 使用默认配置；P2 使用原生 MCP 引擎，在录像观察隔离规则下开放 39 个工具中的 16 个，并非完整 DeepWatch 工作区。

| 系统 | 平均受证据支持的事实覆盖率 | 语义 CZ | CZ 且无观测工具错误 | 代理费用（CNY） |
| --- | ---: | ---: | ---: | ---: |
| VisuReach CP04 | 100.0% | 21/21 | 19/21 | ¥8.5630 |
| Storyboard | 98.8% | 20/21 | 13/21 | ¥8.4690 |
| Watch-skill | 82.1% | 11/21 | 11/21 | ¥5.8563 |

![BM02 产品帕累托前沿](https://raw.githubusercontent.com/AporiFell/EvidenWeft-Archive/e78cdabf09af45101ff4cc1f4b5b4337db8edf12/bm02/benchmark/pareto_product.svg)

每个产品各运行 21 次。CZ 指冻结事实完整覆盖、无计入的语义错误及未解决断言；无工具错误为独立附加条件。本基准评测的是完整研究系统，而非单独算法。CP04 **并非** v0.6.0 稳定版。当前仅有一段真实短视频，预览完成了计划中 63/117 次运行，不能据此宣称通用准确率或全面领先。

**费用说明：** 以人民币代理费用为主要经济指标，所有场次按记录的各类 Token、统一冻结单价及汇率计算。DeepSeek API 采用峰谷定价，实际费用可能随计费时段、价格政策及账户路线而变化。因此该金额仅供相对成本比较参考，并非实际账单或现行报价。

**耗时与复现边界：** 除工具耗时外的耗时（含模型等待与端到端总耗时）受网络波动及服务端、宿主等因素影响，仅供参考。工具耗时单独计量，但仍受负载和硬件影响。性能与帕累托前沿仅代表记录条件下的相对表现，不保证绝对指标或相对排序跨环境成立。不保证模型侧与硬件侧复现；算法和工具仅在已记录的受控范围内支持复跑验证。

## 架构与目录

| 仓库 | 职责 |
| --- | --- |
| **VisuReach** | 可安装插件、MCP 工具、观察会话和证据交付 |
| EvidenWeft | 视觉证据提名、目录构建及可回源比较 |
| PrediLoom | 有限预算谓词查询与候选目标识别研究 |
| EvidenWeft-Archive | 冻结实验、评测协议、复现工具和历史结果 |

CP04 集成研究系统使用三个软件仓库的固定版本；稳定插件使用自身随附的运行时。详见[架构与证据契约](../video_observer_offline060/docs/DETAIL.md)。

~~~mermaid
flowchart LR
    H["DSH / MCP 客户端"] --> T["Node.js 工具和会话"]
    V["本地视频"] --> P["Python / FFmpeg 索引和比较"]
    T --> P
    P --> C["候选目录、图和波形"]
    V --> O["真实 PTS 原图与裁切"]
    T --> O
    C --> R["证据查询与可修订台账"]
    O --> R
    R --> H
~~~

Node.js 负责工具接口、会话和证据收据，Python 与 FFmpeg 负责索引、回源和局部测量。原图、派生图、计算和文字各自保留来源，使用者可以按观察目的选择查看范围和精度。

| 路径 | 内容 |
|---|---|
| [video_observer_offline060/](../video_observer_offline060/) | 稳定离线插件源码、配置模板和指南 |
| [python/](../video_observer_offline060/python/) · [vendor/](../video_observer_offline060/vendor/) | 视频索引、解码和随插件交付的算法 |

## 项目状态与开发

- 候选版源码：[video_observer_offline060/](../video_observer_offline060/)。
- 集成研究：参见 BM02 版本锁 与 [集成发布状态](../RELEASE_READINESS.md)，研究快照不等同于正式发布。
- 当前重点：工程可靠性、高效证据获取及可复现的跨模型评测。
- 历史实验与失败：归档索引。

请通过 Issues 报告安装或可复现的证据问题，注明版本、宿主、平台和脱敏复现步骤，不要公开私有视频帧或凭据。

## 测试、引用与参考

安装、原图交付、历史回归及研究复跑的检查方法见 Archive 测试与复现。引用插件时注明所用 Release 及其证据归档，源码采用 [Apache 2.0](../LICENSE)。

### 公开 QA 试测的传输和资源核验

使用 DeepSeek 官方 deepseek-flash 实测时，部分多帧内联请求出现 401。相同环境的小请求可以通过认证，大小不同的请求得到不同响应，具体限制位置尚未确认。评测驱动新增可选 Files API 传输，保留原始 PNG、证据 ID 和 PTS，将上传、提交后获得响应、历史重放、删除分开统计。外部存储仅用于该题，设置一小时过期。不同传输方式的时间和首次失败消耗须单列。试测用题已作为开发样本，不能作为未见留出集报告。

部分云内核没有 /proc 下的线程 children 文件，先前短样例只验证了 PSS 非零，可能漏掉所有解码子进程。现在按进程 stat 的 PPid 递归收集后代，以独立进程分配 32 MiB 的测试核对 RSS/PSS 增量。修正不追溯覆盖漏采的早期实测数据。

MLVU 开发试测的首题在证据查询中超时。进程组清理后，驱动只回收到部分 CPU 时间。为避免将这类失败误计为低开销，增加运行中的 CPU 累计采样和未回收子进程回归。超时应与正常完成分开分析。
