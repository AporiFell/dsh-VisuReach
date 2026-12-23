# VisuReach

**[English](README.md)** · [配置与排错](video_observer_offline060/docs/SETUP_zh.md) · [下载与语音识别](video_observer_offline060/docs/MEDIA_zh.md) · [MCP](video_observer_offline060/docs/MCP_zh.md) · [工具索引](video_observer_offline060/docs/TOOLS.md) · [架构与评测](https://github.com/AporiFell/VisuReach/blob/main/docs/RESEARCH_zh.md)

[npm](https://www.npmjs.com/package/dsh-visureach) · [GitHub Releases](https://github.com/AporiFell/VisuReach/releases) · [EvidenWeft](https://github.com/AporiFell/EvidenWeft/tree/323df669bb806984e18c25b3a75756504d646491) · [PrediLoom](https://github.com/AporiFell/PrediLoom/tree/9e212088c930bce2e02d24ef74dbc337ab0a0726) · [完整评测报告](https://github.com/AporiFell/EvidenWeft-Archive/blob/e78cdabf09af45101ff4cc1f4b5b4337db8edf12/bm02/benchmark/BENCHMARK.md) · [反馈问题](https://github.com/AporiFell/VisuReach/issues) · [Apache 2.0](LICENSE)

<img align="right" src="video_observer_offline060/icon.svg" width="88" alt="VisuReach" />

**VisuReach 让 AI 在视频中定位事件，回看原始画面，并把判断关联到可复查的时间点。** 它可以作为 DeepSeek Harness（DSH）插件运行，也可以通过模型上下文协议（MCP）接入其他客户端。

视频较长时，模型可以先检索变化集中的时段，再调取所需画面。细节不清或事件持续时间很短时，模型可以缩小时间范围，重新从原视频取帧。回答中的画面、字幕和语音转写各自保留来源，便于判断一条结论依据的是什么。

[批量运行 DeepSeek 视频选择题评测](benchmark/SUITE_zh.md) · 支持 LongVideoBench、Video-MME、MLVU Dev、逐题资源记录和 Pareto 比较。

## 版本与安装来源

**[0.7.0-rc.6 更新说明](docs/releases/0.7.0-rc.6.md)** · [QCSF-6 研究入口](research/visureach-system-evolution/aks-l-qcsf6/README.md)

GitHub 仓库已更名为 **VisuReach**。DSH 和 npm 继续使用包名 `dsh-visureach`。需要 rc.6 时请使用 GitHub 预发布包或本仓库源码。QCSF-6 作为独立研究入口提供，当前为部分验收。

| 获取方式 | 版本 | 功能与依赖 |
| --- | --- | --- |
| DSH 输入 npm 包名 `dsh-visureach` | 跟随 `latest` 标签 | 0.7 系列候选版，默认使用外部 EvidenWeft 引擎 |
| DSH 输入 GitHub 仓库地址 | `main` 分支，0.7.0-rc.6 | 默认配置外部 EvidenWeft，设 `ic01: false` 可用内置引擎 |
| GitHub Release 压缩包 | 取决于所选标签 | 固定版本，适合离线分发和回退。0.7.0-rc.4 已支持视频链接和自动转写 |

0.7.0-rc.3 仅支持本地视频。**从 rc.4 起**，插件可以下载视频，并在指定时段没有可用字幕时自动转写音轨。**rc.5** 保留这些功能，更新了图标和文档。`rc` 表示候选版。npm 的 `latest` 是默认安装标签，GitHub 的 `checkpoint` 是研究快照，两者独立编号。

## 在 DSH 中安装

1. 打开 DSH，进入 **插件 → 添加插件**。
2. 输入包名 `dsh-visureach`（或填入仓库地址 `https://github.com/AporiFell/VisuReach`），点击 **安装**。
3. 安装完成后点击 **立即启用**。

安装后请在运行 DSH 的电脑上配置依赖，保存后重新加载插件。切换版本时，先停用旧副本，避免同名工具重复注册。

## 视频分析如何工作

### 定位时间与画面

打开视频时，插件识别文件内容和源视频的时间信息。0.7 集成版默认先建立帧与时间的对应关系，模型需要检索时再进行视觉分析。插件可以根据局部变化、画面结构、视角和时间分布筛选值得检查的画面。

检索范围以秒表示。精确定位使用源视频的显示时间戳（PTS），其单位由视频的时间基准决定。帧率变化时，插件仍能依据原始时间戳回到对应画面。

### 调取原图与复核细节

初步检索只返回时间、帧标识和变化线索。模型记录观察目标后，可以请求原始分辨率的画面、放大局部，或在指定区间增加取帧密度。即使某一帧没有进入候选目录，模型仍可直接从原片读取。

插件分别记录扫描范围、候选画面和实际交付的原图。两个已查看时间点之间仍可能有未观察到的动作。对短暂事件的判断取决于实际取到的画面。

### 字幕、语音与画面文字

| 信息来源 | 读取方式 | 适用范围 |
| --- | --- | --- |
| 内嵌字幕 | 读取第一条字幕轨中的可解码文本 | 按时间或关键词检索台词 |
| 语音转写 | 本机 Whisper 处理第一条音轨 | 获取对白和估计时间，结果受语言、噪声和模型影响 |
| 画面文字 | 查看原图，或使用光学字符识别（OCR） | 识别直接出现在画面中的文字，包括硬字幕 |

自动模式优先读取所选时段的字幕。字幕只覆盖部分对白时，可以指定直接转写音轨。语音识别提供文字记录，无法据此确认画面中的人物身份或动作。

### 记录与验证

原图记录包含源视频标识、时间戳和图像校验值。裁切图保留对应原图及裁切区域。重新验证时，插件从原视频解码并比对图像。校验结果能说明引用的画面是否一致，画面所表达的含义仍需结合上下文判断。

## 运行环境

| 组件 | 用途 |
| --- | --- |
| 支持图片输入的模型 | 接收和分析原图。只支持文字的模型无法完成画面核对 |
| Python 与 NumPy、OpenCV、Pillow | 在本机建立索引和处理图像，建议使用 Python 3.12 或更新版本 |
| FFmpeg 与 FFprobe | 解码视频并读取音轨、字幕和时间信息，请使用同一发行包中的两个程序 |
| EvidenWeft | 0.7 集成版的视频分析引擎。将 `evidenweftPath` 指向包含 `evidenweft_runtime` 和 `p1` 的目录 |
| PrediLoom | 可选的结构化需求检索模块。普通视频观察无需安装 |
| Node.js 24 | 独立运行 MCP 服务所需，DSH 插件使用宿主运行环境 |

### 下载与本地转写

下载功能调用本机安装的 `yt-dlp`，只处理有权访问和保存的视频。默认匿名下载。需要登录时，由用户在本机配置 Cookie 文件，并按次授权。分辨率和可用字幕取决于网站提供的资源与账号权限。

本地转写需要支持 `whisper` 滤镜的 FFmpeg 和兼容的 GGML 模型。模型文件、下载工具及登录信息均由用户自行管理。只读内嵌字幕无需语音模型。

## 数据与隐私

索引、解码和语音识别在本机完成。读取网络视频时会访问对应网站。使用云端模型时，提交给模型的画面和文字可能离开本机。缓存目录可能包含原图、下载文件和观察记录，请按源视频的敏感程度管理。

独立 MCP 服务仅允许打开授权目录内的文件。网络下载默认关闭，启用后仍需指定授权范围内的下载目录。

## 评测与适用范围

BM02 Preview 02 使用 CP04 研究版本，在 4 个视频来源、7 项任务上比较了 3 套系统，共完成 63 次观察。VisuReach 的 21 次观察都覆盖了评测要求的事实，其中 19 次同时满足未观察到工具错误的条件。

这组结果描述固定任务下的研究系统。视频样本有限，模型、硬件和工具版本也会影响结果。日常安装的插件版本没有由此获得通用准确率保证。
