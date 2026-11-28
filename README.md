# 🤫 쾌락주의 익명 고민봇

지친 사람들의 쉼터 **쾌락주의** 디스코드 클럽을 위한 익명 고민 봇이에요.

## 이 봇은 뭘 하나요?

- `/고민` → 입력창이 뜨고, 쓴 글이 **누가 썼는지 알 수 없게** `🤫 익명 고민 #N` 으로 올라가요.
- 글 아래 `💬 익명으로 공감하기` 버튼 → 그 글의 스레드에 `익명 공감 #k` 가 달려요.
- 글 아래 `🤫 나도 고민 올리기` 버튼 → `/고민` 과 같은 입력창이 떠요.
- `/고민방설정` (관리자 전용) → 고민이 올라올 채널을 정하고, 그 채널에 `고민 올리기` 버튼이 있는 안내 메시지를 올려요.
- 모든 안내/에러 답장은 **나에게만 보이는 메시지(ephemeral)** 예요.
- 버튼은 봇을 껐다 켜도, 옛날 글에서도 계속 눌러져요.

## 🔒 개인정보 (중요!)

이 봇은 **누가 고민을 썼는지 저장하지도, 기록하지도 않아요.**
유저 ID·이름·별명은 파일, 로그, 임베드, 스레드 이름 어디에도 남지 않아요.
도배 방지는 메모리 안에서만, 무작위 값(salt)을 섞어 해시한 값으로 잠깐 쓰고 봇을 끄면 사라져요.
저장되는 건 고민 번호, 글별 공감 번호, 고민방 채널 정보뿐이에요 (`data/state.json`).

## ⚠️ 토큰 경고

> **봇 토큰은 봇의 비밀번호예요.** 이게 새면 누구나 봇을 마음대로 조종할 수 있어요.
> - 토큰을 다른 사람에게 보여 주거나, 캡처/채팅/이슈에 붙여 넣지 마세요.
> - `.env` 파일은 **절대 깃허브에 올리지 마세요.** (`.gitignore` 에 이미 들어 있어요.)
> - 실수로 노출했다면 바로 Developer Portal 에서 **Reset Token** 을 눌러 새로 받으세요.

## 1. 디스코드 개발자 포털에서 봇 만들기

1. <https://discord.com/developers/applications> 에 접속해 로그인해요.
2. 오른쪽 위 **New Application** 을 눌러 이름(예: `익명 고민봇`)을 정하고 만들어요.
3. 왼쪽 메뉴 **Bot** 으로 가요.
4. **Reset Token** 을 눌러 토큰을 받고 복사해 둬요. (한 번만 보여요! 아직 어디에도 붙여 넣지 마세요.)
5. 같은 화면의 **Privileged Gateway Intents** 는 **전부 꺼 둬도 돼요.**
   이 봇은 슬래시 명령어와 버튼만 써서 *Message Content Intent* 가 필요 없어요.
6. 왼쪽 메뉴 **OAuth2 > URL Generator** 로 가요.
   - **Scopes**: `bot` 과 `applications.commands` 를 체크해요.
   - **Bot Permissions**: 아래를 체크해요.
     - View Channels
     - Send Messages
     - Create Public Threads
     - Send Messages in Threads
     - Embed Links
     - Read Message History
7. 맨 아래 **Generated URL** 을 복사해요.

## 2. 서버에 봇 초대하기

복사한 Generated URL 을 브라우저 주소창에 붙여 넣고, 봇을 넣을 서버(쾌락주의)를 골라 승인해요.
(서버 관리 권한이 있어야 해요.)

## 3. 설치

터미널에서 이 폴더로 이동한 뒤:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

`.env` 파일을 열어서 토큰을 붙여 넣어요 (따옴표 없이, 한 줄):

```
DISCORD_ANON_BOT_TOKEN=여기에_복사한_토큰
```

## 4. 실행

```bash
./run.sh
```

`./run.sh` 는 봇이 죽으면 10초 뒤 다시 켜 줘요. 끄려면 `Ctrl+C`.
토큰이 비어 있으면 안내 메시지만 보여 주고 바로 끝나요.

venv 파이썬으로 직접 실행하려면 (재시작 없이):

```bash
.venv/bin/python bot.py
```

## 5. 고민방 설정 (`/고민방설정`)

1. 봇이 온라인이 되면 디스코드에서 `/고민방설정` 을 입력해요.
   - 처음엔 명령어가 나타나기까지 **1분 정도** 걸릴 수 있어요. 안 보이면 디스코드를 새로고침(Ctrl+R)하거나, 조금 기다리거나, 초대 URL 로 다시 초대해 보세요.
2. `채널` 항목에서 고민이 올라올 채널을 골라요. (관리자/서버 관리 권한 필요)
3. 그 채널에 안내 메시지와 `고민 올리기` 버튼이 올라가요. 이제 `/고민` 이나 버튼으로 고민을 올릴 수 있어요!

채널을 바꾸고 싶으면 `/고민방설정` 을 다시 실행하면 돼요.

## 6. 테스트 (선택)

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python tests/run_tests.py
```

디스코드에 접속하지 않는 테스트라서 토큰 없이도 돌아가요.

## 봇이 꺼졌을 때 다시 켜는 법

박스를 업데이트하거나 재부팅하면 `run.sh` 프로세스도 같이 사라져서 봇이 꺼질 수 있어요.

### 직접 켜기

```bash
cd /workspace/anon-worry-bot   # 본인의 프로젝트 폴더로 바꿔 주세요
./ensure_running.sh
```

- 이미 켜져 있으면 "이미 켜져 있어요"라고 알려 주고 아무것도 하지 않아요. 여러 번 실행해도 안전해요.
- 꺼져 있으면 백그라운드로 켜요. 로그는 `logs/bot.log` 에 쌓여요. (터미널을 닫아도 계속 돌아가요)
- 토큰이 없으면 안내만 하고 켜지 않아요. `.env` 를 먼저 채워 주세요.
- 터미널에서 직접 지켜보며 쓰고 싶으면 `./run.sh` 를 실행하세요. 끄려면 `Ctrl+C` 를 누르면 돼요.

### 재부팅 후에 자동으로 켜기 (cron)

아래 내용은 **직접 등록해야 해요** (자동으로 등록되어 있지 않아요).

```bash
crontab -e
```

열린 편집기에 아래 두 줄을 붙여 넣고 저장하세요. 경로는 본인의 실제 경로로 바꿔 주세요. 이 박스에서는 `/workspace/anon-worry-bot/ensure_running.sh` 예요.

```cron
@reboot /workspace/anon-worry-bot/ensure_running.sh
*/5 * * * * /workspace/anon-worry-bot/ensure_running.sh
```

- 첫 줄: 재부팅될 때 한 번 켜요.
- 둘째 줄: 5분마다 확인해서 꺼져 있으면 다시 켜요 (안전망). 이미 켜져 있으면 아무 일도 안 해요.
- 컴퓨터에 cron 이 없을 수도 있어요. `crontab` 명령이 없다고 나오면 그냥 필요할 때 `./ensure_running.sh` 를 직접 실행하세요.

## 파일 구조

| 파일 | 역할 |
|---|---|
| `bot.py` | 시작점, 슬래시 명령어 |
| `views.py` | 입력창(모달)과 버튼 |
| `storage.py` | 번호/채널 저장 (JSON) |
| `cooldown.py` | 메모리 속 도배 방지 |
| `config.py` | 설정값 |
| `run.sh` | 자동 재시작 실행 스크립트 |
| `ensure_running.sh` | 꺼져 있으면 백그라운드로 켜 주는 스크립트 |
| `tests/` | 테스트 |
