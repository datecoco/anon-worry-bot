#!/usr/bin/env bash
# 봇이 꺼져 있으면 켜 주는 스크립트예요. 여러 번 실행해도 안전해요. (이미 켜져 있으면 아무것도 안 해요)
cd "$(dirname "$0")" || exit 1
ROOT="$(pwd -P)"
PY=".venv/bin/python"
LOG_DIR="logs"
LOG_FILE="$LOG_DIR/bot.log"
PID_FILE="$LOG_DIR/bot.pid"

# 이 프로젝트의 run.sh / bot.py 프로세스인지 확인해요 (다른 파이썬 프로세스는 무시)
is_ours() {
  local pid="$1"
  [ -d "/proc/$pid" ] || return 1
  [ "$(readlink "/proc/$pid/cwd" 2>/dev/null)" = "$ROOT" ] || return 1
  # 인자(argv) 중 정확히 run.sh / bot.py 인 것만 인정해요 (긴 문장 속 단어는 무시)
  tr '\0' '\n' < "/proc/$pid/cmdline" 2>/dev/null | head -n 3 | grep -Eq '^(\./|.*/)?(run\.sh|bot\.py)$'
}

is_running() {
  local pid
  # 1) PID 파일 (프로세스가 사라진 낡은 파일이면 무시해요)
  if [ -f "$PID_FILE" ]; then
    pid="$(cat "$PID_FILE" 2>/dev/null)"
    case "$pid" in ''|*[!0-9]*) ;; *) is_ours "$pid" && return 0 ;; esac
  fi
  # 2) PID 파일이 없어도 직접 실행한 run.sh 가 있는지 찾아봐요
  for pid in $(pgrep -f '(run\.sh|bot\.py)' 2>/dev/null); do
    is_ours "$pid" && return 0
  done
  return 1
}

if is_running; then
  echo "✅ 봇이 이미 켜져 있어요. 아무것도 하지 않을게요."
  exit 0
fi

# .venv 가 없거나 망가졌으면 다시 만들어요
if ! "$PY" -c "import sys" >/dev/null 2>&1; then
  echo "🌱 .venv 를 새로 만들게요. (잠깐 걸려요)"
  rm -rf .venv
  python3 -m venv .venv || { echo "❌ .venv 를 만들지 못했어요. python3 가 설치되어 있는지 확인해 주세요."; exit 1; }
  .venv/bin/pip install -q -r requirements.txt || { echo "❌ 패키지 설치에 실패했어요."; exit 1; }
fi

# 토큰이 없으면 안내만 하고 끝내요 (아무것도 실행하지 않아요)
"$PY" bot.py --check-token || exit $?

mkdir -p "$LOG_DIR"
nohup ./run.sh >> "$LOG_FILE" 2>&1 < /dev/null &
echo "$!" > "$PID_FILE"
echo "🚀 봇을 켰어요. 로그: $LOG_FILE"
