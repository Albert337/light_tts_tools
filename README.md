# Light TTS Studio

> **v1.4.0：新增中文多音字/专名发音纠正层。** 保留 Edge-TTS 的轻量和高质量，同时将“字幕原文”和“TTS 内部朗读文本”彻底分离。内置保守纠音词典，并支持用户按任务添加自定义同音替换规则。

一个轻量的 Gradio 文字转语音工具：手动输入或导入 TXT / Markdown，一键生成 MP3，并在完整 ZIP 中附带中文、英文和原文 SRT。

## 1. 核心特点

- CPU 即可运行，不需要 GPU
- Edge-TTS：无需 Azure Speech API Key
- 手动文本输入
- 导入 `.txt / .text / .md / .markdown / .log`
- UTF-8 / UTF-8 BOM / GB18030 / GBK / Big5 自动解码
- Markdown 自动清理为适合朗读的纯文本
- 中文多音字/人名/地名发音纠正层
- 内置保守纠音词典 + 每次任务自定义词典
- 原文、字幕、翻译永远保持不变；纠音只作用于音频
- 多种中英文男女音色
- 标准 / 温柔 / 活力 / 沉稳 / 新闻播报 / 故事讲述 / 快速解说
- 自定义语速、音调、音量
- MP3 在线试听与单独下载
- 完整 ZIP：MP3 + 中文 SRT + English SRT + 原文 SRT + metadata
- 翻译引擎：自动 / 免 Key 在线 / Argos 离线
- Windows / macOS / Linux / Docker

## 2. 中文多音字为什么需要额外处理？

Edge-TTS 的上下文判断对普通中文已经较好，但它不开放任意 `<phoneme>` SSML，因此无法像专业语音 API 一样直接强制指定：

```text
行长 = háng zhǎng
六安 = lù ān
乐清 = yuè qīng
```

v1.4.0 使用一个轻量工程方案：

```text
原文
 ├─> 字幕 / 翻译 / 导出：保持原文
 │
 └─> 发音纠正层
       ↓
     TTS 内部文本
       ↓
     Edge-TTS
       ↓
      MP3
```

例如：

```text
原文：六安的银行行长来到长安。

TTS 内部文本：
陆安的银行航长来到常安。

字幕仍然是：
六安的银行行长来到长安。
```

这些替换词只用于“让 Edge-TTS 发出目标读音”，不会出现在 SRT 或导入文本里。

## 3. 三种发音纠正模式

高级设置中可以选择：

### 自动增强 · 内置 + 自定义

默认模式。先加载少量高置信度内置规则，再叠加用户自定义规则。

当前内置示例包括：

```text
银行行长 -> 银行航长
央行行长 -> 央行航长
分行行长 -> 分行航长
六安     -> 陆安
蚌埠     -> 蹦步
乐清     -> 越清
尉迟     -> 玉迟
单于     -> 蝉于
长安     -> 常安
秘鲁     -> 必鲁
番禺     -> 攀于
台州     -> 胎州
```

内置词典刻意保持保守，不会试图把所有多音字全部替换。

### 仅自定义替换

不使用内置词典，只使用你当前填写的规则。

### 关闭发音纠正

文本原样送入 Edge-TTS。

## 4. 自定义发音替换

高级设置中，每行写一条：

```text
原词=朗读替代词
```

例如：

```text
银行行长=银行航长
六安=陆安
柏林=伯林
```

也支持：

```text
银行行长=>银行航长
```

建议规则：

1. 替代词尽量与目标读音完全同音、同声调；
2. 尽量使用长度相近的汉字词；
3. 不建议直接填写拼音，因为 Edge-TTS 可能把拉丁字母拼音按英文处理；
4. 对人名、公司名、产品名，优先写完整词，而不是单独替换一个汉字；
5. 用户自定义规则优先级高于内置规则。

程序采用“最长词优先 + 单次替换”，避免：

```text
银行行长
```

被先匹配成更短的：

```text
行长
```

## 5. 发音纠正不会污染字幕

Edge-TTS 返回的 SentenceBoundary 里会带回内部朗读文本。v1.4.0 会在生成 SRT 前把已经应用的发音别名恢复成原始词，因此：

```text
MP3：读正确发音
SRT：保持原文
翻译：保持基于原文
TXT/MD：保持原文
```

`metadata.json` 中会额外记录：

```text
pronunciation_mode
pronunciation_correction_hits
pronunciation_corrections
tts_text_differs_from_original
```

方便排查某次生成到底触发了哪些规则。

## 6. 最快启动

推荐 Python 3.10 / 3.11 / 3.12。

### macOS / Linux

```bash
cd light_tts_tool_v1.4.0
bash start.sh
```

### Windows

双击：

```text
start.bat
```

或者手动：

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

打开：

```text
http://127.0.0.1:7860
```

## 7. 字幕翻译：到底需不需要 API Key？

不需要。

- TTS 使用 Edge 在线朗读服务，不要求 Azure Speech Key；
- 默认字幕翻译也不使用 Google Cloud Translation API Key；
- `自动` 翻译模式优先使用已安装的 Argos 本地模型，没有模型时再尝试免 Key 在线翻译；
- 如果希望字幕翻译完全不依赖网络，可安装 Argos 中英模型。

Edge-TTS 本身仍需要网络。

## 8. 推荐：安装离线字幕翻译

```bash
pip install -r requirements-offline-translate.txt
python setup_offline_translation.py
```

然后重启：

```bash
python app.py
```

高级设置保持：

```text
自动 · 本地优先 / 免 Key
```

## 9. 文件导入

在朗读文本下面点击 `导入 TXT / MD`。Markdown 会自动清理常见语法后进入文本框，仍可以继续手动编辑。

