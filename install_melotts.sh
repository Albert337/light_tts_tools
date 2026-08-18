#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
if [ -d .venv ]; then
  source .venv/bin/activate
fi
python -m pip install -r requirements-melotts.txt
python setup_melotts.py
printf '\nMeloTTS backend is ready. Restart app.py and choose “MeloTTS · 本地 CPU”.\n'
