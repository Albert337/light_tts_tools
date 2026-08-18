# Light TTS Studio v1.5.0

轻量文字转语音 Web 工具：**手动输入 / TXT / Markdown → MP3 + 中文字幕 / English SRT + ZIP**。

v1.5.0 重点解决两个问题：

1. **生成速度**：MP3 与字幕翻译解耦，先返回音频；翻译改成批量请求并设置极短等待窗口；重复内容使用本地音频缓存。
2. **中文多音字**：不再依赖 v1.4 的手写短语纠音表。默认使用 `pypinyin + CC-CEDICT` 做上下文拼音判断，仅当语境选择“非默认读音”时，才把该多音字映射成“同音、单音字锚点”，只修改送给 TTS 的内部文本，字幕始终保留原文。可选 `g2pW` 上下文模型进一步提高多音字判别能力。

> Edge-TTS 仍是默认 TTS 后端：音色多、部署轻、无需 API Key，但它是在线服务。v1.5 的“智能纠音”属于 TTS 前处理，不改变 Edge-TTS 本身的服务限制。

## 1. 功能

- Gradio 双栏居中 UI
- 中文 / 英文文本手动输入
- `.txt / .md / .markdown / .log` 文件导入
- Markdown 常见标记自动清理
- Edge-TTS MP3 生成与在线试听
- 多音色、预设风格、语速 / 音调 / 音量
- 中文 / English / 原文 SRT
- 一键 ZIP：MP3 + 3 份 SRT + metadata.json
- 字幕翻译：Argos 本地优先 / 免 Key 在线兜底 / 可关闭
- **两阶段输出：MP3 先就绪，ZIP 后补齐**
- **批量字幕翻译：避免一句一个 HTTP 请求**
- **音频磁盘缓存：相同文本 + 音色 + 参数可快速复用**
- **中文多音字自动上下文纠音，不依赖手工短语库**
- 可选 `g2pW` 模型级多音字消歧
- 自定义发音替换仅作为最后兜底

## 2. 快速运行

推荐 Python 3.10 / 3.11。

### Windows

解压后双击：

```text
start.bat
```

### macOS / Linux

```bash
bash start.sh
```

### 手动运行

```bash
python -m venv .venv

# macOS / Linux
source .venv/bin/activate

# Windows PowerShell
# .venv\Scripts\Activate.ps1

pip install -r requirements.txt
python app.py
```

浏览器打开：

```text
http://127.0.0.1:7860
```

## 3. v1.5 为什么更快

v1.4 的用户等待路径容易变成：

```text
发音预处理 → Edge-TTS → 等字幕翻译 → 生成 SRT → ZIP → 页面返回
```

v1.5 改成：

```text
发音预处理
    ↓
Edge-TTS 首包优先
    ├─────────────→ MP3 完成 → 第一时间回到页面，可试听/下载
    │
    └─ 首个音频包到达后才启动字幕翻译
                       ↓
                 批量翻译 / 极短等待
                       ↓
                     ZIP
```

关键优化：

- 翻译不再阻塞 MP3 的第一结果。
- Edge-TTS 建连时不同时抢占翻译网络请求；收到第一段音频后才启动翻译。
- 多个字幕句子合并成批次翻译，减少网络往返。
- 默认翻译总超时 3 秒，MP3 完成后只再等待 0.9 秒。
- Argos 模型对象缓存，并序列化 CPU 推理，避免多个 Worker 同时抢 CPU。
- ZIP 使用 `ZIP_STORED`：MP3 本身已经压缩，不再浪费 CPU 做二次压缩。
- 相同 TTS 输入、音色、rate/pitch/volume 使用磁盘缓存。

### 速度相关环境变量

```bash
ENABLE_AUDIO_CACHE=true
AUDIO_CACHE_MAX_FILES=256
TRANSLATE_CONNECT_TIMEOUT=1.0
TRANSLATE_READ_TIMEOUT=2.5
TRANSLATE_TOTAL_TIMEOUT=3.0
TRANSLATE_GRACE_AFTER_TTS=0.9
TRANSLATE_BATCH_MAX_CHARS=3200
TRANSLATE_WORKERS=2
GRADIO_CONCURRENCY=4
```

如果你**只要最快 MP3**，页面取消勾选“完整 ZIP 中生成中英双语字幕”，翻译链路完全不执行。

## 4. v1.5 多音字方案

### 4.1 为什么不再维护大词典

v1.4 类似：

```text
银行行长=银行航长
六安=陆安
长安=常安
```

这种做法可控，但覆盖面取决于你提前写了多少规则。

v1.5 默认改成：

```text
原始中文
   ↓
pypinyin + 扩展短语数据判断上下文拼音
   ↓
只关注“本身存在多个读音”的汉字
   ↓
按当前语境确定目标拼音，例如 行 → hang2
   ↓
若目标读音就是默认读音：保留原字
若目标是非默认读音：自动从完整汉字拼音库寻找同音且单音的汉字锚点
   ↓
只改 TTS 内部文本
```

例如原文：

```text
银行行长今天出行。
```

