#!/usr/bin/env bash
# تشغيل البوت على جهازك
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
[ -f .env ] && set -a && . ./.env && set +a
python3 mover_bot.py
