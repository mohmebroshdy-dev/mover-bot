#!/usr/bin/env bash
# حفظ/استرجاع حالة البوت بين دورات GitHub Actions.
# التشفير في scripts/state_crypt.py (SecretBox موثّق) — مش openssl.
#   scripts/state.sh save     → state.enc
#   scripts/state.sh restore  → data/moverbot.sqlite3
set -euo pipefail
cd "$(dirname "$0")/.."

case "${1:-}" in
  save)    python3 scripts/state_crypt.py save ;;
  restore) python3 scripts/state_crypt.py restore ;;
  *) echo "usage: $0 save|restore" >&2; exit 2 ;;
esac
