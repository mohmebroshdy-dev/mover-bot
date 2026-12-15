#!/usr/bin/env bash
# تشغيل/فحص/إعادة تشغيل البوت كعملية منفصلة في الخلفية.
#   scripts/run_bot.sh status | start | restart | stop
set -uo pipefail
cd "$(dirname "$0")/.."
mkdir -p data
PIDFILE=data/bot.pid

find_pid() {
  pgrep -f "python3 mover_bot.py" | head -1
}

case "${1:-status}" in
  status)
    pid=$(find_pid || true)
    if [ -n "${pid:-}" ]; then echo "running pid $pid"; exit 0; fi
    echo "stopped"; exit 1 ;;
  start)
    pid=$(find_pid || true)
    if [ -n "${pid:-}" ]; then echo "already running pid $pid"; exit 0; fi
    set -a; [ -f .env ] && . ./.env; set +a
    : "${BOT_TOKEN:?BOT_TOKEN missing}"
    ( setsid python3 mover_bot.py >> bot.log 2>&1 < /dev/null & )
    sleep 4
    pid=$(find_pid || true)
    if [ -n "${pid:-}" ]; then echo "$pid" > "$PIDFILE"; echo "started pid $pid"; else echo "FAILED to start"; tail -20 bot.log; exit 1; fi ;;
  stop)
    pkill -f "python3 mover_bot.py" && echo "stopped" || echo "not running"
    rm -f "$PIDFILE" ;;
  restart)
    "$0" stop; sleep 1; "$0" start ;;
  *) echo "usage: $0 status|start|stop|restart" >&2; exit 2 ;;
esac
