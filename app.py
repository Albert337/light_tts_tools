from __future__ import annotations

import asyncio
import html
import json
import functools
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import threading
import wave
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Iterable

import edge_tts
import gradio as gr
import requests
from bs4 import BeautifulSoup

try:
    from pypinyin import Style as PinyinStyle
    from pypinyin import lazy_pinyin
    from pypinyin.constants import PINYIN_DICT
    from pypinyin.contrib.tone_convert import to_tone3
    PYPINYIN_AVAILABLE = True
    try:
        from pypinyin_dict.phrase_pinyin_data import cc_cedict as _pinyin_cc_cedict
        _pinyin_cc_cedict.load()
        PYPINYIN_EXTENDED_DICT = True
    except Exception:
        PYPINYIN_EXTENDED_DICT = False
except ImportError:
    PYPINYIN_AVAILABLE = False
    PYPINYIN_EXTENDED_DICT = False
    PinyinStyle = None
    PINYIN_DICT = {}
    lazy_pinyin = None
    to_tone3 = None


APP_NAME = "Light TTS Studio"
APP_VERSION = "1.6.1"
BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR = BASE_DIR / ".cache" / "audio"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

HOST = os.getenv("TTS_HOST", "0.0.0.0")
PORT = int(os.getenv("TTS_PORT", "7860"))
SHARE = os.getenv("TTS_SHARE", "false").lower() in {"1", "true", "yes", "on"}
RETENTION_HOURS = int(os.getenv("OUTPUT_RETENTION_HOURS", "24"))
MAX_TEXT_CHARS = max(1, int(os.getenv("MAX_TEXT_CHARS", "100000")))
MAX_UPLOAD_MB = max(0.1, float(os.getenv("MAX_UPLOAD_MB", "5")))
MAX_UPLOAD_BYTES = int(MAX_UPLOAD_MB * 1024 * 1024)
EDGE_TTS_PROXY = os.getenv("EDGE_TTS_PROXY") or None

# Subtitle translation does NOT require a paid API key.
# auto  : prefer local Argos models when installed, otherwise use key-free web translation
# web   : use key-free Google web endpoints only
# argos : use local Argos models only (one-time model installation required)
TRANSLATE_BACKEND = os.getenv("TRANSLATE_BACKEND", "auto").strip().lower()
if TRANSLATE_BACKEND not in {"auto", "web", "argos"}:
    TRANSLATE_BACKEND = "auto"
TRANSLATE_PROXY = os.getenv("TRANSLATE_PROXY") or None
TRANSLATE_CONNECT_TIMEOUT = float(os.getenv("TRANSLATE_CONNECT_TIMEOUT", "1.0"))
TRANSLATE_READ_TIMEOUT = float(os.getenv("TRANSLATE_READ_TIMEOUT", "2.5"))
TRANSLATE_TOTAL_TIMEOUT = float(os.getenv("TRANSLATE_TOTAL_TIMEOUT", "3.0"))
TRANSLATE_GRACE_AFTER_TTS = float(os.getenv("TRANSLATE_GRACE_AFTER_TTS", "0.9"))
TRANSLATE_BATCH_MAX_CHARS = max(256, int(os.getenv("TRANSLATE_BATCH_MAX_CHARS", "3200")))
TRANSLATE_WORKERS = max(1, int(os.getenv("TRANSLATE_WORKERS", "2")))
GRADIO_CONCURRENCY = max(1, int(os.getenv("GRADIO_CONCURRENCY", "4")))
ENABLE_AUDIO_CACHE = os.getenv("ENABLE_AUDIO_CACHE", "true").lower() in {"1", "true", "yes", "on"}
AUDIO_CACHE_MAX_FILES = max(16, int(os.getenv("AUDIO_CACHE_MAX_FILES", "256")))
G2PW_MODEL_DIR = os.getenv("G2PW_MODEL_DIR", "").strip()
G2PW_BERT_DIR = os.getenv("G2PW_BERT_DIR", "").strip()
GOOGLE_TRANSLATE_JSON = os.getenv(
    "GOOGLE_TRANSLATE_JSON_URL", "https://translate.googleapis.com/translate_a/single"
)
GOOGLE_TRANSLATE_MOBILE = os.getenv(
    "GOOGLE_TRANSLATE_URL", "https://translate.google.com/m"
)

TRANSLATE_POOL = ThreadPoolExecutor(
    max_workers=TRANSLATE_WORKERS,
    thread_name_prefix="tts-translate",
)
_TRANSLATOR_LOCAL = threading.local()
_CLEANUP_LOCK = threading.Lock()
_LAST_CLEANUP = 0.0


MELOTTS_DEVICE = os.getenv("MELOTTS_DEVICE", "cpu").strip() or "cpu"
MELOTTS_PRELOAD = os.getenv("MELOTTS_PRELOAD", "false").lower() in {"1", "true", "yes", "on"}
MELOTTS_MODEL_CACHE: dict[str, object] = {}
MELOTTS_MODEL_LOCK = threading.Lock()

TTS_BACKEND_CHOICES = [
    ("Edge-TTS · 在线免 Key", "edge"),
    ("MeloTTS · 本地 CPU", "melo"),
]

MELO_VOICE_CHOICES = [
    ("中文 · MeloTTS · 本地", "ZH"),
    ("English · US · MeloTTS", "EN-US"),
    ("English · UK · MeloTTS", "EN-BR"),
    ("English · India · MeloTTS", "EN_INDIA"),
    ("English · AU · MeloTTS", "EN-AU"),
    ("English · Default · MeloTTS", "EN-Default"),
]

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

# Pronunciation strategy in v1.5:
# 1) pypinyin selects the context-sensitive reading for each character.
# 2) only characters that are truly polyphonic are considered.
# 3) the selected pinyin is converted to a same-sounding *monophonic* Chinese
#    anchor character for the audio-only Edge TTS input. Subtitles stay original.
# This removes the need to maintain a large phrase -> alias dictionary by hand.
# Optional g2pW can replace pypinyin's context decision when local model paths
# are configured, while the same anchor layer is reused.
PRONUNCIATION_MODE_CHOICES = [
    ("自动纠音 · 轻量上下文（推荐）", "auto"),
    ("智能 G2P · g2pW（可选模型）", "g2pw"),
    ("仅自定义替换", "custom"),
    ("关闭发音纠正", "off"),
]

# A small preference list is used only to choose a natural-looking monophonic
# homophone from pypinyin's full character database. It is NOT a phrase dictionary.
_COMMON_ANCHOR_PRIORITY = (
    "的一是在不了有和人这中大为上个国我以要他时来用们生到作地于出就分对成会可主发年动同工也能下过子说产种面而方后多定"
    "学法所民得经十三之进等部度家电力里如水化高自二理起小物现实加量都两体制机当使点从业本去把性好应开合因由其些然前"
    "外天政四日社义事平形相全表间样与关各重线内数正心反明看原利比质气第向道命此变条结解问意建月公无系军情者最立代想"
    "通提直题程展果料象员位入常文总次品式活设及管特件求老头基资边流路级少图山统接知较组见计手角期根论运农指区强放决"
    "西做必战先回任取据处理世车空队南给色光门保治北造百规热领海口东导器压志金增争济油思术极交受联认共权收证改清美采"
    "更单风切打白教速花带安场身例真务具万每目至达走积示议声报完类离华名确才科张信马节话米整元况今集温传土许步群广石"
    "记需段研界拉林律叫究观越织装影算低持音众书布复容儿须际商验连断深难近矿千周委素技备半办青省列习响约支般史感劳便"
    "团往历市克何除消构府称太准精值号率族维划选标写存候毛亲快效斯院查江型眼王按格养易置派层片始却专状育厂识适属圆包火住"
)

