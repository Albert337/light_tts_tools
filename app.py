from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import time
import uuid
import zipfile
from pathlib import Path
from typing import Iterable

import edge_tts
import gradio as gr
from deep_translator import GoogleTranslator


APP_NAME = "Light TTS Studio"
BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

HOST = os.getenv("TTS_HOST", "0.0.0.0")
PORT = int(os.getenv("TTS_PORT", "7860"))
SHARE = os.getenv("TTS_SHARE", "false").lower() in {"1", "true", "yes", "on"}
RETENTION_HOURS = int(os.getenv("OUTPUT_RETENTION_HOURS", "24"))
EDGE_TTS_PROXY = os.getenv("EDGE_TTS_PROXY") or None

VOICE_CHOICES = [
    ("中文 · 晓晓 · 女声", "zh-CN-XiaoxiaoNeural"),
    ("中文 · 晓伊 · 女声", "zh-CN-XiaoyiNeural"),
    ("中文 · 云希 · 男声", "zh-CN-YunxiNeural"),
    ("中文 · 云扬 · 男声", "zh-CN-YunyangNeural"),
    ("English · Jenny · Female", "en-US-JennyNeural"),
    ("English · Aria · Female", "en-US-AriaNeural"),
    ("English · Guy · Male", "en-US-GuyNeural"),
    ("English · Davis · Male", "en-US-DavisNeural"),
]

STYLE_PRESETS = {
    "标准": {"rate": 0, "pitch": 0, "volume": 0},
    "温柔": {"rate": -8, "pitch": 4, "volume": -2},
    "活力": {"rate": 12, "pitch": 8, "volume": 3},
    "沉稳": {"rate": -12, "pitch": -8, "volume": 2},
    "新闻播报": {"rate": 3, "pitch": -3, "volume": 5},
    "故事讲述": {"rate": -8, "pitch": -2, "volume": 1},
    "快速解说": {"rate": 20, "pitch": 2, "volume": 3},
}


def clamp(value: int, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, int(value)))


def percent(value: int) -> str:
    value = int(value)
    return f"{value:+d}%"


def pitch_hz(value: int) -> str:
    value = int(value)
    return f"{value:+d}Hz"


def srt_timestamp(seconds: float) -> str:
    milliseconds = max(0, int(round(seconds * 1000)))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    secs, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{milliseconds:03}"


def write_srt(cues: list[dict], path: Path) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for index, cue in enumerate(cues, start=1):
            handle.write(
                f"{index}\n"
                f"{srt_timestamp(cue['start'])} --> {srt_timestamp(cue['end'])}\n"
                f"{cue['text'].strip()}\n\n"
            )


