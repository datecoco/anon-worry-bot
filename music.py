"""쉬는방 고전음악.

로컬 music/ 폴더의 곡만 섞어서 재생해요. (라디오/스트림은 쓰지 않아요)
- 사람만 있거나 방이 비어 있어도 계속 재생해요.
- 다른 봇(치히로, 오리뮤직 등)이 들어오면 바로 나가서 양보하고,
  그 봇이 나가면 잠깐 기다렸다가 다시 들어와요.

로그에는 에러 종류, 서버/채널 ID, 곡 파일명만 남겨요. 사람의 ID/이름/닉네임/멘션은 남기지 않아요.
"""
import asyncio
import importlib.metadata
import importlib.util
import logging
import os
import random
import shutil
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import discord

import config

log = logging.getLogger("anonworry.music")

REST_ROOM_KEYWORD = "쉬는방"
REJOIN_DELAY_SECONDS = 12  # 다른 봇이 나간 뒤 다시 들어오기 전 대기 (들락날락 방지)
BACKOFF_START_SECONDS = 5
BACKOFF_MAX_SECONDS = 300  # 재접속 간격 최대 5분
WATCHDOG_INTERVAL_SECONDS = 30  # 워치독 점검 간격
WATCHDOG_IDLE_LIMIT = 2  # 연결돼 있는데 소리가 없는 상태가 연속 이만큼이면(약 1분) 재생 재개
FREEZE_FACTOR = 3  # 점검 간격이 기대의 이만큼 이상이면 박스가 멈췄다 깨어난 것으로 봐요
STATUS_LOG_INTERVAL_SECONDS = 300  # 워치독이 살아 있다는 상태 로그 간격 (5분)
CLEANUP_PAUSE_SECONDS = 1.5  # 죽은 연결을 정리한 뒤 다시 접속하기 전 잠깐 쉬는 시간

# ---- 주기 입퇴장 스케줄 (한국 시간 고정 UTC+9, 서머타임 없음) ----
KST = timezone(timedelta(hours=9))
DEFAULT_CYCLE_MINUTES = 180   # 블록 길이: 하루(00:00 KST)부터 3시간씩
DEFAULT_ACTIVE_MINUTES = 175  # 블록 앞 2시간55분은 접속, 마지막 5분은 퇴장
CYCLE_ENV = "ANON_BOT_MUSIC_CYCLE"  # off 이면 스케줄 없이 항상 접속
CYCLE_MINUTES_ENV = "ANON_BOT_MUSIC_CYCLE_MINUTES"
ACTIVE_MINUTES_ENV = "ANON_BOT_MUSIC_ACTIVE_MINUTES"
_warned_invalid = set()  # 같은 잘못된 값은 경고를 한 번만
BOUNDARY_MAX_SLEEP_SECONDS = 30  # 경계 타이머가 한 번에 자는 최대 시간 (시계 점프/동결 대비)

MUSIC_DIR = config.BASE_DIR / "music"
FIRST_TRACK_FILENAME = "mendelssohn-violin-concerto-op64-allegro-hankyung.ogg"  # 서버별 첫 재생 곡


@dataclass(frozen=True)
class Track:
    filename: str
    title: str
    composer: str
    performer: str
    credit: str = ""  # CC BY 처럼 표시 의무가 있는 녹음의 라이선스 표기 (없으면 빈 문자열)

    @property
    def display(self) -> str:
        text = f"{self.composer} - {self.title} ({self.performer})"
        if self.credit:
            text += f" · {self.credit}"
        return text


