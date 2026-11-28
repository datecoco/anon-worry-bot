#!/usr/bin/env bash
# 익명 고민봇 실행 스크립트: 죽으면 다시 켜 줘요. (끄려면 Ctrl+C)
cd "$(dirname "$0")" || exit 1

PY=".venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "🌱 .venv 가 아직 없어요. README.md 의 '3. 설치' 를 먼저 따라 해 주세요."
  exit 1
fi

# 토큰이 없으면 안내만 하고 끝내요 (무한 반복 방지)
"$PY" bot.py --check-token || exit $?

trap 'echo; echo "👋 봇을 종료할게요."; exit 0' INT TERM

while true; do
  "$PY" bot.py
  code=$?
  if [ "$code" -eq 2 ]; then
    echo "토큰 문제로 멈췄어요. 고친 뒤에 다시 ./run.sh 를 실행해 주세요."
    exit 2
  fi
  echo "⚠️ 봇이 멈췄어요 (종료 코드 $code). 10초 뒤에 다시 시작할게요..."
  sleep 10
done