def detect_primary_language(text: str) -> str:
    cjk = len(re.findall(r"[\u3400-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    if cjk == 0:
        return "en"
    if latin == 0:
        return "zh"
    return "zh" if cjk >= latin * 0.35 else "en"


def clean_old_outputs(retention_hours: int = RETENTION_HOURS) -> None:
    if retention_hours <= 0:
        return
    cutoff = time.time() - retention_hours * 3600
    for child in OUTPUT_DIR.iterdir():
        try:
            if child.is_dir() and child.stat().st_mtime < cutoff:
                shutil.rmtree(child, ignore_errors=True)
        except OSError:
            pass


def _translate_batch_sync(texts: list[str], target: str) -> list[str]:
    if not texts:
        return []

    translator = GoogleTranslator(source="auto", target=target)
    try:
        translated = translator.translate_batch(texts)
        if isinstance(translated, list) and len(translated) == len(texts):
            return [str(item) if item else src for item, src in zip(translated, texts)]
    except Exception:
        pass

    results: list[str] = []
    for text in texts:
        try:
            value = translator.translate(text)
            results.append(value or text)
        except Exception:
            results.append(text)
    return results


async def translate_batch(texts: list[str], target: str) -> list[str]:
    return await asyncio.to_thread(_translate_batch_sync, texts, target)


def create_zip(files: Iterable[Path], destination: Path) -> None:
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for file_path in files:
            archive.write(file_path, arcname=file_path.name)


async def synthesize(
    text: str,
    voice: str,
    style: str,
    custom_rate: int,
    custom_pitch: int,
    custom_volume: int,
    source_language: str,
    make_translation: bool,
):
    text = (text or "").strip()
    if not text:
        raise gr.Error("请输入需要朗读的文本。")
    if len(text) > 100_000:
        raise gr.Error("单次文本建议不超过 100,000 字符，请拆分后生成。")

    clean_old_outputs()

    job_id = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
    job_dir = OUTPUT_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    mp3_path = job_dir / "speech.mp3"
    original_srt_path = job_dir / "subtitle_original.srt"
    zh_srt_path = job_dir / "subtitle_zh.srt"
    en_srt_path = job_dir / "subtitle_en.srt"
    meta_path = job_dir / "metadata.json"
    zip_path = job_dir / "tts_package.zip"

    preset = STYLE_PRESETS.get(style, STYLE_PRESETS["标准"])
    rate_value = clamp(preset["rate"] + int(custom_rate), -50, 100)
    pitch_value = clamp(preset["pitch"] + int(custom_pitch), -50, 50)
    volume_value = clamp(preset["volume"] + int(custom_volume), -50, 50)

    rate = percent(rate_value)
    pitch = pitch_hz(pitch_value)
    volume = percent(volume_value)

    communicate = edge_tts.Communicate(
        text=text,
        voice=voice,
        rate=rate,
        pitch=pitch,
        volume=volume,
        boundary="SentenceBoundary",
        proxy=EDGE_TTS_PROXY,
    )

    cues: list[dict] = []
    with mp3_path.open("wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] == "SentenceBoundary":
                start = chunk["offset"] / 10_000_000
                duration = chunk["duration"] / 10_000_000
                cues.append(
                    {
                        "start": start,
                        "end": start + duration,
                        "text": chunk["text"].strip(),
                    }
                )

    if not mp3_path.exists() or mp3_path.stat().st_size == 0:
        raise gr.Error("没有生成到音频，请检查网络、代理或音色设置。")

    # Extremely defensive fallback: normal service responses provide sentence boundaries.
    if not cues:
        cues = [{"start": 0.0, "end": 5.0, "text": text}]

    write_srt(cues, original_srt_path)

    detected = detect_primary_language(text) if source_language == "自动判断" else (
        "zh" if source_language == "中文" else "en"
    )
    cue_texts = [cue["text"] for cue in cues]
    translation_ok = True

    if detected == "zh":
        zh_texts = cue_texts
        if make_translation:
            en_texts = await translate_batch(cue_texts, "en")
            translation_ok = any(a != b for a, b in zip(en_texts, cue_texts))
        else:
            en_texts = cue_texts
    else:
        en_texts = cue_texts
        if make_translation:
            zh_texts = await translate_batch(cue_texts, "zh-CN")
            translation_ok = any(a != b for a, b in zip(zh_texts, cue_texts))
        else:
            zh_texts = cue_texts

    zh_cues = [{**cue, "text": value} for cue, value in zip(cues, zh_texts)]
    en_cues = [{**cue, "text": value} for cue, value in zip(cues, en_texts)]
    write_srt(zh_cues, zh_srt_path)
    write_srt(en_cues, en_srt_path)

    metadata = {
        "app": APP_NAME,
        "job_id": job_id,
        "voice": voice,
        "style": style,
        "rate": rate,
        "pitch": pitch,
        "volume": volume,
        "source_language": detected,
        "translation_requested": bool(make_translation),
        "translation_changed_text": bool(translation_ok) if make_translation else False,
        "subtitle_cues": len(cues),
        "input_characters": len(text),
    }
    meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    create_zip(
        [mp3_path, zh_srt_path, en_srt_path, original_srt_path, meta_path],
        zip_path,
    )

    translation_note = ""
    if make_translation and not translation_ok:
        translation_note = "\n\n⚠️ 翻译结果未发生变化，可能是翻译服务暂时不可用；MP3 与原文字幕仍然有效。"

    status = (
        f"✅ 生成完成\n\n"
        f"- 音色：`{voice}`\n"
        f"- 风格：**{style}**\n"
        f"- 语速：`{rate}`\n"
        f"- 音调：`{pitch}`\n"
        f"- 音量：`{volume}`\n"
        f"- 字幕段数：**{len(cues)}**\n"
        f"- 输入字符：**{len(text)}**"
        f"{translation_note}"
    )

    return (
        str(mp3_path),
        str(mp3_path),
        str(zh_srt_path),
        str(en_srt_path),
        str(original_srt_path),
        str(zip_path),
        status,
    )


CSS = """
.gradio-container { max-width: 1180px !important; }
#generate-btn { min-height: 52px; font-size: 17px; }
.footer-note { opacity: 0.75; font-size: 0.9rem; }
"""

with gr.Blocks(title=APP_NAME, css=CSS) as demo:
    gr.Markdown(
        """
# 🎙️ Light TTS Studio
**输入文本 → 在线试听 → 下载 MP3 / 中文字幕 / English SRT / 完整 ZIP**

CPU 主机即可部署。TTS 使用 Edge 在线语音服务，本机无需 GPU、无需下载大型语音模型。
"""
    )

    with gr.Row():
        with gr.Column(scale=3):
            text_input = gr.Textbox(
                label="朗读文本",
                placeholder="输入中文或英文文本……",
                lines=14,
                max_lines=30,
                value="人工智能正在快速改变我们的工作方式。欢迎使用轻量文字转语音工具。",
            )

            with gr.Row():
                voice = gr.Dropdown(
                    choices=VOICE_CHOICES,
                    value="zh-CN-XiaoxiaoNeural",
                    label="音色",
                )
                style = gr.Dropdown(
                    choices=list(STYLE_PRESETS.keys()),
                    value="标准",
                    label="朗读风格",
                )

            with gr.Row():
                source_language = gr.Radio(
                    choices=["自动判断", "中文", "英文"],
                    value="自动判断",
                    label="原文语言",
                )
                make_translation = gr.Checkbox(
                    value=True,
                    label="自动生成中英双语字幕",
                )

            with gr.Accordion("高级设置", open=False):
                rate = gr.Slider(-30, 50, value=0, step=1, label="额外语速 (%)")
                pitch = gr.Slider(-30, 30, value=0, step=1, label="额外音调 (Hz)")
                volume = gr.Slider(-30, 30, value=0, step=1, label="额外音量 (%)")

            generate_btn = gr.Button("🚀 生成语音与字幕", variant="primary", elem_id="generate-btn")

        with gr.Column(scale=2):
            audio_output = gr.Audio(label="语音预览", type="filepath")
            mp3_file = gr.File(label="下载 MP3")
            zip_file = gr.File(label="📦 一键下载完整 ZIP")
            with gr.Accordion("单独下载字幕", open=True):
                zh_srt = gr.File(label="中文字幕 SRT")
                en_srt = gr.File(label="English SRT")
                original_srt = gr.File(label="原文 SRT")
            status = gr.Markdown("等待生成……")

    gr.Markdown(
        """
<div class="footer-note">
提示：这里的“温柔 / 活力 / 新闻播报”等是由语速、音调和音量组合出的轻量预设，不等同于情感 TTS 模型的真实情绪控制。翻译依赖网络服务；翻译失败不会影响 MP3 和原文 SRT。
</div>
"""
    )

    generate_btn.click(
        fn=synthesize,
        inputs=[text_input, voice, style, rate, pitch, volume, source_language, make_translation],
        outputs=[audio_output, mp3_file, zh_srt, en_srt, original_srt, zip_file, status],
        api_name="generate_tts",
    )


if __name__ == "__main__":
    demo.queue(default_concurrency_limit=2).launch(
        server_name=HOST,
        server_port=PORT,
        share=SHARE,
        show_error=True,
    )