PLAYLIST = (
    Track("mendelssohn-violin-concerto-op64-allegro-hankyung.ogg",
          "바이올린 협주곡 마단조 작품 64 1악장", "멘델스존",
          "Hankyung Arte Philharmonic",
          credit="녹음 CC BY 3.0 (https://creativecommons.org/licenses/by/3.0/), 편집됨(발췌·페이드인/아웃·음량 보정)"),
    Track("vivaldi-spring-allegro-modena.opus",
          "사계 '봄' 1악장 Allegro RV 269", "비발디", "The Modena Chamber Orchestra"),
    Track("mozart-eine-kleine-nachtmusik-allegro-k525.opus",
          "아이네 클라이네 나흐트무지크 1악장 K.525", "모차르트", "Musopen 등재 녹음 (European Archive)"),
    Track("tchaikovsky-pathetique-theme-musopen.opus",
          "교향곡 6번 '비창' 1악장 제2주제", "차이콥스키", "Musopen"),
    Track("bach-air-on-the-g-string-usaf-strings.opus",
          "관현악 모음곡 3번 아리아 (G선상의 아리아) BWV 1068", "바흐",
          "United States Air Force Band, Air Force Strings"),
    Track("beethoven-symphony5-allegro-con-brio-musopen.opus",
          "교향곡 5번 '운명' 1악장", "베토벤", "Skidmore College orchestra (Musopen)"),
    Track("mozart-symphony40-molto-allegro-musopen.opus",
          "교향곡 40번 1악장 Molto allegro K.550", "모차르트", "Musopen Symphony"),
    Track("strauss-blue-danube-european-archive.opus",
          "아름답고 푸른 도나우", "요한 슈트라우스 2세", "Musopen 등재 녹음 (European Archive)"),
    Track("brahms-symphony4-allegro-non-troppo-musopen.opus",
          "교향곡 4번 1악장", "브람스", "Musopen Symphony Orchestra"),
    Track("dvorak-symphony9-largo-musopen.opus",
          "교향곡 9번 '신세계로부터' 2악장 Largo", "드보르자크", "Musopen"),
    Track("grieg-peer-gynt-morning-mood-musopen.opus",
          "페르 귄트 모음곡 1번 '아침'", "그리그",
          "Musopen Symphony Orchestra (Czech National Symphony Orchestra)"),
    Track("smetana-vltava-musopen.opus",
          "나의 조국 중 '몰다우' (발췌)", "스메타나", "Musopen Symphony Orchestra"),
)


def load_playlist(music_dir=MUSIC_DIR) -> list:
    """폴더에 실제로 있는 곡만 돌려줘요. 폴더가 없으면 빈 목록."""
    d = Path(music_dir)
    if not d.is_dir():
        return []
    return [t for t in PLAYLIST if (d / t.filename).is_file()]


def now_kst() -> datetime:
    return datetime.now(KST)


def _to_kst(now: datetime) -> datetime:
    """시간대가 없는 값은 한국 시간으로 보고, 있는 값(UTC 등)은 한국 시간으로 바꿔요."""
    return now.replace(tzinfo=KST) if now.tzinfo is None else now.astimezone(KST)


def cycle_minutes() -> tuple:
    """(블록 분, 접속 분). 환경변수를 호출 시점에 읽어요.

    잘못된 값(숫자 아님, 0 이하, 접속>=블록, 블록이 1440 의 약수가 아님)이면
    둘 다 기본값(180/175)으로 되돌리고 WARNING 을 같은 값에 대해 한 번만 남겨요.
    """
    raw_c = os.environ.get(CYCLE_MINUTES_ENV, "").strip()
    raw_a = os.environ.get(ACTIVE_MINUTES_ENV, "").strip()
    if not raw_c and not raw_a:
        return DEFAULT_CYCLE_MINUTES, DEFAULT_ACTIVE_MINUTES
    try:
        c = int(raw_c) if raw_c else DEFAULT_CYCLE_MINUTES
        a = int(raw_a) if raw_a else DEFAULT_ACTIVE_MINUTES
        if c <= 0 or a <= 0 or a >= c or 1440 % c != 0:
            raise ValueError
    except ValueError:
        key = (raw_c, raw_a)
        if key not in _warned_invalid:
            _warned_invalid.add(key)
            log.warning("%s/%s 값이 잘못돼서 기본값(%d분/%d분)을 써요 "
                        "(블록은 1440 의 약수, 0 < 접속 < 블록 이어야 해요)",
                        CYCLE_MINUTES_ENV, ACTIVE_MINUTES_ENV,
                        DEFAULT_CYCLE_MINUTES, DEFAULT_ACTIVE_MINUTES)
        return DEFAULT_CYCLE_MINUTES, DEFAULT_ACTIVE_MINUTES
    return c, a


def format_minutes(m: int) -> str:
    """분을 '2시간55분' / '5분' / '3시간' 처럼 보여줘요."""
    h, r = divmod(int(m), 60)
    return (f"{h}시간" if h else "") + (f"{r}분" if r or not h else "")