默认限制：

```text
MAX_UPLOAD_MB=5
MAX_TEXT_CHARS=100000
```

## 10. 输出

```text
outputs/20260818_xxxxxx_xxxxxx/
├── speech.mp3
├── subtitle_zh.srt
├── subtitle_en.srt
├── subtitle_original.srt
├── metadata.json
└── tts_package.zip
```

网页只展示：试听、MP3 下载、完整 ZIP、生成状态；SRT 不单独占页面空间。

## 11. 代理设置

```bash
EDGE_TTS_PROXY=http://127.0.0.1:7890
TRANSLATE_PROXY=http://127.0.0.1:7890
python app.py
```

## 12. Docker

```bash
docker compose up -d --build
```

## 13. 环境变量

| 变量 | 默认 | 说明 |
|---|---:|---|
| `TTS_HOST` | `0.0.0.0` | 监听地址 |
| `TTS_PORT` | `7860` | 端口 |
| `OUTPUT_RETENTION_HOURS` | `24` | 输出保留时间 |
| `MAX_UPLOAD_MB` | `5` | 文件上传上限 |
| `MAX_TEXT_CHARS` | `100000` | 单次文本字符上限 |
| `TRANSLATE_BACKEND` | `auto` | `auto / web / argos` |
| `TRANSLATE_WORKERS` | `4` | 在线翻译并发线程 |
| `TRANSLATE_CONNECT_TIMEOUT` | `1.5` | 在线翻译连接超时 |
| `TRANSLATE_READ_TIMEOUT` | `3.5` | 在线翻译读取超时 |
| `TRANSLATE_TOTAL_TIMEOUT` | `6` | 整个字幕翻译阶段最大等待 |
| `GRADIO_CONCURRENCY` | `4` | 多用户任务并发 |
| `EDGE_TTS_PROXY` | 空 | TTS 代理 |
| `TRANSLATE_PROXY` | 空 | 在线翻译代理 |

## 14. 如果未来替换成完全离线 TTS

推荐顺序：

```text
MeloTTS
  ↓
优先作为轻量中文 CPU 离线后端

Piper
  ↓
更偏 ONNX / 极轻量边缘部署

CosyVoice
  ↓
需要更强中文发音、情感和拼音级控制时再使用
```

当前 v1.4.0 仍默认 Edge-TTS，原因是部署最轻、音色丰富、当前产品体验最简单。

## 15. 测试

```bash
python -m py_compile app.py
python -m py_compile setup_offline_translation.py
python -m unittest discover -s tests -v
```

当前纯函数测试覆盖：

- 文本解码
- Markdown 清洗
- 中英文检测
- 字幕预切句
- 翻译对齐
- 自定义发音规则解析
- 最长词优先纠音
- TTS 别名恢复到原字幕


## v1.6: Edge-TTS / MeloTTS 后端切换

默认仍使用 Edge-TTS，原有功能和参数保持不变。页面新增 `TTS 后端` 下拉框：

- `Edge-TTS · 在线免 Key`：原有默认路径，音色多、启动轻。
- `MeloTTS · 本地 CPU`：本地模型推理，不依赖 Edge 网络；中文模型支持中英混读。

MeloTTS 是可选依赖，不放进基础 `requirements.txt`，避免把默认安装变重。首次使用前执行：

```bash
pip install -r requirements-melotts.txt
python setup_melotts.py
```

然后重新运行：

```bash
python app.py
```

页面选择 `MeloTTS · 本地 CPU` 后，音色列表会自动切换到 MeloTTS 的中文/英文 speaker。

### MeloTTS 与现有参数的关系

- `朗读风格/额外语速`：映射为 MeloTTS `speed`。
- `音调/音量`：MeloTTS 官方 Python API 当前没有与 Edge-TTS 对应的直接参数，因此本地后端暂不应用这两个值；Edge-TTS 下仍保持原行为。
- `中文发音纠正`：MeloTTS 使用自己的中文 G2P，不再套用 Edge-TTS 的“同音锚点”自动替换；用户显式填写的自定义发音替换仍会生效。
- `SRT`：Edge-TTS 使用 SentenceBoundary；MeloTTS 不提供同类边界，因此按最终音频时长和句子长度生成句级近似时间轴。

### 首次使用为什么可能慢

MeloTTS 第一次加载时需要加载/下载模型。`setup_melotts.py` 会提前 warm-up 中文模型；应用运行后模型会常驻进程内存，后续请求直接复用。相同文本/后端/音色/参数也会继续命中 v1.5 已有的音频缓存。

## Windows 启动与 pip SSL 错误（v1.6.1）

新版 `start.bat` 不会每次启动都联网安装依赖。它会先检测 `.venv` 中的模块；依赖完整时直接启动 `app.py`。

首次安装若出现 `SSLEOFError`，脚本会先尝试官方 PyPI，再自动尝试备用 HTTPS 镜像，并在失败时保留窗口。也可以手动指定镜像：

```bat
set PIP_PRIMARY_INDEX=https://mirrors.aliyun.com/pypi/simple/
start.bat
```

如果浏览器能联网但 pip 不能，而你本机使用 HTTP 代理，可在同一个 CMD 中设置：

```bat
set HTTPS_PROXY=http://127.0.0.1:7890
set HTTP_PROXY=http://127.0.0.1:7890
start.bat
```

不建议通过 `--trusted-host` 或关闭证书验证来规避 TLS 错误。

Windows 还提供：

- `install_deps.bat`：只安装/修复基础依赖。
- `start_no_install.bat`：完全不调用 pip，只启动已经安装好的环境。
- `install_melotts.bat`：单独安装可选 MeloTTS 后端；失败时窗口不会自动关闭。