_G2PW_CONVERTER = None
_G2PW_LOCK = threading.Lock()

TRANSLATE_BACKEND_CHOICES = [
    ("自动 · 本地优先 / 免 Key", "auto"),
    ("免 Key 在线翻译", "web"),
    ("离线 Argos · 需先安装模型", "argos"),
]


def clamp(value: int, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, int(value)))


def percent(value: int) -> str:
    return f"{int(value):+d}%"


def pitch_hz(value: int) -> str:
    return f"{int(value):+d}Hz"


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


SUPPORTED_TEXT_EXTENSIONS = {".txt", ".text", ".md", ".markdown", ".log"}


def decode_text_bytes(raw: bytes) -> tuple[str, str]:
    """Decode common Chinese/English text file encodings without extra deps."""
    if not raw:
        return "", "utf-8"

    for encoding in ("utf-8-sig", "utf-8", "gb18030", "gbk", "big5"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue

    return raw.decode("utf-8", errors="replace"), "utf-8-replace"


def markdown_to_plain_text(text: str) -> str:
    """Convert common Markdown markup to natural text for TTS reading."""
    text = text or ""

    # YAML front matter at the start of a markdown document.
    text = re.sub(r"\A\s*---\s*\n.*?\n---\s*(?:\n|\Z)", "", text, flags=re.S)

    # Images -> alt text, links -> visible label.
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\[[^\]]*\]", r"\1", text)

    # Code fences / inline code: keep readable content, remove syntax markers.
    text = re.sub(r"^\s*```[^\n]*\n?", "", text, flags=re.M)
    text = re.sub(r"^\s*~~~[^\n]*\n?", "", text, flags=re.M)
    text = re.sub(r"`([^`]+)`", r"\1", text)

    # Headings, quotes, lists, task markers and emphasis.
    text = re.sub(r"^\s{0,3}#{1,6}\s+", "", text, flags=re.M)
    text = re.sub(r"^\s*>+\s?", "", text, flags=re.M)
    text = re.sub(r"^\s*[-+*]\s+\[[ xX]\]\s+", "", text, flags=re.M)
    text = re.sub(r"^\s*[-+*]\s+", "", text, flags=re.M)
    text = re.sub(r"^\s*\d+[.)]\s+", "", text, flags=re.M)
    text = re.sub(r"(\*\*|__)(.*?)\1", r"\2", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\1", text)
    text = re.sub(r"(?<!_)_([^_\n]+)_(?!_)", r"\1", text)
    text = re.sub(r"~~([^~]+)~~", r"\1", text)

    # Horizontal rules and simple HTML tags.
    text = re.sub(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$", "", text, flags=re.M)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)

    # Preserve paragraph structure while cleaning excessive whitespace.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    cleaned: list[str] = []
    previous_blank = False
    for line in lines:
        is_blank = not line
        if is_blank and previous_blank:
            continue
        cleaned.append(line)
        previous_blank = is_blank
    return "\n".join(cleaned).strip()


def read_uploaded_text(file_value) -> tuple[str, str, str]:
    """Read a Gradio uploaded text/markdown file and return text/name/encoding."""
    if not file_value:
        raise gr.Error("请选择 TXT 或 Markdown 文件。")

    raw_path = getattr(file_value, "name", file_value)
    path = Path(str(raw_path))
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_TEXT_EXTENSIONS:
        raise gr.Error("仅支持 .txt / .text / .md / .markdown / .log 文本文件。")
    if not path.exists() or not path.is_file():
        raise gr.Error("上传文件不存在或已经失效，请重新选择。")

    size = path.stat().st_size
    if size > MAX_UPLOAD_BYTES:
        raise gr.Error(f"文件过大：当前限制 {MAX_UPLOAD_MB:g} MB。")

    text, encoding = decode_text_bytes(path.read_bytes())
    if suffix in {".md", ".markdown"}:
        text = markdown_to_plain_text(text)
    text = text.strip()

    if not text:
        raise gr.Error("文件中没有可朗读的文本内容。")
    if len(text) > MAX_TEXT_CHARS:
        raise gr.Error(
            f"导入后共有 {len(text):,} 个字符，超过当前单次上限 {MAX_TEXT_CHARS:,}。"
            "请拆分文件后再生成。"
        )
    return text, path.name, encoding


def import_text_file(file_value):
    text, filename, encoding = read_uploaded_text(file_value)
    safe_name = html.escape(filename)
    return (
        text,
        f'<div class="import-status success">✅ 已导入 <b>{safe_name}</b>'
        f' · {len(text):,} 字符 · {html.escape(encoding)}</div>',
    )


def parse_pronunciation_rules(raw: str) -> dict[str, str]:
    """Parse optional per-request audio-only aliases: 原词=朗读替代词."""
    rules: dict[str, str] = {}
    if not (raw or "").strip():
        return rules
    for line_no, original_line in enumerate(raw.splitlines(), start=1):
        line = original_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=>" in line:
            source, replacement = line.split("=>", 1)
        elif "=" in line:
            source, replacement = line.split("=", 1)
        else:
            raise ValueError(f"发音规则第 {line_no} 行格式错误，应为：原词=朗读替代词")
        source, replacement = source.strip(), replacement.strip()
        if not source or not replacement:
            raise ValueError(f"发音规则第 {line_no} 行存在空的原词或替代词。")
        if source == replacement:
            continue
        if len(source) > 80 or len(replacement) > 80:
            raise ValueError(f"发音规则第 {line_no} 行过长，单条规则请控制在 80 字以内。")
        rules[source] = replacement
        if len(rules) > 200:
            raise ValueError("自定义发音规则最多 200 条。")
    return rules


def apply_pronunciation_rules(
    text: str, rules: dict[str, str]
) -> tuple[str, list[dict[str, object]]]:
    """Apply custom aliases longest-first without replacement cascades."""
    if not text or not rules:
        return text, []
    keys = sorted(rules, key=lambda item: (-len(item), item))
    pattern = re.compile("|".join(re.escape(item) for item in keys))
    counts: dict[str, int] = {}

    def repl(match: re.Match) -> str:
        source = match.group(0)
        counts[source] = counts.get(source, 0) + 1
        return rules[source]

    spoken = pattern.sub(repl, text)
    applied = [
        {
            "source": source,
            "replacement": rules[source],
            "count": counts[source],
            "method": "custom",
        }
        for source in keys
        if source in counts
    ]
    return spoken, applied


def restore_pronunciation_aliases(
    spoken_text: str, applied_rules: list[dict[str, object]]
) -> str:
    """Compatibility helper for tests/custom aliases; v1.5 subtitles use originals by index."""
    if not spoken_text or not applied_rules:
        return spoken_text
    reverse: dict[str, str] = {}
    for item in applied_rules:
        source = str(item.get("source", ""))
        replacement = str(item.get("replacement", ""))
        if source and replacement and replacement not in reverse:
            reverse[replacement] = source
    if not reverse:
        return spoken_text
    keys = sorted(reverse, key=lambda item: (-len(item), item))
    pattern = re.compile("|".join(re.escape(item) for item in keys))
    return pattern.sub(lambda match: reverse[match.group(0)], spoken_text)


def _normalize_pinyin3(value: str) -> str:
    value = (value or "").strip().lower().replace("u:", "v").replace("ü", "v")
    if not value:
        return value
    if to_tone3 is not None and not re.search(r"[1-5]$", value):
        try:
            value = to_tone3(value, neutral_tone_with_five=True)
        except Exception:
            pass
    return value.replace("ü", "v")


@functools.lru_cache(maxsize=8192)
def _char_all_readings(ch: str) -> tuple[str, ...]:
    """Read every dictionary pronunciation of one character without phrase context."""
    if not PYPINYIN_AVAILABLE or len(ch) != 1:
        return ()
    raw = PINYIN_DICT.get(ord(ch))
    if not raw:
        return ()
    values: list[str] = []
    for item in str(raw).split(","):
        py = _normalize_pinyin3(item)
        if py and py not in values:
            values.append(py)
    return tuple(values)


@functools.lru_cache(maxsize=1)
def _anchor_index() -> dict[str, tuple[str, ...]]:
    """Build pinyin -> monophonic Chinese anchors once from pypinyin's character DB."""
    if not PYPINYIN_AVAILABLE:
        return {}
    priority = {ch: i for i, ch in enumerate(_COMMON_ANCHOR_PRIORITY)}
    values: dict[str, list[tuple[tuple[int, int], str]]] = {}
    for code, raw in PINYIN_DICT.items():
        try:
            ch = chr(int(code))
        except Exception:
            continue
        if not ("\u3400" <= ch <= "\u9fff"):
            continue
        readings = []
        for item in str(raw).split(","):
            py = _normalize_pinyin3(item)
            if py and py not in readings:
                readings.append(py)
        if len(readings) != 1:
            continue
        py = readings[0]
        # Prefer common characters; otherwise prefer basic CJK over Extension A.
        score = (
            0 if ch in priority else 1,
            priority.get(ch, int(code)),
        )
        values.setdefault(py, []).append((score, ch))
    result: dict[str, tuple[str, ...]] = {}
    for py, candidates in values.items():
        candidates.sort(key=lambda item: item[0])
        result[py] = tuple(ch for _, ch in candidates[:12])
    return result


def _choose_anchor(pinyin3: str, original: str) -> str | None:
    for ch in _anchor_index().get(_normalize_pinyin3(pinyin3), ()):
        if ch != original:
            return ch
    return None


def _pypinyin_context_readings(text: str) -> tuple[list[str | None], str]:
    if not PYPINYIN_AVAILABLE or lazy_pinyin is None or PinyinStyle is None:
        return [None] * len(text), "pypinyin 未安装"
    try:
        values = lazy_pinyin(
            text,
            style=PinyinStyle.TONE3,
            neutral_tone_with_five=True,
            tone_sandhi=False,
            errors=lambda chars: list(chars),
        )
    except Exception:
        return [None] * len(text), "pypinyin 解析失败"
    if len(values) != len(text):
        return [None] * len(text), "pypinyin 对齐失败"
    normalized = [
        _normalize_pinyin3(value) if re.match(r"^[A-Za-züÜvV].*", str(value)) else None
        for value in values
    ]
    provider = "pypinyin + CC-CEDICT" if PYPINYIN_EXTENDED_DICT else "pypinyin"
    return normalized, provider


def _g2pw_context_readings(text: str) -> tuple[list[str | None] | None, str]:
    """Optional model-based polyphone disambiguation. Never auto-downloads models."""
    global _G2PW_CONVERTER
    if not G2PW_MODEL_DIR or not G2PW_BERT_DIR:
        return None, "g2pW 未配置模型路径"
    if importlib.util.find_spec("g2pw") is None:
        return None, "g2pW 未安装"
    try:
        with _G2PW_LOCK:
            if _G2PW_CONVERTER is None:
                from g2pw import G2PWConverter

                _G2PW_CONVERTER = G2PWConverter(
                    model_dir=G2PW_MODEL_DIR,
                    model_source=G2PW_BERT_DIR,
                    style="pinyin",
                    enable_non_tradional_chinese=True,
                )
        result = _G2PW_CONVERTER(text)
        row = result[0] if result and isinstance(result, list) else None
        if row is None or len(row) != len(text):
            return None, "g2pW 对齐失败"
        values = [(_normalize_pinyin3(x) if x else None) for x in row]
        return values, "g2pW 上下文模型"
    except Exception as exc:
        return None, f"g2pW 不可用：{type(exc).__name__}"


def _find_custom_spans(text: str, rules: dict[str, str]) -> list[tuple[int, int, str, str]]:
    """Return non-overlapping longest-first custom edits in source coordinates."""
    if not text or not rules:
        return []
    keys = sorted(rules, key=lambda item: (-len(item), item))
    pattern = re.compile("|".join(re.escape(item) for item in keys))
    return [
        (m.start(), m.end(), m.group(0), rules[m.group(0)])
        for m in pattern.finditer(text)
    ]


def _index_in_spans(index: int, spans: list[tuple[int, int, str, str]]) -> bool:
    return any(start <= index < end for start, end, _, _ in spans)


def prepare_pronunciation_text(
    text: str,
    mode: str,
    custom_raw: str,
) -> tuple[str, list[dict[str, object]], str]:
    """Build audio-only text using context G2P + generic monophonic anchors.

    Unlike v1.4, this does not need a phrase-level built-in correction dictionary.
    """
    mode = (mode or "auto").strip().lower()
    if mode not in {"auto", "g2pw", "custom", "off"}:
        mode = "auto"
    custom_rules = parse_pronunciation_rules(custom_raw)
    if mode == "off":
        return text, [], "关闭"

    custom_spans = _find_custom_spans(text, custom_rules)
    edits: list[tuple[int, int, str, str, str, str | None]] = []
    for start, end, source, replacement in custom_spans:
        edits.append((start, end, source, replacement, "custom", None))

    provider = "仅自定义"
    if mode in {"auto", "g2pw"}:
        readings: list[str | None] | None = None
        if mode == "g2pw":
            readings, provider = _g2pw_context_readings(text)
        if readings is None:
            readings, provider = _pypinyin_context_readings(text)
            if mode == "g2pw" and not provider.startswith("pypinyin 未"):
                provider += "（g2pW 不可用时回退）"

        for index, ch in enumerate(text):
            if _index_in_spans(index, custom_spans):
                continue
            if not ("\u3400" <= ch <= "\u9fff"):
                continue
            all_readings = _char_all_readings(ch)
            if len(all_readings) <= 1:
                continue
            chosen = readings[index] if index < len(readings) else None
            if not chosen or chosen not in all_readings:
                continue
            # Conservative correction: only force a homophone anchor when the
            # context resolver selects a non-default reading. If the selected
            # reading is already the character's default, keep the original
            # character so Edge-TTS sees natural lexical context and prosody.
            # This avoids the over-correction/unnatural phrasing seen in v1.4.
            if chosen == all_readings[0]:
                continue
            anchor = _choose_anchor(chosen, ch)
            if not anchor:
                continue
            edits.append((index, index + 1, ch, anchor, provider, chosen))

    if not edits:
        return text, [], provider
    edits.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    output: list[str] = []
    applied: list[dict[str, object]] = []
    cursor = 0
    for start, end, source, replacement, method, pinyin3 in edits:
        if start < cursor:
            continue
        output.append(text[cursor:start])
        output.append(replacement)
        applied.append(
            {
                "source": source,
                "replacement": replacement,
                "count": 1,
                "method": method,
                "pinyin": pinyin3,
                "start": start,
                "end": end,
            }
        )
        cursor = end
    output.append(text[cursor:])
    return "".join(output), applied, provider


def pronunciation_summary(applied_rules: list[dict[str, object]]) -> tuple[int, str]:
    total = sum(int(item.get("count", 0)) for item in applied_rules)
    if not applied_rules:
        return 0, "未触发"
    preview_items = []
    for item in applied_rules[:6]:
        py = f"/{item.get('pinyin')}" if item.get("pinyin") else ""
        preview_items.append(f"{item['source']}→{item['replacement']}{py}")
    preview = "；".join(preview_items)
    if len(applied_rules) > 6:
        preview += f"；另 {len(applied_rules) - 6} 处"
    return total, preview


def split_sentences(text: str, max_chars: int = 1800) -> list[str]:
    """Fast best-effort sentence split used only to prefetch translation.

    Edge TTS remains the source of truth for subtitle timestamps. This splitter
    lets translation start at the same time as TTS instead of afterwards.
    """
    text = (text or "").strip()
    if not text:
        return []

    parts = re.split(
        r"(?<=[。！？!?；;])\s*|(?<=[.!?])\s+(?=[\"'“‘(（A-Z0-9])|\n+",
        text,
    )
    parts = [p.strip() for p in parts if p and p.strip()]

    chunks: list[str] = []
    for part in parts:
        if len(part) <= max_chars:
            chunks.append(part)
            continue
        for start in range(0, len(part), max_chars):
            piece = part[start : start + max_chars].strip()
            if piece:
                chunks.append(piece)
    return chunks or [text]


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", (text or "").strip())


def clean_old_outputs(retention_hours: int = RETENTION_HOURS) -> None:
    """Throttle cleanup so every request does not rescan the whole output tree."""
    global _LAST_CLEANUP
    if retention_hours <= 0:
        return

    now = time.time()
    if now - _LAST_CLEANUP < 3600:
        return

    with _CLEANUP_LOCK:
        if now - _LAST_CLEANUP < 3600:
            return
        cutoff = now - retention_hours * 3600
        for child in OUTPUT_DIR.iterdir():
            try:
                if child.is_dir() and child.stat().st_mtime < cutoff:
                    shutil.rmtree(child, ignore_errors=True)
            except OSError:
                pass
        _LAST_CLEANUP = now


def _get_translate_session() -> requests.Session:
    session = getattr(_TRANSLATOR_LOCAL, "session", None)
    if session is None:
        session = requests.Session()
        session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/128.0 Safari/537.36"
                )
            }
        )
        _TRANSLATOR_LOCAL.session = session
    return session