def voice_window(now: datetime) -> tuple:
    """(접속 중인지, 다음 전환 시각(KST)). 순수 함수예요 (설정은 환경변수에서 읽어요).

    한국 시간 00:00 부터 블록(기본 3시간): 앞 175분 접속, 마지막 5분 퇴장.
    (예: 접속 00:00-02:55, 퇴장 02:55-03:00, 접속 03:00-05:55 … / 경계 시각 자체는 새 구간에 속해요)
    """
    cyc, act = cycle_minutes()
    k = _to_kst(now)
    midnight = k.replace(hour=0, minute=0, second=0, microsecond=0)
    offset = (k - midnight) % timedelta(minutes=cyc)
    block_start = k - offset
    if offset < timedelta(minutes=act):
        return True, block_start + timedelta(minutes=act)
    return False, block_start + timedelta(minutes=cyc)


def next_join_time(now: datetime) -> datetime:
    """지금 이후 처음으로 접속이 시작되는 시각(KST). 접속 중이면 다음 블록의 시작이에요."""
    cyc, act = cycle_minutes()
    active, change = voice_window(now)
    return change + timedelta(minutes=cyc - act) if active else change


def cycle_enabled() -> bool:
    return os.environ.get(CYCLE_ENV, "").strip().lower() != "off"


def hhmm(dt: datetime) -> str:
    return _to_kst(dt).strftime("%H:%M")


class ShufflePlaylist:
    """다 들으면 다시 섞어요. 곡이 2개 이상이면 직전 곡이 바로 또 나오지 않아요.

    처음 만들 때의 첫 바퀴는 first_filename 곡으로 시작하고 나머지만 섞어요. (그 곡이 없으면 그냥 섞기)
    """

    def __init__(self, tracks, rng=None, first_filename=FIRST_TRACK_FILENAME):
        self.tracks = list(tracks)
        self._rng = rng or random.Random()
        self._queue = []
        self._last = None
        self._first_filename = first_filename
        self._started = False

    def _first_track(self) -> Optional[Track]:
        for t in self.tracks:
            if t.filename == self._first_filename:
                return t
        return None

    def next(self) -> Optional[Track]:
        if not self.tracks:
            return None
        if not self._queue:
            opener = None if self._started else self._first_track()
            self._started = True
            if opener is not None:
                rest = [t for t in self.tracks if t != opener]
                self._rng.shuffle(rest)
                self._queue = [opener] + rest
            else:
                self._queue = self.tracks[:]
                self._rng.shuffle(self._queue)
                if len(self._queue) > 1 and self._queue[0] == self._last:
                    self._queue.append(self._queue.pop(0))
        self._last = self._queue.pop(0)
        return self._last


def decide_occupancy(humans: int, other_bots: int, self_connected: bool) -> str:
    """방 상황을 보고 할 일을 정해요: "play" / "leave" / "stay".

    - 다른 봇이 있으면: 내가 들어가 있으면 "leave", 아니면 "stay"(들어가지 않고 기다려요)
    - 다른 봇이 없으면: 사람이 있든 없든 "play" (사람 출입은 음악을 멈추지 않아요)
    humans 는 지금은 결과에 영향이 없지만, 규칙을 한눈에 보이게 남겨 뒀어요.
    """
    if other_bots > 0:
        return "leave" if self_connected else "stay"
    return "play"


def decide_watchdog(other_bots: int, has_vc: bool, connected: bool, busy: bool, idle_ticks: int) -> str:
    """워치독 점검 결과: "yield" / "reconnect" / "resume" / "wait" / "ok".

    - yield: 다른 봇이 방에 있어요 — 아무것도 하지 않고 양보해요
    - reconnect: 음성 연결이 없거나 죽었어요 (voice_client 가 있어도 is_connected 가 False)
    - resume: 연결은 됐는데 연속으로 재생이 멈춰 있어요 (idle_ticks 는 이번 점검 전까지의 연속 횟수)
    - wait: 재생이 멈춘 걸 처음 봤어요 — 한 번 더 지켜봐요
    - ok: 정상
    """
    if other_bots > 0:
        return "yield"
    if not has_vc or not connected:
        return "reconnect"
    if busy:
        return "ok"
    return "resume" if idle_ticks + 1 >= WATCHDOG_IDLE_LIMIT else "wait"


