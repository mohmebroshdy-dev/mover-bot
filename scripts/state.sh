#!/usr/bin/env bash
# حفظ/استرجاع حالة البوت (قاعدة البيانات) بين دورات GitHub Actions.
#   scripts/state.sh save     → state.enc
#   scripts/state.sh restore  → data/moverbot.sqlite3
set -euo pipefail
: "${STATE_KEY:?STATE_KEY مطلوب}"

case "${1:-}" in
  save)
    mkdir -p out
    if [ -f data/moverbot.sqlite3 ]; then
      python3 - <<'PY'
import sqlite3
src = sqlite3.connect("data/moverbot.sqlite3")
dst = sqlite3.connect("out/state.db")
with dst:
    src.backup(dst)
dst.close()
src.close()
PY
      tar -czf out/state.tgz -C out state.db
    else
      mkdir -p out && tar -czf out/state.tgz -C out .
    fi
    openssl enc -aes-256-cbc -pbkdf2 -salt -in out/state.tgz -out state.enc -pass env:STATE_KEY
    echo "state saved: $(stat -c%s state.enc) bytes"
    ;;
  restore)
    mkdir -p data
    if [ -z "${STATE_KEY:-}" ]; then
      echo "STATE_KEY مش موجود — هبدأ من جديد"
      exit 0
    fi
    if [ -f restore/state.enc ]; then
      openssl enc -d -aes-256-cbc -pbkdf2 -in restore/state.enc -out /tmp/state.tgz -pass env:STATE_KEY
      tar -xzf /tmp/state.tgz -C data
      if [ -f data/state.db ]; then
        rm -f data/moverbot.sqlite3 data/moverbot.sqlite3-wal data/moverbot.sqlite3-shm
        mv -f data/state.db data/moverbot.sqlite3
      fi
      echo "state restored"
    else
      echo "no previous state — starting fresh"
    fi
    ;;
  *)
    echo "usage: $0 save|restore" >&2
    exit 2
    ;;
esac