def _request_proxies():
    if not TRANSLATE_PROXY:
        return None
    return {"http": TRANSLATE_PROXY, "https": TRANSLATE_PROXY}


def _google_json_translate(text: str, target: str) -> tuple[str, bool]:
    """Key-free Google web translation endpoint.

    This is not Google Cloud Translation API and does not use an API key.
    It is intentionally treated as a best-effort online fallback.
    """
    try:
        response = _get_translate_session().get(
            GOOGLE_TRANSLATE_JSON,
            params={
                "client": "gtx",
                "sl": "auto",
                "tl": target,
                "dt": "t",
                "q": text,
            },
            proxies=_request_proxies(),
            timeout=(TRANSLATE_CONNECT_TIMEOUT, TRANSLATE_READ_TIMEOUT),
        )
        response.raise_for_status()
        payload = response.json()
        rows = payload[0] if isinstance(payload, list) and payload else []
        translated = "".join(
            str(row[0]) for row in rows
            if isinstance(row, list) and row and row[0]
        ).strip()
        return (translated or text), bool(translated)
    except (requests.RequestException, ValueError, TypeError, OSError):
        return text, False


def _google_mobile_translate(text: str, target: str) -> tuple[str, bool]:
    """Second key-free web fallback using Google's mobile HTML page."""
    try:
        response = _get_translate_session().get(
            GOOGLE_TRANSLATE_MOBILE,
            params={"sl": "auto", "tl": target, "q": text},
            proxies=_request_proxies(),
            timeout=(TRANSLATE_CONNECT_TIMEOUT, TRANSLATE_READ_TIMEOUT),
        )
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        element = soup.find("div", {"class": "result-container"})
        if element is None:
            element = soup.find("div", {"class": "t0"})
        if element is None:
            return text, False
        translated = html.unescape(element.get_text(strip=True)).strip()
        return (translated or text), bool(translated)
    except (requests.RequestException, ValueError, OSError):
        return text, False