如果上下文 G2P 判定“银行”的“行”为非默认读音 `hang2`，程序才用单音同音字锚点强制该读音；像“行走”这种已经是默认读音的场景保持原字，让 Edge-TTS 获得更自然的词义与韵律上下文。用户字幕仍然是原始句子。

这意味着不需要提前准备“银行行长”“出行”等大量业务短语。

### 4.2 三种模式

高级设置 → 中文发音纠正：

- `自动纠音 · 轻量上下文（推荐）`：pypinyin + CC-CEDICT，速度快，CPU 开销小。
- `智能 G2P · g2pW（可选模型）`：BERT/ONNX 上下文多音字模型，准确性潜力更高，但首次加载与 CPU 占用更大。
- `仅自定义替换`：只用你自己定义的少量专名规则。
- `关闭发音纠正`：完全交给 Edge-TTS 原生判断，速度路径最短。

### 4.3 自定义规则仍然保留

只建议用于：特殊人名、企业名、内部产品名等模型无法知道的专名。

```text
原词=朗读替代词
```

它不再是主纠音机制。

## 5. 可选：启用 g2pW 智能上下文消歧

默认安装不带模型，避免把轻量工具膨胀成几百 MB / GB。

先安装可选依赖：

```bash
pip install -r requirements-smart-pronunciation.txt
```

准备：

- `G2PWModel-v2-onnx`
- `bert-base-chinese`

然后配置绝对路径：

```bash
export G2PW_MODEL_DIR=/absolute/path/to/G2PWModel-v2-onnx
export G2PW_BERT_DIR=/absolute/path/to/bert-base-chinese
python app.py
```

Windows PowerShell：

```powershell
$env:G2PW_MODEL_DIR="D:\models\G2PWModel-v2-onnx"
$env:G2PW_BERT_DIR="D:\models\bert-base-chinese"
python app.py
```

页面选择：

```text
智能 G2P · g2pW（可选模型）
```

未安装/未配置时会自动回退到轻量 pypinyin 模式，不影响主功能。

## 6. 字幕翻译

高级设置提供：

- 自动：Argos 本地模型优先，否则免 Key 在线翻译
- 免 Key 在线
- Argos 离线

如果需要稳定、完全离线的字幕翻译：

```bash
pip install -r requirements-offline-translate.txt
python setup_offline_translation.py
```

注意：Argos 本地翻译和 g2pW 智能纠音都是 CPU 模型。低核 CPU 上不要盲目增加并发，否则会互相抢占 CPU。

## 7. 输出结构

一次任务目录：

```text
outputs/20260818_xxxxxx_xxxxxx/
├── speech.mp3
├── subtitle_original.srt
├── subtitle_zh.srt
├── subtitle_en.srt
├── metadata.json
└── tts_package.zip
```

`metadata.json` 会记录：

- TTS 音色与参数
- 是否命中音频缓存
- 发音纠正模式 / provider / 命中位置
- 翻译 provider / 是否超时
- TTS、翻译、打包耗时

## 8. Docker

```bash
docker compose up -d --build
```

访问：

```text
http://127.0.0.1:7860
```

默认 Docker 只包含轻量 pypinyin 纠音。g2pW 需要额外模型挂载；建议先在宿主机验证后再容器化。

## 9. 性能诊断

页面生成状态会直接显示：

```text
音频就绪  2.80s
翻译      0.72s
打包      0.01s
```

判断方法：

- `音频就绪` 很慢：主要是 Edge-TTS 网络/代理/服务链路，增加 Python 线程不会明显改善单条短文本。
- `翻译` 很慢：关闭双语字幕、安装 Argos，或调整翻译网络。
- 第二次完全相同输入明显更快：说明音频缓存生效。
- g2pW 模式首次调用慢、之后变快：通常是模型初始化成本。

## 10. 仍然存在的边界

1. Edge-TTS 是在线服务，不是本地模型。
2. Edge-TTS 不提供任意 phoneme/SSML 注入，因此当前“同音锚点”属于工程化兼容层，而不是原生 phoneme 控制。
3. pypinyin 的轻量模式依然可能在罕见人名、地名、古文中判断错误；这类场景推荐 g2pW 或少量自定义专名规则。
4. 如果后续要完全离线，可增加 MeloTTS 后端；其官方项目支持中文/中英混读，并说明 CPU 可实时推理。

## 11. 测试

```bash
python -m py_compile app.py
python -m unittest discover -s tests -v
```

当前包内包含 13 个基础单元测试，覆盖文本解析、Markdown、字幕分句、批量翻译 marker、自定义纠音、异步生成器结构等。

## 12. 项目文件

```text
light_tts_tool_v1.5.0/
├── app.py
├── requirements.txt
├── requirements-smart-pronunciation.txt
├── requirements-offline-translate.txt
├── setup_offline_translation.py
├── pronunciation_rules.example.txt
├── README.md
├── CHANGELOG.md
├── Dockerfile
├── docker-compose.yml
├── start.sh
├── start.bat
├── .env.example
├── tests/
└── outputs/
```