def detect_freeze(mono_elapsed: float, wall_elapsed: float,
                  expected: float = WATCHDOG_INTERVAL_SECONDS, factor: float = FREEZE_FACTOR) -> Optional[float]:
    """점검 간격이 비정상적으로 길었으면 실제 경과 초, 정상이면 None.

    monotonic 시계는 VM 이 멈춰 있던 동안 가지 않지만 time.time 은 계속 가요.
    둘 중 큰 쪽이 expected * factor 이상이면 "멈췄다 깨어났다(또는 루프가 오래 막혔다)"고 봐요.
    시계가 뒤로 가는 경우(음수)는 무시해요.
    """
    elapsed = max(mono_elapsed, wall_elapsed)
    return elapsed if elapsed >= expected * factor else None


def _log_task_result(task, what: str):
    """백그라운드 태스크가 예외로 끝나면 에러 종류만 로그로 남겨요 (사람 정보 없음)."""
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        log.error("백그라운드 작업 오류: %s (작업 %s)", type(exc).__name__, what)


def spawn(coro, what: str):
    """asyncio.ensure_future + 예외 로깅 콜백."""
    task = asyncio.ensure_future(coro)
    task.add_done_callback(lambda t, w=what: _log_task_result(t, w))
    return task


def count_members(members, self_id) -> tuple:
    """(사람 수, 나 말고 다른 봇 수)"""
    humans = others = 0
    for m in members:
        if m.id == self_id:
            continue
        if m.bot:
            others += 1
        else:
            humans += 1
    return humans, others


def find_voice_channel(guild):
    """이름에 '쉬는방'이 들어 있는 음성 채널 (이모지/장식 무시). 없으면 None."""
    for ch in getattr(guild, "channels", []):
        if isinstance(ch, (discord.VoiceChannel, discord.StageChannel)) and REST_ROOM_KEYWORD in ch.name:
            return ch
    return None


def missing_environment(music_dir=MUSIC_DIR) -> Optional[str]:
    """재생에 필요한 게 빠져 있으면 한국어 안내문, 괜찮으면 None."""
    if shutil.which("ffmpeg") is None:
        return "ffmpeg 가 없어서 쉬는방 음악은 쉬고 있어요. (sudo apt install ffmpeg 로 설치해 주세요)"
    if importlib.util.find_spec("nacl") is None:
        return "PyNaCl 이 없어서 쉬는방 음악은 쉬고 있어요. (.venv/bin/pip install -r requirements.txt)"
    if not load_playlist(music_dir):
        return "music 폴더에 곡이 없어서 쉬는방 음악은 쉬고 있어요."
    return None


def davey_warning(version_lookup=importlib.metadata.version) -> Optional[str]:
    """davey 가 없거나 0.2 이상이면 한국어 경고문(음악은 멈추지 않음), 괜찮으면 None."""
    try:
        version = version_lookup("davey")
    except importlib.metadata.PackageNotFoundError:
        return "davey 가 없어서 음성 암호화(DAVE)가 안 될 수 있어요. (.venv/bin/pip install -r requirements.txt)"
    try:
        major_minor = tuple(int(x) for x in version.split(".")[:2])
    except ValueError:
        return None  # 알 수 없는 버전 표기는 경고하지 않아요
    if major_minor >= (0, 2):
        return (
            f"davey {version} 은 discord.py 2.7.1 과 같이 쓰면 소리가 안 날 수 있어요. "
            "(.venv/bin/pip install -r requirements.txt 로 davey 0.1.x 로 맞춰 주세요)"
        )
    return None


def missing_permissions(channel) -> list:
    perms = channel.permissions_for(channel.guild.me)
    return [
        label
        for label, ok in {
            "View Channels (채널 보기)": perms.view_channel,
            "Connect (연결)": perms.connect,
            "Speak (말하기)": perms.speak,
        }.items()
        if not ok
    ]