_ARGOS_TRANSLATOR_CACHE: dict[tuple[str, str], object] = {}
_ARGOS_TRANSLATOR_LOCK = threading.Lock()
_ARGOS_INFER_LOCK = threading.Lock()
_BATCH_MARKER_RE = re.compile(r"⟦(\d{4})⟧")


def _get_argos_translator(target: str):
    source_code = "zh" if target.startswith("en") else "en"
    target_code = "en" if target.startswith("en") else "zh"
    key = (source_code, target_code)
    with _ARGOS_TRANSLATOR_LOCK:
        if key in _ARGOS_TRANSLATOR_CACHE:
            return _ARGOS_TRANSLATOR_CACHE[key]
        try:
            import argostranslate.translate as argos_translate

            installed_languages = argos_translate.get_installed_languages()
            source_lang = next((x for x in installed_languages if x.code == source_code), None)
            target_lang = next((x for x in installed_languages if x.code == target_code), None)
            translator = source_lang.get_translation(target_lang) if source_lang and target_lang else None
        except Exception:
            translator = None
        _ARGOS_TRANSLATOR_CACHE[key] = translator
        return translator


def _pack_translation_segments(segments: list[str]) -> str:
    return "\n".join(f"⟦{index:04d}⟧{text}" for index, text in enumerate(segments))


def _unpack_translation_segments(text: str, count: int) -> list[str] | None:
    matches = list(_BATCH_MARKER_RE.finditer(text or ""))
    if len(matches) != count:
        return None
    values: list[str | None] = [None] * count
    for idx, match in enumerate(matches):
        key = int(match.group(1))
        if key < 0 or key >= count or values[key] is not None:
            return None
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        values[key] = text[start:end].strip()
    if any(value is None for value in values):
        return None
    return [str(value) for value in values]


def _split_translation_batches(segments: list[str]) -> list[list[str]]:
    batches: list[list[str]] = []
    current: list[str] = []
    current_chars = 0
    for segment in segments:
        extra = len(segment) + 8
        if current and current_chars + extra > TRANSLATE_BATCH_MAX_CHARS:
            batches.append(current)
            current, current_chars = [], 0
        current.append(segment)
        current_chars += extra
    if current:
        batches.append(current)
    return batches


def _translate_batch_web_sync(segments: list[str], target: str) -> tuple[list[str], bool, str]:
    """Translate many subtitle segments with one network request whenever possible."""
    packed = _pack_translation_segments(segments)
    translated, ok = _google_json_translate(packed, target)
    if ok:
        parsed = _unpack_translation_segments(translated, len(segments))
        if parsed is not None:
            return parsed, True, "免 Key 在线·批量"
    translated, ok = _google_mobile_translate(packed, target)
    if ok:
        parsed = _unpack_translation_segments(translated, len(segments))
        if parsed is not None:
            return parsed, True, "免 Key 在线·批量"
    return list(segments), False, "免 Key 在线不可用"


def _translate_batch_argos_sync(segments: list[str], target: str) -> tuple[list[str], bool, str]:
    translator = _get_argos_translator(target)
    if translator is None:
        return list(segments), False, "Argos 未安装/缺模型"
    translated: list[str] = []
    try:
        # Reuse one model and serialize Argos inference. Multiple CPU model calls
        # from several Gradio workers usually contend for the same CPU/cache and
        # make latency worse rather than better.
        with _ARGOS_INFER_LOCK:
            for text in segments:
                value = (translator.translate(text) or "").strip()
                translated.append(value or text)
        return translated, True, "Argos 本地·缓存模型"
    except Exception:
        return list(segments), False, "Argos 翻译失败"


@functools.lru_cache(maxsize=512)
def _translate_batch_cached(
    segments_key: tuple[str, ...], target: str, backend: str
) -> tuple[tuple[str, ...], bool, str]:
    segments = list(segments_key)
    backend = (backend or "auto").lower()
    if backend in {"auto", "argos"}:
        values, ok, provider = _translate_batch_argos_sync(segments, target)
        if ok:
            return tuple(values), True, provider
        if backend == "argos":
            return tuple(segments), False, provider
    values, ok, provider = _translate_batch_web_sync(segments, target)
    return tuple(values), ok, provider


