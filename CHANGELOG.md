# Changelog

## v1.6.0

- Added switchable TTS backend: Edge-TTS / MeloTTS.
- Kept the existing Gradio UI, file import, translation, SRT, ZIP, cache, and pronunciation options.
- MeloTTS is optional and lazy-loaded on first use; models are cached in memory for later requests.
- MeloTTS Chinese uses its own G2P instead of the Edge-specific homophone-anchor workaround; explicit custom pronunciation replacements still work.
- MeloTTS output is converted from WAV to MP3 with system ffmpeg or the optional `imageio-ffmpeg` package.
- Sentence-level SRT timestamps for MeloTTS are estimated from final audio duration because MeloTTS does not expose Edge-style SentenceBoundary events.
- Audio cache keys now include the selected backend.

## v1.5.0

- Fast two-stage output: MP3 first, ZIP afterwards.
- Batched subtitle translation and shorter translation grace window.
- Audio cache.
- Context-sensitive pronunciation pipeline with optional g2pW.

## v1.6.1
- Windows `start.bat` no longer upgrades pip or runs `pip install` on every startup.
- Dependency import check skips all network installation after the first successful install.
- First-run installer retries the official PyPI index and then a configurable fallback mirror.
- Added `install_deps.bat` for explicit dependency installation and `start_no_install.bat` for fully offline startup after dependencies are ready.
- All Windows startup/install failures now `pause` instead of flashing closed.
- MeloTTS installer now preserves its error window and uses the same pip retry/mirror logic.