class MusicController:
    def __init__(self, bot, storage, music_dir=MUSIC_DIR):
        self.bot = bot
        self.storage = storage
        self.music_dir = Path(music_dir)
        self._lists = {}     # guild_id -> ShufflePlaylist
        self._current = {}   # guild_id -> Track
        self._join_tasks = {}  # guild_id -> Task
        self._idle_ticks = {}  # guild_id -> 워치독이 연속으로 본 "연결됐지만 재생 안 함" 횟수
        self._watchdog_task = None
        self._last_check = {}   # guild_id -> 마지막 워치독 점검 시각(monotonic)
        self._last_status_log = {}  # guild_id -> 마지막 상태 로그 시각(monotonic)
        self._boundary_task = None
        self._window_state = None  # 마지막으로 반영한 접속 창 상태 (None = 아직 안 봄)

    # ---- 조회 ----
    def target_channel(self, guild):
        cfg = self.storage.get_music(guild.id)
        if not cfg:
            return None
        ch = guild.get_channel(cfg.get("voice_channel_id") or 0)
        if isinstance(ch, (discord.VoiceChannel, discord.StageChannel)):
            return ch
        return find_voice_channel(guild)

    def schedule(self):
        """(접속 시간인지, 다음 전환 시각 KST 또는 None). 스케줄을 끄면 (True, None)."""
        if not cycle_enabled():
            return True, None
        return voice_window(now_kst())

    def _window_active(self) -> bool:
        """접속 시간인지 알려주고, 퇴장→접속(또는 처음 확인)이면 재생목록을 새로 만들어요."""
        active, change = self.schedule()
        # 접속 블록마다 키가 달라서, 점검 사이에 퇴장 구간을 통째로 건너뛰어도 새 접속으로 봐요
        key = (active, change)
        if key != self._window_state:
            first = self._window_state is None
            changed = first or self._window_state[0] != active or active
            self._window_state = key
            if not changed:
                return active
            if active:
                self._lists.clear()  # 접속 시작마다 첫 곡이 다시 멘델스존 1악장
                if cycle_enabled():
                    log.info("접속 시간 시작 — %s(KST)까지%s", hhmm(change), " (프로세스 시작 직후)" if first else "")
                else:
                    log.info("접속 스케줄 꺼짐 — 항상 접속")
            else:
                log.info("퇴장 시간 시작 — %s(KST)에 다시 접속%s", hhmm(change),
                         " (프로세스 시작 직후)" if first else "")
        return active

    async def _rest(self, guild):
        """퇴장 시간: 접속 시도를 멈추고 음성만 끊어요 (봇/게이트웨이는 그대로)."""
        self._cancel_join(guild.id)
        if guild.voice_client is not None:
            log.info("퇴장 시간이라 음성 채널에서 나가요 (서버 %s)", guild.id)
            await self._disconnect(guild)

    def status(self, guild):
        """("off"|"resting"|"playing"|"waiting", 지금 곡 또는 None)"""
        cfg = self.storage.get_music(guild.id)
        if not cfg or not cfg.get("enabled"):
            return "off", None
        if not self.schedule()[0]:
            return "resting", None
        vc = guild.voice_client
        if vc is not None and vc.is_connected() and (vc.is_playing() or vc.is_paused()):
            return "playing", self._current.get(guild.id)
        return "waiting", None

    # ---- 판단 + 실행 ----
    async def evaluate(self, guild, delay: float = 0):
        """방 상황을 보고 나가거나/들어오거나/계속 재생해요. 여러 번 불러도 안전해요."""
        cfg = self.storage.get_music(guild.id)
        if not cfg or not cfg.get("enabled"):
            return
        if not self._window_active():
            await self._rest(guild)
            return
        if missing_environment(self.music_dir):
            return
        ch = self.target_channel(guild)
        if ch is None:
            return
        humans, others = count_members(ch.members, self.bot.user.id)
        vc = guild.voice_client
        connected = bool(vc and vc.is_connected() and vc.channel and vc.channel.id == ch.id)
        action = decide_occupancy(humans, others, connected)
        if action == "leave":
            self._cancel_join(guild.id)
            log.info("다른 봇이 들어왔어요 — 자리를 비켜요 (서버 %s, 채널 %s)", guild.id, ch.id)
            await self._disconnect(guild)
        elif action == "play":
            if connected:
                if not (vc.is_playing() or vc.is_paused()):
                    self._play_next(guild, vc)
            else:
                self._schedule_join(guild, delay)

    async def evaluate_all(self):
        for guild in self.bot.guilds:
            try:
                await self.evaluate(guild)
            except Exception as e:
                log.error("쉬는방 음악 시작 실패: %s (서버 %s)", type(e).__name__, guild.id)

    async def stop(self, guild):
        """끄기: 재생/접속을 모두 멈춰요."""
        self._cancel_join(guild.id)
        await self._disconnect(guild)

    def _cancel_join(self, guild_id):
        task = self._join_tasks.pop(guild_id, None)
        if task and not task.done() and task is not asyncio.current_task():
            task.cancel()

    async def _force_cleanup(self, guild, reason: str):
        """죽었거나 어긋난 voice_client 를 강제로 정리해요 (예외는 무시)."""
        vc = guild.voice_client
        self._current.pop(guild.id, None)
        if vc is None:
            return
        log.warning("음성 연결 강제 정리: %s (서버 %s)", reason, guild.id)
        try:
            await vc.disconnect(force=True)
        except Exception as e:
            log.error("음성 연결 정리 중 오류(무시): %s (서버 %s)", type(e).__name__, guild.id)

    # ---- 워치독 ----
    def start_watchdog(self):
        """워치독 시작. on_ready 가 여러 번 불려도 살아 있으면 그대로 두고, 죽었으면 다시 시작해요."""
        if self._watchdog_task and not self._watchdog_task.done():
            return
        if self._watchdog_task is not None:
            log.warning("워치독이 멈춰 있어서 다시 시작해요")
        self._watchdog_task = spawn(self._watchdog_loop(), "워치독")
        if not (self._boundary_task and not self._boundary_task.done()):
            self._boundary_task = spawn(self._boundary_loop(), "경계 타이머")

    def stop_watchdog(self):
        for attr in ("_watchdog_task", "_boundary_task"):
            task = getattr(self, attr)
            setattr(self, attr, None)
            if task and not task.done():
                task.cancel()

    async def _boundary_loop(self):
        """접속/퇴장 경계 시각에 맞춰 깨어나 바로 evaluate_all 해요 (워치독 30초를 기다리지 않아요)."""
        seen = self._window_active()
        while True:
            try:
                _, change = self.schedule()
                remaining = (change - now_kst()).total_seconds() if change else BOUNDARY_MAX_SLEEP_SECONDS
                await asyncio.sleep(min(max(remaining, 0) + 0.02, BOUNDARY_MAX_SLEEP_SECONDS))
                active = self._window_active()
                if active != seen:
                    seen = active
                    await self.evaluate_all()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.error("경계 타이머 오류(계속 돌아요): %s", type(e).__name__)
                await asyncio.sleep(5)

    async def _watchdog_loop(self):
        last_mono, last_wall = time.monotonic(), time.time()
        while True:
            try:
                await asyncio.sleep(WATCHDOG_INTERVAL_SECONDS)
                now_mono, now_wall = time.monotonic(), time.time()
                frozen = detect_freeze(now_mono - last_mono, now_wall - last_wall)
                last_mono, last_wall = now_mono, now_wall
                if frozen is not None:
                    log.warning("박스가 멈췄다 깨어난 것 같아요 %d초 (기대 %d초)",
                                int(frozen), WATCHDOG_INTERVAL_SECONDS)
                await self.watchdog_round(suspect=frozen is not None)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # 어떤 오류로도 워치독 루프는 죽지 않아요
                log.error("쉬는방 음악 워치독 루프 오류(계속 돌아요): %s", type(e).__name__)

    async def watchdog_round(self, suspect: bool = False):
        """모든 서버를 한 번씩 점검해요. suspect 면 음성 연결을 의심하고 바로 확인해요."""
        for guild in list(self.bot.guilds):
            try:
                await self.watchdog_check(guild, suspect=suspect)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.error("쉬는방 음악 워치독 오류: %s (서버 %s)", type(e).__name__, guild.id)

    def _log_status(self, guild, action, connected, playing, elapsed):
        now = time.monotonic()
        last = self._last_status_log.get(guild.id)
        if last is not None and now - last < STATUS_LOG_INTERVAL_SECONDS:
            return
        self._last_status_log[guild.id] = now
        track = self._current.get(guild.id)
        active, change = self.schedule()
        window = ("접속" if active else "퇴장") + (f", {hhmm(change)}(KST)에 전환" if change else ", 스케줄 꺼짐")
        log.info("워치독 상태: %s (%s, 서버 %s, 곡 %s, 연결 %s, 재생 %s, 마지막 점검 후 %s)",
                 action, window, guild.id, track.filename if track else "-",
                 "예" if connected else "아니오", "예" if playing else "아니오",
                 f"{int(elapsed)}초" if elapsed is not None else "처음")

    async def watchdog_check(self, guild, suspect: bool = False) -> Optional[str]:
        """서버 하나를 점검해요. 설정이 꺼져 있거나 할 일이 없으면 None, 아니면 판단 결과.

        suspect: 박스가 멈췄다 깨어난 직후예요. 재생이 멈춰 있으면 기다리지 않고 바로 재개해요.
        """
        now = time.monotonic()
        prev = self._last_check.get(guild.id)
        self._last_check[guild.id] = now
        elapsed = None if prev is None else now - prev
        cfg = self.storage.get_music(guild.id)
        if not cfg or not cfg.get("enabled"):
            self._idle_ticks.pop(guild.id, None)
            return None
        if not self._window_active():
            # 퇴장 시간: 재접속/재생 재개 없이, 혹시 남은 연결이 있으면 끊어요 (타이머 보조)
            self._idle_ticks.pop(guild.id, None)
            await self._rest(guild)
            self._log_status(guild, "rest", False, False, elapsed)
            return "rest"
        if missing_environment(self.music_dir):
            return None
        ch = self.target_channel(guild)
        if ch is None:
            return None
        _, others = count_members(ch.members, self.bot.user.id)
        vc = guild.voice_client
        connected = bool(vc is not None and vc.is_connected())
        busy = connected and bool(vc.is_playing() or vc.is_paused())
        idle = self._idle_ticks.get(guild.id, 0)
        if suspect:
            idle = max(idle, WATCHDOG_IDLE_LIMIT - 1)
        action = decide_watchdog(others, vc is not None, connected, busy, idle)
        self._idle_ticks[guild.id] = idle + 1 if action in ("wait", "resume") else 0
        if action == "resume":
            self._idle_ticks[guild.id] = 0
            log.warning("재생이 멈춰 있어 다시 시작해요 (서버 %s, 채널 %s)", guild.id, ch.id)
            self._play_next(guild, vc)
        elif action == "reconnect":
            task = self._join_tasks.get(guild.id)
            if task and not task.done():
                self._log_status(guild, "wait", connected, busy, elapsed)
                return "wait"  # 이미 접속을 시도하는 중이에요 (백오프 유지, 중복 태스크 없음)
            log.warning("음성 연결이 끊긴 상태예요 — 재접속해요 (서버 %s, 채널 %s)", guild.id, ch.id)
            if vc is not None:
                await self._force_cleanup(guild, "연결 끊김")
            self._schedule_join(guild, REJOIN_DELAY_SECONDS)
        self._log_status(guild, action, connected, busy, elapsed)
        return action

    async def _disconnect(self, guild):
        vc = guild.voice_client
        self._current.pop(guild.id, None)
        if vc is not None:
            try:
                await vc.disconnect(force=True)
            except Exception as e:
                log.error("음성 채널 나가기 실패: %s (서버 %s)", type(e).__name__, guild.id)

    def _schedule_join(self, guild, delay):
        task = self._join_tasks.get(guild.id)
        if task and not task.done():
            return
        self._join_tasks[guild.id] = spawn(self._join_loop(guild, delay), "접속")

    async def _join_loop(self, guild, delay):
        backoff = BACKOFF_START_SECONDS
        try:
            if delay:
                await asyncio.sleep(delay)
            while True:
                cfg = self.storage.get_music(guild.id)
                ch = self.target_channel(guild)
                if not cfg or not cfg.get("enabled") or ch is None:
                    return
                if not self._window_active():
                    return  # 퇴장 시간에는 접속하지 않아요
                humans, others = count_members(ch.members, self.bot.user.id)
                if decide_occupancy(humans, others, False) != "play":
                    return  # 다른 봇이 있으면 포기. 그 봇이 나가면 다시 불려요
                if missing_permissions(ch):
                    log.warning("쉬는방 음악: 권한이 부족해요 (서버 %s, 채널 %s)", guild.id, ch.id)
                else:
                    try:
                        vc = guild.voice_client
                        if vc is not None and (not vc.is_connected() or vc.channel is None
                                               or vc.channel.id != ch.id):
                            # 죽은 연결/다른 채널: 먼저 강제 정리하고 잠깐 쉰 뒤 새로 접속해요
                            await self._force_cleanup(guild, "연결 끊김 또는 다른 채널")
                            await asyncio.sleep(CLEANUP_PAUSE_SECONDS)
                            vc = None
                        if vc is None:
                            vc = await ch.connect(timeout=20.0, reconnect=True)
                        if not self._window_active():  # 접속하는 사이 퇴장 시간이 됐어요
                            await self._disconnect(guild)
                            return
                        self._play_next(guild, vc)
                        return
                    except asyncio.CancelledError:
                        raise
                    except Exception as e:
                        log.error("음성 채널 접속 실패: %s (서버 %s, 채널 %s)",
                                  type(e).__name__, guild.id, ch.id)
                        if isinstance(e, discord.ClientException):
                            # 'Already connected' 등: 남은 연결을 강제 정리하고 재시도
                            await self._force_cleanup(guild, "ClientException")
                            await asyncio.sleep(CLEANUP_PAUSE_SECONDS)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, BACKOFF_MAX_SECONDS)
        except asyncio.CancelledError:
            raise
        finally:
            if self._join_tasks.get(guild.id) is asyncio.current_task():
                self._join_tasks.pop(guild.id, None)

    # ---- 재생 ----
    def _play_next(self, guild, vc):
        playlist = self._lists.get(guild.id)
        if playlist is None:
            playlist = self._lists[guild.id] = ShufflePlaylist(load_playlist(self.music_dir))
        track = playlist.next()
        if track is None:
            return
        source = None
        try:
            source = discord.FFmpegPCMAudio(str(self.music_dir / track.filename), options="-vn -af loudnorm=I=-16:TP=-1.5:LRA=11")
            vc.play(source, after=lambda err, g=guild, v=vc: self._after(g, v, err))
        except Exception as e:
            log.error("재생 실패: %s (파일 %s)", type(e).__name__, track.filename)
            if source is not None:
                try:
                    source.cleanup()
                except Exception:
                    pass
            self.bot.loop.call_later(10, lambda: spawn(self.evaluate(guild), "재생 재시도"))
            return
        self._current[guild.id] = track
        log.info("재생 시작: %s (서버 %s)", track.filename, guild.id)

    def _after(self, guild, vc, err):
        """곡이 끝나면(별도 스레드에서 불려요) 다음 곡으로 넘어가요."""
        if err is not None:
            log.error("재생 중 오류: %s (서버 %s)", type(err).__name__, guild.id)
        delay = 5 if err is not None else 0  # 오류 반복 시 바쁘게 돌지 않게

        def go():
            try:
                cfg = self.storage.get_music(guild.id)
                if not (cfg and cfg.get("enabled")):
                    return
                if not vc.is_connected() or guild.voice_client is not vc:
                    log.info("곡이 끝났지만 연결이 바뀌어 워치독에 맡겨요 (서버 %s)", guild.id)
                    return
                spawn(self.evaluate(guild), "다음 곡")
            except Exception as e:
                log.error("다음 곡 넘김 오류: %s (서버 %s)", type(e).__name__, guild.id)

        try:
            self.bot.loop.call_soon_threadsafe(lambda: self.bot.loop.call_later(delay, go))
        except Exception as e:  # 루프가 이미 닫힌 경우 등
            log.error("다음 곡 예약 실패: %s (서버 %s)", type(e).__name__, guild.id)

    # ---- 이벤트 ----
    async def on_voice_state_update(self, member, before, after):
        guild = member.guild
        cfg = self.storage.get_music(guild.id)
        if not cfg or not cfg.get("enabled"):
            return
        ch = self.target_channel(guild)
        if ch is None:
            return
        ids = {getattr(before.channel, "id", None), getattr(after.channel, "id", None)}
        mine = self.bot.user is not None and member.id == self.bot.user.id
        if ch.id in ids or mine:
            try:
                await self.evaluate(guild, delay=REJOIN_DELAY_SECONDS)
            except Exception as e:
                log.error("쉬는방 음악 판단 실패: %s (서버 %s)", type(e).__name__, guild.id)