def _translate_segments_sync(
    segments: list[str], target: str, backend: str
) -> tuple[list[str], bool, str, int]:
    if not segments:
        return [], True, "未调用", 0
    output: list[str] = []
    providers: list[str] = []
    failures = 0
    for batch in _split_translation_batches(segments):
        values, ok, provider = _translate_batch_cached(tuple(batch), target, backend)
        providers.append(provider)
        output.extend(values)
        if not ok:
            failures += len(batch)
    names = [name for name in dict.fromkeys(providers) if name]
    return output, failures == 0, " + ".join(names), failures


async def translate_segments_fast(
    segments: list[str], target: str, backend: str = "auto"
) -> tuple[list[str], bool, float, str, int]:
    """Fast translation path: batch requests + hard total timeout."""
    if not segments:
        return [], True, 0.0, "未调用", 0
    started = time.perf_counter()
    loop = asyncio.get_running_loop()
    future = loop.run_in_executor(
        TRANSLATE_POOL, _translate_segments_sync, list(segments), target, backend
    )
    try:
        values, ok, provider, failures = await asyncio.wait_for(
            future, timeout=TRANSLATE_TOTAL_TIMEOUT
        )
    except asyncio.TimeoutError:
        future.cancel()
        return list(segments), False, time.perf_counter() - started, "翻译超时", len(segments)
    return values, ok, time.perf_counter() - started, provider, failures


def align_prefetched_translation(
    source_segments: list[str],
    translated_segments: list[str],
    cues: list[dict],
) -> tuple[list[str], bool]:
    """Align prefetched translated sentences to Edge SentenceBoundary cues."""
    if not cues:
        return [], False

    if len(source_segments) == len(cues) == len(translated_segments):
        return translated_segments, True

    lookup = {
        _normalize_text(source): translated
        for source, translated in zip(source_segments, translated_segments)
        if _normalize_text(source)
    }
    aligned: list[str] = []
    all_matched = True
    for cue in cues:
        key = _normalize_text(cue["text"])
        value = lookup.get(key)
        if value is None:
            aligned.append(cue["text"])
            all_matched = False
        else:
            aligned.append(value)
    return aligned, all_matched


def create_zip(files: Iterable[Path], destination: Path) -> None:
    # MP3 is already compressed and SRT/JSON files are tiny. ZIP_STORED avoids
    # wasting CPU recompressing media that will barely shrink.
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_STORED) as archive:
        for file_path in files:
            archive.write(file_path, arcname=file_path.name)


def _group_segments_to_count(segments: list[str], count: int) -> list[str]:
    if count <= 0:
        return []
    if not segments:
        return [""] * count
    if len(segments) == count:
        return list(segments)
    if count == 1:
        return ["".join(segments)]
    values: list[str] = []
    total = len(segments)
    for index in range(count):
        start = round(index * total / count)
        end = round((index + 1) * total / count)
        if end <= start:
            end = min(total, start + 1)
        values.append("".join(segments[start:end]).strip())
    return values


