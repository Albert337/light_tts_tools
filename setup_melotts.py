#!/usr/bin/env python3
"""Prepare the optional MeloTTS local backend.

Run after:
    pip install -r requirements-melotts.txt

This downloads UniDic data required by MeloTTS and warms the Chinese model once,
so the first request in the Gradio app does not pay the full model-load cost.
"""
from __future__ import annotations

import subprocess
import sys
import time


def main() -> int:
    print("[1/3] Checking MeloTTS import...")
    try:
        from melo.api import TTS
    except Exception as exc:
        print(f"MeloTTS is not ready: {exc}")
        print("Run: pip install -r requirements-melotts.txt")
        return 1

    print("[2/3] Downloading/validating UniDic data...")
    try:
        subprocess.run([sys.executable, "-m", "unidic", "download"], check=True)
    except Exception as exc:
        print(f"UniDic setup warning: {exc}")
        print("Chinese-only synthesis may still work; retry this command if MeloTTS reports dictionary errors.")

    print("[3/3] Warming Chinese MeloTTS model on CPU...")
    started = time.perf_counter()
    try:
        model = TTS(language="ZH", device="cpu")
        speakers = list(model.hps.data.spk2id.keys())
        print(f"MeloTTS ready. speakers={speakers}; load={time.perf_counter()-started:.2f}s")
    except Exception as exc:
        print(f"Model warm-up failed: {exc}")
        print("The model may require network access once to download checkpoints.")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
