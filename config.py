"""설정값 모음. 토큰은 환경변수에서만 읽어요."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

TOKEN_ENV_NAME = "DISCORD_ANON_BOT_TOKEN"

# 데이터 저장 위치 (고민 번호, 채널 설정, 공감 번호만 들어가요. 작성자 정보는 없어요!)
DATA_DIR = Path(os.environ.get("ANON_BOT_DATA_DIR", BASE_DIR / "data"))
STATE_FILE = DATA_DIR / "state.json"

# 도배 방지 대기 시간(초)
WORRY_COOLDOWN_SECONDS = 60
EMPATHY_COOLDOWN_SECONDS = 15

# 글자 수 제한
WORRY_MAX_LENGTH = 1500
EMPATHY_MAX_LENGTH = 500

# 버튼 고정 custom_id (바꾸면 옛날 메시지의 버튼이 안 눌려요!)
CID_EMPATHY = "anonworry:empathy"
CID_NEW_WORRY = "anonworry:new_worry"
CID_GUIDE_NEW_WORRY = "anonworry:guide_new_worry"

EMPATHY_NOTICE = "조언 말고 공감만 남겨 주세요"

# 토큰이 없거나 잘못됐을 때 run.sh가 반복 재시작하지 않도록 쓰는 종료 코드
EXIT_TOKEN_PROBLEM = 2

MISSING_TOKEN_MESSAGE = (
    "🔑 봇 토큰이 아직 없어요!\n"
    f"   .env 파일에 {TOKEN_ENV_NAME}=봇토큰 형태로 넣어 주세요.\n"
    "   (.env.example 파일을 .env 로 복사해서 쓰면 돼요. 토큰 받는 법은 README.md 를 봐 주세요.)\n"
    "   토큰을 넣고 나서 다시 ./run.sh 를 실행해 주세요."
)

BAD_TOKEN_MESSAGE = (
    "🔑 토큰이 올바르지 않은 것 같아요.\n"
    "   Developer Portal 에서 Reset Token 으로 새 토큰을 받아 .env 에 다시 넣어 주세요."
)


def get_token() -> str:
    """환경변수에서 토큰을 읽어요. 없으면 빈 문자열."""
    return os.environ.get(TOKEN_ENV_NAME, "").strip()


# 서버 멤버 인텐트(입장 환영 카드용). 기본은 켜서 시도하고, 포털에서 꺼져 있으면 자동으로 끄고 다시 접속해요.
# 처음부터 끄고 싶으면 환경변수 ANON_BOT_MEMBERS_INTENT=off (또는 0/false/no)
MEMBERS_INTENT_ENV_NAME = "ANON_BOT_MEMBERS_INTENT"

MEMBERS_INTENT_OFF_WARNING = (
    "⚠️ 서버 멤버 인텐트(Server Members Intent)가 꺼져 있어서 입장 환영 카드는 잠시 꺼 둘게요. "
    "고민 기능과 슬래시 명령어는 그대로 동작해요. "
    "카드를 쓰려면 Developer Portal > Bot > Privileged Gateway Intents 에서 "
    "Server Members Intent 를 켜고 Save Changes 를 누른 뒤 봇을 다시 켜 주세요."
)


def members_intent_wanted() -> bool:
    """환경변수로 멤버 인텐트를 끌 수 있어요. 기본은 True."""
    value = os.environ.get(MEMBERS_INTENT_ENV_NAME, "").strip().lower()
    return value not in ("off", "0", "false", "no")