def _audio_cache_key(text: str, voice: str, rate: str, pitch: str, volume: str) -> str:
    payload = json.dumps(
        [text, voice, rate, pitch, volume], ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _audio_cache_paths(key: str) -> tuple[Path, Path]:
    return CACHE_DIR / f"{key}.mp3", CACHE_DIR / f"{key}.json"


def _load_audio_cache(key: str, mp3_destination: Path) -> list[dict] | None:
    if not ENABLE_AUDIO_CACHE:
        return None
    cache_mp3, cache_meta = _audio_cache_paths(key)
    try:
        if not cache_mp3.exists() or not cache_meta.exists():
            return None
        payload = json.loads(cache_meta.read_text(encoding="utf-8"))
        boundaries = payload.get("boundaries")
        if not isinstance(boundaries, list) or not boundaries:
            return None
        shutil.copy2(cache_mp3, mp3_destination)
        os.utime(cache_mp3, None)
        os.utime(cache_meta, None)
        return boundaries
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None


def _save_audio_cache(key: str, mp3_source: Path, boundaries: list[dict]) -> None:
    if not ENABLE_AUDIO_CACHE or not mp3_source.exists() or not boundaries:
        return
    cache_mp3, cache_meta = _audio_cache_paths(key)
    try:
        shutil.copy2(mp3_source, cache_mp3)
        cache_meta.write_text(
            json.dumps({"boundaries": boundaries}, ensure_ascii=False), encoding="utf-8"
        )
        metas = sorted(CACHE_DIR.glob("*.json"), key=lambda path: path.stat().st_mtime)
        excess = max(0, len(metas) - AUDIO_CACHE_MAX_FILES)
        for meta in metas[:excess]:
            audio = meta.with_suffix(".mp3")
            meta.unlink(missing_ok=True)
            audio.unlink(missing_ok=True)
    except OSError:
        pass



def _melotts_importable() -> bool:
    return importlib.util.find_spec("melo") is not None


def _get_melotts_model(language: str):
    """Lazy-load and cache a MeloTTS model. The first load may download checkpoints."""
    if not _melotts_importable():
        raise RuntimeError(
            "未安装 MeloTTS。请先执行：pip install -r requirements-melotts.txt，"
            "然后运行 python setup_melotts.py。"
        )
    lang = "ZH" if language == "ZH" else "EN"
    with MELOTTS_MODEL_LOCK:
        cached = MELOTTS_MODEL_CACHE.get(lang)
        if cached is not None:
            return cached
        from melo.api import TTS as MeloTTS
        model = MeloTTS(language=lang, device=MELOTTS_DEVICE)
        MELOTTS_MODEL_CACHE[lang] = model
        return model


def _melotts_speed(rate_value: int) -> float:
    """Map Edge-style rate percentage to MeloTTS speed."""
    return max(0.55, min(1.8, 1.0 + float(rate_value) / 100.0))


def _wav_duration_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return float(frames) / float(rate) if rate else 0.0


def _ffmpeg_executable() -> str:
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError(
            "MeloTTS 已生成 WAV，但缺少 MP3 编码器。请安装 imageio-ffmpeg "
            "或系统 ffmpeg。"
        ) from exc


def _wav_to_mp3(wav_path: Path, mp3_path: Path) -> None:
    cmd = [
        _ffmpeg_executable(), "-y", "-loglevel", "error",
        "-i", str(wav_path), "-codec:a", "libmp3lame", "-q:a", "3", str(mp3_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if not mp3_path.exists() or mp3_path.stat().st_size == 0:
        raise RuntimeError("MeloTTS 音频转 MP3 失败。")


def _estimated_boundaries_from_duration(segments: list[str], duration: float) -> list[dict]:
    """Create sentence-level timings for MeloTTS, which does not expose sentence boundaries."""
    segments = [x for x in segments if x and x.strip()] or [""]
    duration = max(0.2, float(duration))
    weights = [max(1, len(re.sub(r"[\\s，。！？；：,.!?;:]", "", x))) for x in segments]
    total_weight = max(1, sum(weights))
    result = []
    cursor = 0.0
    for index, (segment, weight) in enumerate(zip(segments, weights)):
        end = duration if index == len(segments) - 1 else cursor + duration * weight / total_weight
        result.append({"start": cursor, "end": max(cursor + 0.05, end), "spoken": segment})
        cursor = end
    if result:
        result[-1]["end"] = duration
    return result


def _prepare_melo_pronunciation_text(text: str, mode: str, custom_raw: str):
    """MeloTTS has its own Chinese G2P; skip Edge-specific homophone anchors.

    Explicit user replacements remain available as a final override.
    """
    if mode == "off":
        return text, [], "MeloTTS 内置 G2P"
    rules = parse_pronunciation_rules(custom_raw)
    if not rules:
        return text, [], "MeloTTS 内置 G2P"
    spoken, applied = apply_pronunciation_rules(text, rules)
    return spoken, applied, "MeloTTS 内置 G2P + 自定义替换"


def _melotts_synthesize_sync(text: str, voice: str, wav_path: Path, mp3_path: Path, speed: float) -> float:
    language = "ZH" if voice == "ZH" else "EN"
    model = _get_melotts_model(language)
    speaker_ids = model.hps.data.spk2id
    speaker_key = "ZH" if language == "ZH" else voice
    if speaker_key not in speaker_ids:
        speaker_key = next(iter(speaker_ids.keys()))
    model.tts_to_file(text, speaker_ids[speaker_key], str(wav_path), speed=speed)
    duration = _wav_duration_seconds(wav_path)
    _wav_to_mp3(wav_path, mp3_path)
    try:
        wav_path.unlink(missing_ok=True)
    except Exception:
        pass
    return duration


def update_voice_choices(tts_backend: str):
    if tts_backend == "melo":
        return gr.update(choices=MELO_VOICE_CHOICES, value="ZH")
    return gr.update(choices=VOICE_CHOICES, value="zh-CN-XiaoxiaoNeural")


def _status_html(
    title: str,
    *,
    total_seconds: float | None = None,
    tts_seconds: float | None = None,
    translation_seconds: float | None = None,
    package_seconds: float | None = None,
    meta: str = "",
) -> str:
    metrics = []
    if total_seconds is not None:
        metrics.append(("总耗时", f"{total_seconds:.2f}s"))
    if tts_seconds is not None:
        metrics.append(("音频就绪", f"{tts_seconds:.2f}s"))
    if translation_seconds is not None:
        metrics.append(("翻译", f"{translation_seconds:.2f}s"))
    if package_seconds is not None:
        metrics.append(("打包", f"{package_seconds:.2f}s"))
    metric_html = "".join(f"<div><b>{k}</b><span>{v}</span></div>" for k, v in metrics)
    return f"""
<div class="status-card">
  <div class="status-title">{title}</div>
  <div class="metric-grid">{metric_html}</div>
  <div class="status-meta">{meta}</div>
</div>
"""


async def synthesize(
    text: str,
    tts_backend: str,
    voice: str,
    style: str,
    custom_rate: int,
    custom_pitch: int,
    custom_volume: int,
    source_language: str,
    make_translation: bool,
    pronunciation_mode: str,
    pronunciation_custom: str,
    translate_backend: str,
):
    """Two-stage generator: return MP3 first, then finish subtitle ZIP.

    The critical path is the selected TTS backend (Edge-TTS or local MeloTTS). Translation
    is batched and allowed only a short grace period after audio is ready.
    """
    total_started = time.perf_counter()
    text = (text or "").strip()
    if not text:
        raise gr.Error("请输入需要朗读的文本。")
    if len(text) > MAX_TEXT_CHARS:
        raise gr.Error(f"单次文本不超过 {MAX_TEXT_CHARS:,} 字符，请拆分后生成。")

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
    rate, pitch, volume = percent(rate_value), pitch_hz(pitch_value), percent(volume_value)

    detected = (
        detect_primary_language(text)
        if source_language == "自动判断"
        else ("zh" if source_language == "中文" else "en")
    )

    pronunciation_started = time.perf_counter()
    try:
        if detected == "zh":
            if tts_backend == "melo":
                tts_text, applied_pronunciations, pronunciation_provider = _prepare_melo_pronunciation_text(
                    text, pronunciation_mode, pronunciation_custom
                )
            else:
                tts_text, applied_pronunciations, pronunciation_provider = prepare_pronunciation_text(
                    text, pronunciation_mode, pronunciation_custom
                )
        else:
            tts_text, applied_pronunciations, pronunciation_provider = text, [], "非中文跳过"
    except ValueError as exc:
        raise gr.Error(str(exc)) from exc
    pronunciation_seconds = time.perf_counter() - pronunciation_started
    pronunciation_hits, pronunciation_preview = pronunciation_summary(applied_pronunciations)

    source_segments = split_sentences(text)
    target_language = "en" if detected == "zh" else "zh-CN"
    translation_task = None
    translation_started_at = None

    def start_translation_task():
        nonlocal translation_task, translation_started_at
        if make_translation and translation_task is None:
            translation_started_at = time.perf_counter()
            translation_task = asyncio.create_task(
                translate_segments_fast(source_segments, target_language, translate_backend)
            )

    tts_started = time.perf_counter()
    backend_voice_key = f"{tts_backend}:{voice}"
    backend_rate_key = rate if tts_backend == "edge" else f"speed={_melotts_speed(rate_value):.3f}"
    cache_key = _audio_cache_key(tts_text, backend_voice_key, backend_rate_key, pitch, volume)
    raw_boundaries = _load_audio_cache(cache_key, mp3_path)
    cache_hit = raw_boundaries is not None

    if cache_hit:
        start_translation_task()

    if raw_boundaries is None:
        if tts_backend == "melo":
            if not _melotts_importable():
                raise gr.Error(
                    "未安装 MeloTTS 本地后端。请先执行 pip install -r requirements-melotts.txt，"
                    "再运行 python setup_melotts.py。"
                )
            start_translation_task()
            wav_path = job_dir / "speech_melo.wav"
            try:
                duration = await asyncio.to_thread(
                    _melotts_synthesize_sync,
                    tts_text, voice, wav_path, mp3_path, _melotts_speed(rate_value),
                )
            except Exception as exc:
                if translation_task and not translation_task.done():
                    translation_task.cancel()
                raise gr.Error(f"MeloTTS 本地生成失败：{exc}") from exc
            raw_boundaries = _estimated_boundaries_from_duration(source_segments, duration)
        else:
            communicate = edge_tts.Communicate(
                text=tts_text,
                voice=voice,
                rate=rate,
                pitch=pitch,
                volume=volume,
                boundary="SentenceBoundary",
                proxy=EDGE_TTS_PROXY,
            )
            raw_boundaries = []
            try:
                with mp3_path.open("wb") as audio_file:
                    async for chunk in communicate.stream():
                        if chunk["type"] == "audio":
                            audio_file.write(chunk["data"])
                            start_translation_task()
                        elif chunk["type"] == "SentenceBoundary":
                            raw_boundaries.append(
                                {
                                    "start": chunk["offset"] / 10_000_000,
                                    "end": (chunk["offset"] + chunk["duration"]) / 10_000_000,
                                    "spoken": chunk.get("text", ""),
                                }
                            )
            except Exception:
                if translation_task and not translation_task.done():
                    translation_task.cancel()
                raise
            if not raw_boundaries:
                estimated_seconds = max(2.0, len(text) / 5.0)
                raw_boundaries = [{"start": 0.0, "end": estimated_seconds, "spoken": tts_text}]

        if not mp3_path.exists() or mp3_path.stat().st_size == 0:
            raise gr.Error("没有生成到音频，请检查所选 TTS 后端、依赖或网络设置。")
        _save_audio_cache(cache_key, mp3_path, raw_boundaries)

    # Defensive fallback: an unusual stream may contain no audio packet callback
    # before completion; still start subtitle translation after TTS completes.
    start_translation_task()

    tts_seconds = time.perf_counter() - tts_started
    original_for_boundaries = _group_segments_to_count(source_segments, len(raw_boundaries))
    cues = [
        {
            "start": float(boundary["start"]),
            "end": float(boundary["end"]),
            "text": original_for_boundaries[index] or text,
        }
        for index, boundary in enumerate(raw_boundaries)
    ]
    write_srt(cues, original_srt_path)

    # First yield: the user can listen/download immediately. The ZIP may follow
    # shortly after; slow translation no longer blocks the core TTS experience.
    cache_label = "缓存命中" if cache_hit else ("本地生成" if tts_backend == "melo" else "在线生成")
    early_meta = (
        f"{len(text)} 字符 · {len(cues)} 个字幕段 · TTS {cache_label} · "
        f"后端 {'MeloTTS' if tts_backend == 'melo' else 'Edge-TTS'} · 纠音 {pronunciation_hits} 处 · {html.escape(pronunciation_provider)}"
    )
    yield (
        str(mp3_path),
        str(mp3_path),
        None,
        _status_html(
            "✅ MP3 已就绪，可立即试听或下载；完整字幕包正在整理……",
            tts_seconds=tts_seconds,
            meta=early_meta,
        ),
    )

    translation_seconds = 0.0
    translation_ok = True
    translation_provider = "未调用"
    translation_failures = 0
    translated_segments = list(source_segments)

    if make_translation and translation_task is not None:
        try:
            if translation_task.done():
                result = await translation_task
            else:
                result = await asyncio.wait_for(
                    asyncio.shield(translation_task),
                    timeout=max(0.05, TRANSLATE_GRACE_AFTER_TTS),
                )
            (
                translated_segments,
                translation_ok,
                translation_seconds,
                translation_provider,
                translation_failures,
            ) = result
        except (asyncio.TimeoutError, asyncio.CancelledError):
            if not translation_task.done():
                translation_task.cancel()
            translation_seconds = (
                time.perf_counter() - translation_started_at if translation_started_at else 0.0
            )
            translation_ok = False
            translation_provider = "极速模式超时"
            translation_failures = len(source_segments)
            translated_segments = list(source_segments)

    cue_originals = [cue["text"] for cue in cues]
    translated_for_boundaries = _group_segments_to_count(translated_segments, len(cues))
    if detected == "zh":
        zh_texts, en_texts = cue_originals, translated_for_boundaries
    else:
        en_texts, zh_texts = cue_originals, translated_for_boundaries
    write_srt([{**cue, "text": value} for cue, value in zip(cues, zh_texts)], zh_srt_path)
    write_srt([{**cue, "text": value} for cue, value in zip(cues, en_texts)], en_srt_path)

    package_started = time.perf_counter()
    metadata = {
        "app": APP_NAME,
        "version": APP_VERSION,
        "job_id": job_id,
        "tts_backend": tts_backend,
        "voice": voice,
        "style": style,
        "rate": rate,
        "pitch": pitch,
        "volume": volume,
        "melotts_speed": round(_melotts_speed(rate_value), 3) if tts_backend == "melo" else None,
        "melotts_pitch_volume_note": "MeloTTS 当前仅映射语速；音调/音量参数不直接生效" if tts_backend == "melo" else None,
        "source_language": detected,
        "audio_cache_hit": cache_hit,
        "translation_requested": bool(make_translation),
        "translation_backend_requested": translate_backend if make_translation else None,
        "translation_provider_used": translation_provider if make_translation else None,
        "translation_failed_segments": translation_failures if make_translation else 0,
        "translation_ok": bool(translation_ok) if make_translation else None,
        "pronunciation_mode": pronunciation_mode if detected == "zh" else "off",
        "pronunciation_provider": pronunciation_provider,
        "pronunciation_correction_hits": pronunciation_hits,
        "pronunciation_corrections": applied_pronunciations,
        "tts_text_differs_from_original": tts_text != text,
        "subtitle_cues": len(cues),
        "input_characters": len(text),
        "timing_seconds": {
            "pronunciation": round(pronunciation_seconds, 3),
            "tts_ready": round(tts_seconds, 3),
            "translation": round(translation_seconds, 3),
        },
    }
    meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    create_zip([mp3_path, zh_srt_path, en_srt_path, original_srt_path, meta_path], zip_path)
    package_seconds = time.perf_counter() - package_started
    total_seconds = time.perf_counter() - total_started

    warnings: list[str] = []
    if make_translation and not translation_ok:
        warnings.append(
            "⚠️ MP3 已优先完成。双语翻译未在极速等待窗口内完成，未完成字幕保留原文；"
            "如需稳定双语字幕，建议安装 Argos 本地模型。"
        )
    title = "<br>".join(warnings) if warnings else "✅ MP3 与完整 ZIP 均已生成。"
    final_meta = (
        f"{len(text)} 字符 · {len(cues)} 个字幕段 · 纠音 {pronunciation_hits} 处"
        f"（{html.escape(pronunciation_preview)}） · {html.escape(pronunciation_provider)} · "
        f"翻译：{html.escape(translation_provider)} · 后端：{'MeloTTS' if tts_backend == 'melo' else 'Edge-TTS'} · {voice}"
    )
    yield (
        str(mp3_path),
        str(mp3_path),
        str(zip_path),
        _status_html(
            title,
            total_seconds=total_seconds,
            tts_seconds=tts_seconds,
            translation_seconds=translation_seconds,
            package_seconds=package_seconds,
            meta=final_meta,
        ),
    )


# Pre-build the generic pinyin -> monophonic-anchor index during app startup,
# so the first generation request does not pay this cost.
if PYPINYIN_AVAILABLE:
    try:
        _anchor_index()
    except Exception:
        pass

# Optional warm-up. Disabled by default so the lightweight Edge-TTS startup path
# stays unchanged; enable MELOTTS_PRELOAD=true after installing MeloTTS.
if MELOTTS_PRELOAD and _melotts_importable():
    threading.Thread(
        target=lambda: _get_melotts_model("ZH"),
        name="melotts-preload",
        daemon=True,
    ).start()

CSS = r"""
html, body { background: #f7f8fa; }
.gradio-container {
    width: 100% !important;
    max-width: none !important;
    padding: 18px 20px 28px !important;
}
#app-shell {
    width: min(1420px, calc(100vw - 40px)) !important;
    max-width: 1420px !important;
    margin: 0 auto !important;
    gap: 14px !important;
}
#app-header {
    padding: 2px 2px 4px 2px;
}
#app-header h1 { margin: 0 0 4px 0; font-size: 26px; }
#app-header p { margin: 2px 0; opacity: .76; }
#main-row {
    gap: 16px !important;
    align-items: stretch !important;
}
#control-panel, #result-panel {
    border: 1px solid rgba(0,0,0,.09);
    border-radius: 14px;
    background: white;
    padding: 15px !important;
    box-shadow: 0 4px 20px rgba(0,0,0,.035);
    min-width: 0 !important;
}
#control-panel { gap: 12px !important; }
#result-panel { gap: 12px !important; }
#text-input textarea {
    min-height: 280px !important;
    max-height: 42vh !important;
    line-height: 1.65 !important;
}
#import-row {
    gap: 10px !important;
    align-items: center !important;
    min-height: 38px;
}
#import-file-btn {
    flex: 0 0 auto !important;
    min-width: 170px !important;
}
#import-status {
    min-width: 0 !important;
    flex: 1 1 auto !important;
}
.import-status {
    font-size: 12px;
    opacity: .68;
    line-height: 1.45;
    padding: 2px 0;
}
.import-status.success { opacity: .82; }
#generate-btn {
    min-height: 50px;
    font-size: 17px;
    font-weight: 650;
    border-radius: 10px;
}
#result-files { gap: 10px !important; }
#package-note { margin: -2px 2px 2px; font-size: 12px; opacity: .66; }
#package-note p { margin: 0 !important; }
#result-panel .file-preview { min-height: 68px !important; }
#status-output { margin-top: 2px; }
.status-card {
    border-radius: 10px;
    border: 1px solid rgba(0,0,0,.08);
    background: rgba(0,0,0,.018);
    padding: 12px 14px;
}
.status-title { font-size: 14px; margin-bottom: 9px; }
.metric-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 7px;
}
.metric-grid > div {
    display: flex;
    flex-direction: column;
    padding: 8px 9px;
    border-radius: 8px;
    background: white;
    border: 1px solid rgba(0,0,0,.06);
}
.metric-grid b { font-size: 12px; opacity: .64; font-weight: 500; }
.metric-grid span { font-size: 16px; font-weight: 650; margin-top: 2px; }
.status-meta { margin-top: 8px; font-size: 12px; opacity: .68; }
.footer-note { opacity: .7; font-size: 12px; padding: 0 3px; }
@media (max-width: 1050px) {
    #app-shell { width: min(920px, calc(100vw - 24px)) !important; }
    #main-row { flex-direction: column !important; }
    #control-panel, #result-panel { width: 100% !important; }
    #text-input textarea { min-height: 230px !important; }
}
@media (max-width: 650px) {
    .gradio-container { padding: 10px 8px 18px !important; }
    #app-shell { width: calc(100vw - 16px) !important; }
    #control-panel, #result-panel { padding: 11px !important; border-radius: 10px; }
    .metric-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
"""


with gr.Blocks(
    title=APP_NAME,
    fill_width=True,
    delete_cache=(3600, max(3600, RETENTION_HOURS * 3600)),
) as demo:
    with gr.Column(elem_id="app-shell"):
        gr.Markdown(
            f"""
# 🎙️ Light TTS Studio <small>v{APP_VERSION}</small>
**手动输入 / TXT / Markdown → MP3 + 双语字幕完整包**  ·  Edge-TTS / MeloTTS 可切换 · CPU 可部署 · 无需 TTS API Key
""",
            elem_id="app-header",
        )

        with gr.Row(elem_id="main-row", equal_height=True):
            with gr.Column(scale=11, min_width=520, elem_id="control-panel"):
                text_input = gr.Textbox(
                    label="朗读文本",
                    placeholder="输入中文或英文文本，或点击下方按钮导入 TXT / Markdown……",
                    lines=10,
                    max_lines=24,
                    value="人工智能正在快速改变我们的工作方式。欢迎使用轻量文字转语音工具。",
                    elem_id="text-input",
                )

                with gr.Row(elem_id="import-row"):
                    import_file_btn = gr.UploadButton(
                        "📄 导入 TXT / MD",
                        file_types=[".txt", ".text", ".md", ".markdown", ".log"],
                        file_count="single",
                        type="filepath",
                        variant="secondary",
                        size="sm",
                        min_width=170,
                        elem_id="import-file-btn",
                    )
                    import_status = gr.HTML(
                        '<div class="import-status">支持 TXT / Markdown；导入后会填入上方文本框，可继续手动编辑。</div>',
                        elem_id="import-status",
                    )

                with gr.Row():
                    tts_backend = gr.Dropdown(
                        choices=TTS_BACKEND_CHOICES,
                        value="edge",
                        label="TTS 后端",
                        scale=1,
                        info="Edge-TTS 在线免 Key；MeloTTS 本地 CPU，首次使用需安装模型依赖。",
                    )
                    voice = gr.Dropdown(
                        choices=VOICE_CHOICES,
                        value="zh-CN-XiaoxiaoNeural",
                        label="音色",
                        scale=1,
                    )
                    style = gr.Dropdown(
                        choices=list(STYLE_PRESETS.keys()),
                        value="标准",
                        label="朗读风格",
                        scale=1,
                    )

                with gr.Row():
                    source_language = gr.Radio(
                        choices=["自动判断", "中文", "英文"],
                        value="自动判断",
                        label="原文语言",
                        scale=1,
                    )
                    make_translation = gr.Checkbox(
                        value=True,
                        label="完整 ZIP 中生成中英双语字幕",
                        scale=1,
                    )

                with gr.Accordion("高级设置", open=False):
                    pronunciation_mode = gr.Dropdown(
                        choices=PRONUNCIATION_MODE_CHOICES,
                        value="auto",
                        label="中文发音纠正",
                        info="Edge-TTS 使用上下文 G2P + 同音锚点；MeloTTS 直接使用其内置中文 G2P，仅保留你的自定义替换。字幕始终保持原文。",
                    )
                    pronunciation_custom = gr.Textbox(
                        label="自定义发音替换（可选）",
                        placeholder="仅在自动纠音仍不理想时填写：原词=朗读替代词\n例如：特殊人名=同音替代",
                        lines=3,
                        max_lines=8,
                        info="这是兜底能力，不再要求提前维护大词典；自定义规则优先于自动纠音。",
                    )
                    translate_backend = gr.Dropdown(
                        choices=TRANSLATE_BACKEND_CHOICES,
                        value=TRANSLATE_BACKEND,
                        label="字幕翻译引擎",
                        info="自动模式优先使用已安装的 Argos 本地模型，否则使用免 Key 在线翻译。",
                    )
                    with gr.Row():
                        rate = gr.Slider(-30, 50, value=0, step=1, label="额外语速 %")
                        pitch = gr.Slider(-30, 30, value=0, step=1, label="额外音调 Hz")
                        volume = gr.Slider(-30, 30, value=0, step=1, label="额外音量 %")

                generate_btn = gr.Button(
                    "🚀 生成语音与完整包",
                    variant="primary",
                    elem_id="generate-btn",
                )

            with gr.Column(scale=9, min_width=440, elem_id="result-panel"):
                audio_output = gr.Audio(
                    label="语音预览",
                    type="filepath",
                )

                with gr.Row(elem_id="result-files"):
                    mp3_file = gr.File(label="🎵 下载 MP3", scale=1)
                    zip_file = gr.File(label="📦 下载完整包 ZIP", scale=1)

                gr.Markdown(
                    "完整 ZIP 内含 `speech.mp3`、中文字幕、English SRT、原文 SRT 与生成信息。",
                    elem_id="package-note",
                )

                status = gr.HTML(
                    '<div class="status-card">等待生成……</div>',
                    elem_id="status-output",
                )

        gr.HTML(
            """
<div class="footer-note">
说明：v1.6 支持 Edge-TTS / MeloTTS 后端切换；相同文本/后端/音色/参数会命中本地音频缓存。Edge-TTS 保留上下文纠音层；MeloTTS 使用其内置中文 G2P。MeloTTS 当前将朗读风格中的语速映射到 speed，音调/音量不直接生效。
</div>
"""
        )

    tts_backend.change(
        fn=update_voice_choices,
        inputs=[tts_backend],
        outputs=[voice],
        api_name=False,
    )

    import_file_btn.upload(
        fn=import_text_file,
        inputs=[import_file_btn],
        outputs=[text_input, import_status],
        api_name="import_text_file",
    )

    generate_btn.click(
        fn=synthesize,
        inputs=[
            text_input,
            tts_backend,
            voice,
            style,
            rate,
            pitch,
            volume,
            source_language,
            make_translation,
            pronunciation_mode,
            pronunciation_custom,
            translate_backend,
        ],
        outputs=[
            audio_output,
            mp3_file,
            zip_file,
            status,
        ],
        api_name="generate_tts",
    )


if __name__ == "__main__":
    demo.queue(default_concurrency_limit=GRADIO_CONCURRENCY).launch(
        server_name=HOST,
        server_port=PORT,
        share=SHARE,
        show_error=True,
        footer_links=[],
        run_history=False,
        css=CSS,
    )
