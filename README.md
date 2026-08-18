# Light TTS Studio

一个轻量的 Gradio 在线文字转语音工具：输入中文或英文文本，一键生成 MP3、中文字幕 SRT、英文字幕 SRT、原文 SRT，并打包为 ZIP。

## 特性

- CPU 即可运行，不需要 GPU
- Edge TTS 直接输出 MP3
- SentenceBoundary 生成同步 SRT 时间轴
- 中文 / 英文常用男女音色
- 标准、温柔、活力、沉稳、新闻播报、故事讲述、快速解说等轻量预设
- 自定义语速、音调、音量
- 自动判断中英文原文
- 可选中英字幕互译
- 一键下载完整 ZIP
- 自动清理历史输出（默认保留 24 小时）
- Windows / macOS / Linux / Docker 可运行

> 注意：Edge TTS 与默认翻译方案均需要网络。服务器计算本身只需 CPU。

## 1. 本地运行

推荐 Python 3.10 / 3.11 / 3.12。

### macOS / Linux

```bash
cd light_tts_tool
bash start.sh
```

或者手动：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python app.py
```

浏览器打开：

```text
http://127.0.0.1:7860
```

局域网访问：

```text
http://你的电脑IP:7860
```

### Windows

双击 `start.bat`，或者：

```bat
py -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python app.py
```

## 2. Docker 运行

```bash
docker compose up -d --build
```

访问：

```text
http://127.0.0.1:7860
```

停止：

```bash
docker compose down
```

## 3. 输出文件

每次生成会创建：

```text
outputs/20260818_095000_xxxxxx/
├── speech.mp3
├── subtitle_zh.srt
├── subtitle_en.srt
├── subtitle_original.srt
├── metadata.json
└── tts_package.zip
```

`tts_package.zip` 内含 MP3、三份字幕和生成参数 metadata。

## 4. 环境变量

可以在启动前设置：

| 变量 | 默认值 | 说明 |
|---|---:|---|
| `TTS_HOST` | `0.0.0.0` | Gradio 监听地址 |
| `TTS_PORT` | `7860` | 服务端口 |
| `TTS_SHARE` | `false` | 是否启用 Gradio share |
| `OUTPUT_RETENTION_HOURS` | `24` | 输出保留小时数，<=0 表示不自动清理 |
| `EDGE_TTS_PROXY` | 空 | Edge TTS HTTP/SOCKS 代理地址（如你的网络环境需要） |

示例：

```bash
TTS_PORT=8080 OUTPUT_RETENTION_HOURS=12 python app.py
```

## 5. 字幕说明

- TTS 使用 `SentenceBoundary` 元数据生成时间轴。
- 中文原文：中文字幕使用原句，英文字幕使用翻译结果。
- 英文原文：英文字幕使用原句，中文字幕使用翻译结果。
- 若关闭“自动生成中英双语字幕”，两份字幕都会保留原文时间轴与文字。
- 翻译服务不可用时，MP3 和原文字幕仍可正常导出。

## 6. 风格说明

“温柔 / 活力 / 沉稳 / 新闻播报”等预设是 `rate + pitch + volume` 的组合，不是真正的情感控制模型。若后续需要声音克隆、真实情绪、角色声音，可把 TTS 后端升级为 CosyVoice / Qwen-TTS 一类模型。

## 7. 测试

无需安装项目依赖即可运行纯工具函数测试：

```bash
python -m unittest discover -s tests -v
```

也可以检查语法：

```bash
python -m py_compile app.py
```

## 8. 生产部署建议

如果直接暴露到公网，建议在 Gradio 前面放 Nginx / Caddy，并增加 HTTPS、访问认证和请求大小限制。多人同时使用时可根据 CPU / 网络情况调整：

```python
demo.queue(default_concurrency_limit=2)
```

Edge TTS 的主要等待时间来自在线 TTS 服务，而不是本机 CPU 推理。
