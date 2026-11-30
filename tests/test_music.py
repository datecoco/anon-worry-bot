import json
import random
from pathlib import Path
from types import SimpleNamespace

import pytest

import bot
import music
from storage import Storage

ROOT = Path(__file__).resolve().parent.parent


def test_occupancy_rules():
    d = music.decide_occupancy
    assert d(0, 0, False) == "play"      # 비어 있음
    assert d(0, 0, True) == "play"
    assert d(3, 0, True) == "play"       # 사람만
    assert d(3, 0, False) == "play"
    assert d(2, 1, True) == "leave"      # 다른 봇 입장
    assert d(0, 1, True) == "leave"
    assert d(2, 1, False) == "stay"      # 다른 봇이 있는 동안 들어가지 않음
    assert d(2, 0, False) == "play"      # 다른 봇이 나가면 (사람 남음)
    assert d(0, 0, False) == "play"      # 다른 봇이 나가면 (빈 방)


def test_count_members_ignores_self():
    ms = [SimpleNamespace(id=1, bot=True), SimpleNamespace(id=2, bot=True),
          SimpleNamespace(id=3, bot=False), SimpleNamespace(id=4, bot=False)]
    assert music.count_members(ms, self_id=1) == (2, 1)
    assert music.count_members(ms[:1], self_id=1) == (0, 0)


def test_playlist_loads_twelve_files_with_titles():
    tracks = music.load_playlist(ROOT / "music")
    assert len(tracks) == 12 == len(music.PLAYLIST)
    lic = (ROOT / "music" / "LICENSES.md").read_text(encoding="utf-8")
    for t in tracks:
        assert t.title and t.composer and t.performer
        assert t.filename.endswith((".opus", ".ogg"))
        assert (ROOT / "music" / t.filename).stat().st_size > 0
        assert t.filename in lic
    # 옛 곡은 재생목록과 music/ 폴더 어디에도 없어야 해요
    old = ("satie", "chopin", "ravel-pavane", "debussy")
    for f in [t.filename for t in music.PLAYLIST] + [p.name for p in (ROOT / "music").iterdir()]:
        assert not any(o in f for o in old), f
    # 폴더의 음악 파일은 재생목록과 정확히 일치
    on_disk = {p.name for p in (ROOT / "music").iterdir() if p.suffix in (".opus", ".ogg")}
    assert on_disk == {t.filename for t in tracks}
    # 첫 곡은 멘델스존 1악장, 크레딧(CC BY)은 그 곡만
    assert tracks[0].filename == music.FIRST_TRACK_FILENAME
    assert "mendelssohn" in music.FIRST_TRACK_FILENAME and "1악장" in tracks[0].title
    cc = [t for t in tracks if t.credit]
    assert cc == [tracks[0]]
    assert "Hankyung Arte Philharmonic" in cc[0].display and "CC BY 3.0" in cc[0].display
    assert "편집됨" in cc[0].display
    assert "CC BY" not in "".join(t.display for t in tracks if not t.credit)
    assert "Hankyung Arte Philharmonic" in lic and "creativecommons.org/licenses/by/3.0" in lic
    assert "일부러 뺀 곡" in lic


def test_all_tracks_duration_between_60_and_330_seconds():
    import shutil
    import subprocess
    if not shutil.which("ffprobe"):
        pytest.skip("ffprobe 없음")
    for t in music.PLAYLIST:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
             str(ROOT / "music" / t.filename)], capture_output=True, text=True, check=True).stdout
        assert 60 <= float(out.strip()) <= 330, t.filename


def test_playlist_missing_folder_is_empty(tmp_path):
    assert music.load_playlist(tmp_path / "nope") == []


def test_shuffle_covers_all_and_no_immediate_repeat():
    tracks = music.load_playlist(ROOT / "music")
    pl = music.ShufflePlaylist(tracks)
    first = [pl.next() for _ in range(len(tracks))]
    assert set(first) == set(tracks)
    seq = first + [pl.next() for _ in range(200)]
    assert all(a != b for a, b in zip(seq, seq[1:]))


def test_first_track_is_mendelssohn_then_shuffles_without_duplicate():
    tracks = music.load_playlist(ROOT / "music")
    for seed in range(20):
        pl = music.ShufflePlaylist(tracks, rng=random.Random(seed))
        first_round = [pl.next() for _ in range(len(tracks))]
        assert first_round[0].filename == music.FIRST_TRACK_FILENAME
        assert sorted(t.filename for t in first_round) == sorted(t.filename for t in tracks)  # 중복 없음
        seq = first_round + [pl.next() for _ in range(100)]
        assert all(a != b for a, b in zip(seq, seq[1:]))
    # 이후 바퀴의 첫 곡은 기존처럼 섞여요
    later = set()
    for seed in range(30):
        pl = music.ShufflePlaylist(tracks, rng=random.Random(seed))
        for _ in range(len(tracks)):
            pl.next()
        later.add(pl.next().filename)
    assert len(later) > 1


def test_first_track_missing_falls_back_to_plain_shuffle():
    tracks = [t for t in music.load_playlist(ROOT / "music") if t.filename != music.FIRST_TRACK_FILENAME]
    pl = music.ShufflePlaylist(tracks)
    assert {pl.next() for _ in range(len(tracks))} == set(tracks)


def test_shuffle_single_and_empty():
    one = music.load_playlist(ROOT / "music")[:1]
    pl = music.ShufflePlaylist(one)
    assert pl.next() == pl.next() == one[0]
    assert music.ShufflePlaylist([]).next() is None


def test_storage_music_per_guild_keeps_other_keys(tmp_path):
    p = tmp_path / "state.json"
    s = Storage(p)
    s.set_channel(1, 10)
    s.set_welcome_channel(1, 20)
    s.set_music(1, 30)
    s.set_music(2, 40)
    s.disable_music(2)
    s2 = Storage(p)
    assert s2.get_channel(1) == 10 and s2.get_welcome_channel(1) == 20
    assert s2.get_music(1) == {"voice_channel_id": 30, "enabled": True}
    assert s2.get_music(2) == {"voice_channel_id": 40, "enabled": False}
    assert s2.get_music(3) is None
    raw = json.loads(p.read_text(encoding="utf-8"))
    assert set(raw["idle_music"]["1"]) == {"voice_channel_id", "enabled"}
    assert "author" not in p.read_text(encoding="utf-8")


def test_old_state_file_without_music_key(tmp_path):
    p = tmp_path / "state.json"
    p.write_text(json.dumps({"worry_counter": 5, "channels": {"1": 2}}), encoding="utf-8")
    s = Storage(p)
    assert s.get_music(1) is None and s.get_channel(1) == 2


def test_music_commands_registered(tmp_path):
    b = bot.AnonWorryBot(Storage(tmp_path / "s.json"), members=False)
    names = {c.name for c in b.tree.get_commands()}
    assert {"쉬는방음악설정", "쉬는방음악끄기", "지금방송", "고민", "고민방설정", "입장방설정"} <= names


def test_missing_environment_reports_korean_for_empty_folder(tmp_path):
    msg = music.missing_environment(tmp_path)
    assert msg is None or "쉬" in msg
    if music.shutil.which("ffmpeg"):
        assert "music 폴더" in msg


def _ver(v):
    return lambda name: v


def test_requirements_pin_davey_below_0_2():
    lines = (ROOT / "requirements.txt").read_text().splitlines()
    assert "davey>=0.1.7,<0.2" in [l.strip() for l in lines]


def test_davey_warning_passes_0_1_7():
    assert music.davey_warning(_ver("0.1.7")) is None


def test_davey_warning_flags_0_2_0():
    msg = music.davey_warning(_ver("0.2.0"))
    assert msg and "davey" in msg


def test_davey_warning_when_missing():
    def raise_missing(name):
        raise music.importlib.metadata.PackageNotFoundError(name)

    assert "davey" in music.davey_warning(raise_missing)


# ---- 워치독 ----
def test_decide_watchdog_rules():
    d = music.decide_watchdog
    assert d(1, True, True, True, 0) == "yield"        # 다른 봇이 있으면 양보
    assert d(2, False, False, False, 5) == "yield"
    assert d(0, False, False, False, 0) == "reconnect"  # voice_client 없음
    assert d(0, True, False, False, 0) == "reconnect"   # 있지만 죽음
    assert d(0, True, False, True, 0) == "reconnect"    # 재생 중으로 보여도 연결이 죽었으면
    assert d(0, True, True, True, 0) == "ok"
    assert d(0, True, True, False, 0) == "wait"         # 처음 멈춘 걸 봄
    assert d(0, True, True, False, 1) == "resume"       # 연속 2번째


def _guild_with(vc, enabled=True, others=0):
    import asyncio
    members = [SimpleNamespace(id=99, bot=True)] * others
    ch = SimpleNamespace(id=7, name="쉬는방", members=members)
    guild = SimpleNamespace(id=1, voice_client=vc, get_channel=lambda i: None,
                            channels=[], me=None)
    storage = SimpleNamespace(get_music=lambda gid: {"enabled": enabled, "voice_channel_id": 7})
    ctl = music.MusicController(SimpleNamespace(user=SimpleNamespace(id=5), guilds=[guild]), storage)
    ctl.target_channel = lambda g: ch
    return ctl, guild, ch


class _DeadVC:
    def __init__(self):
        self.disconnects = []
        self.channel = None

    def is_connected(self):
        return False

    def is_playing(self):
        return False

    def is_paused(self):
        return False

    async def disconnect(self, force=False):
        self.disconnects.append(force)


def test_watchdog_cleans_dead_vc_and_schedules_join(monkeypatch):
    import asyncio
    monkeypatch.setattr(music, "missing_environment", lambda *_: None)

    async def run():
        vc = _DeadVC()
        ctl, guild, _ = _guild_with(vc)
        scheduled = []
        ctl._schedule_join = lambda g, delay: scheduled.append(delay)
        assert await ctl.watchdog_check(guild) == "reconnect"
        assert vc.disconnects == [True]
        assert scheduled == [music.REJOIN_DELAY_SECONDS]

    asyncio.run(run())


def test_watchdog_yields_to_other_bot(monkeypatch):
    import asyncio
    monkeypatch.setattr(music, "missing_environment", lambda *_: None)

    async def run():
        vc = _DeadVC()
        ctl, guild, _ = _guild_with(vc, others=1)
        ctl._schedule_join = lambda g, d: pytest.fail("양보해야 해요")
        assert await ctl.watchdog_check(guild) == "yield"
        assert vc.disconnects == []

    asyncio.run(run())


def test_watchdog_resumes_after_two_idle_ticks(monkeypatch):
    import asyncio
    monkeypatch.setattr(music, "missing_environment", lambda *_: None)

    async def run():
        vc = _DeadVC()
        vc.is_connected = lambda: True
        vc.channel = SimpleNamespace(id=7)
        ctl, guild, _ = _guild_with(vc)
        played = []
        ctl._play_next = lambda g, v: played.append(v)
        assert await ctl.watchdog_check(guild) == "wait"
        assert played == []
        assert await ctl.watchdog_check(guild) == "resume"
        assert played == [vc]

    asyncio.run(run())


def test_join_loop_cleans_dead_vc_before_connect(monkeypatch):
    import asyncio
    monkeypatch.setattr(music, "CLEANUP_PAUSE_SECONDS", 0)
    monkeypatch.setattr(music, "missing_permissions", lambda ch: [])

    async def run():
        vc = _DeadVC()
        ctl, guild, ch = _guild_with(vc)
        new_vc = SimpleNamespace()
        order = []

        async def connect(timeout, reconnect):
            order.append(("connect", list(vc.disconnects)))
            return new_vc

        ch.connect = connect
        ctl._play_next = lambda g, v: order.append(("play", v))
        await ctl._join_loop(guild, 0)
        assert order[0] == ("connect", [True])  # 정리(disconnect) 후에 connect
        assert order[1] == ("play", new_vc)

    asyncio.run(run())


def test_join_loop_cleans_up_on_client_exception(monkeypatch):
    import asyncio
    import discord
    monkeypatch.setattr(music, "CLEANUP_PAUSE_SECONDS", 0)
    monkeypatch.setattr(music, "BACKOFF_START_SECONDS", 0)
    monkeypatch.setattr(music, "missing_permissions", lambda ch: [])

    async def run():
        stale = _DeadVC()
        ctl, guild, ch = _guild_with(None)
        orig_disconnect = stale.disconnect

        async def disconnect(force=False):
            await orig_disconnect(force)
            guild.voice_client = None  # 실제 discord.py 처럼 정리되면 사라져요

        stale.disconnect = disconnect
        calls = []

        async def connect(timeout, reconnect):
            calls.append(1)
            if len(calls) == 1:
                guild.voice_client = stale  # 'Already connected' 상태 재현
                raise discord.ClientException("Already connected to a voice channel.")
            return SimpleNamespace()

        ch.connect = connect
        ctl._play_next = lambda g, v: None
        await ctl._join_loop(guild, 0)
        assert len(calls) == 2
        assert stale.disconnects == [True]

    asyncio.run(run())


# ---- 동결 감지 / 워치독 견고성 / 곡 넘김 ----
def test_detect_freeze_pure():
    f = music.detect_freeze
    assert f(30, 30) is None                    # 정상
    assert f(31, 29) is None
    assert f(60, 60) is None                    # 기대의 2배는 아직 정상
    assert f(30, 90) == 90                      # 3배 이상: 실제(벽시계) 경과가 길면 동결
    assert f(361, 1270) == 1270                 # 실제 사례: monotonic 361초 vs 실제 1270초
    assert f(100, 30) == 100                    # 루프가 오래 막힌 경우도 이상으로 봐요
    assert f(30, -500) is None                  # 시계가 뒤로 가도 무시
    assert f(10, 25, expected=10, factor=2) == 25


def test_watchdog_loop_survives_exceptions(monkeypatch):
    import asyncio
    monkeypatch.setattr(music, "WATCHDOG_INTERVAL_SECONDS", 0.01)

    async def run():
        ctl, _, _ = _guild_with(None)
        calls = []

        async def round_(suspect=False):
            calls.append(suspect)
            if len(calls) <= 2:
                raise RuntimeError("boom")

        ctl.watchdog_round = round_
        ctl.start_watchdog()
        for _ in range(200):
            if len(calls) >= 4:
                break
            await asyncio.sleep(0.01)
        assert len(calls) >= 4  # 예외가 두 번 나도 계속 돌아요
        assert not ctl._watchdog_task.done()
        ctl.stop_watchdog()

    asyncio.run(run())


def test_watchdog_round_isolates_guild_errors(monkeypatch):
    import asyncio

    async def run():
        ctl, guild, _ = _guild_with(None)
        other = SimpleNamespace(id=2)
        ctl.bot.guilds = [guild, other]
        seen = []

        async def check(g, suspect=False):
            seen.append(g.id)
            if g.id == 1:
                raise ValueError("x")

        ctl.watchdog_check = check
        await ctl.watchdog_round()
        assert seen == [1, 2]

    asyncio.run(run())


def test_start_watchdog_restarts_dead_task():
    import asyncio

    async def run():
        ctl, _, _ = _guild_with(None)

        async def dead():
            raise RuntimeError("x")

        ctl._watchdog_task = asyncio.ensure_future(dead())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert ctl._watchdog_task.done()
        ctl.start_watchdog()
        new = ctl._watchdog_task
        assert not new.done()
        ctl.start_watchdog()  # 살아 있으면 그대로
        assert ctl._watchdog_task is new
        ctl.stop_watchdog()

    asyncio.run(run())


def test_spawn_logs_exception_kind_only(caplog):
    import asyncio

    async def run():
        async def bad():
            raise KeyError("secret-user-name")

        t = music.spawn(bad(), "시험")
        await asyncio.sleep(0.01)
        assert t.done()

    with caplog.at_level("ERROR", logger="anonworry.music"):
        asyncio.run(run())
    text = caplog.text
    assert "KeyError" in text and "시험" in text and "secret-user-name" not in text


def test_suspect_resumes_immediately_and_status_logged(monkeypatch, caplog):
    import asyncio
    monkeypatch.setattr(music, "missing_environment", lambda *_: None)

    async def run():
        vc = _DeadVC()
        vc.is_connected = lambda: True
        vc.channel = SimpleNamespace(id=7)
        ctl, guild, _ = _guild_with(vc)
        played = []
        ctl._play_next = lambda g, v: played.append(v)
        assert await ctl.watchdog_check(guild, suspect=True) == "resume"
        assert played == [vc]

    with caplog.at_level("INFO", logger="anonworry.music"):
        asyncio.run(run())
    assert "워치독 상태: resume" in caplog.text


@pytest.mark.skipif(music.shutil.which("ffmpeg") is None, reason="ffmpeg 없음")
def test_next_track_starts_after_track_ends(tmp_path, monkeypatch):
    import asyncio
    import subprocess
    import threading

    names = []
    for ext, codec in (("wav", "pcm_s16le"), ("ogg", "libvorbis")):
        f = tmp_path / f"s.{ext}"
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                            "-t", "1", "-c:a", codec, str(f)], capture_output=True)
        if r.returncode != 0:
            pytest.skip("ffmpeg 가 해당 코덱을 지원하지 않아요")
        names.append(f.name)
    tracks = [music.Track(n, n, "c", "p") for n in names]
    monkeypatch.setattr(music, "missing_environment", lambda *_: None)
    monkeypatch.setattr(music, "load_playlist", lambda d=None: tracks)

    class FakeVC:
        channel = SimpleNamespace(id=7)

        def __init__(self):
            self.played = []
            self._playing = False

        def is_connected(self):
            return True

        def is_playing(self):
            return self._playing

        def is_paused(self):
            return False

        def play(self, source, after=None):
            self._playing = True
            self.played.append(source)

            def run():
                while source.read():  # 실제 ffmpeg 로 끝까지 읽어요
                    pass
                self._playing = False
                source.cleanup()
                after(None)

            threading.Thread(target=run, daemon=True).start()

    async def run():
        vc = FakeVC()
        ctl, guild, ch = _guild_with(vc)
        ctl.music_dir = tmp_path
        ctl.bot.loop = asyncio.get_running_loop()
        ctl.bot.user = SimpleNamespace(id=5)
        guild.voice_client = vc
        ch.members = []
        await ctl.evaluate(guild)
        for _ in range(300):
            if len(vc.played) >= 3:
                break
            await asyncio.sleep(0.05)
        assert len(vc.played) >= 3  # 곡이 끝날 때마다 다음 곡 재생이 시작돼요
        ctl.storage.get_music = lambda gid: {"enabled": False}
        await asyncio.sleep(1.5)

    asyncio.run(run())


# ---- 3시간 주기 스케줄 ----
from datetime import datetime, timedelta, timezone

_KST = music.KST
def _clear_cycle_env(monkeypatch):
    monkeypatch.delenv("ANON_BOT_MUSIC_CYCLE_MINUTES", raising=False)
    monkeypatch.delenv("ANON_BOT_MUSIC_ACTIVE_MINUTES", raising=False)


def _kst(h, m=0, s=0, day=1):
    return datetime(2026, 1, day, h, m, s, tzinfo=_KST)


@pytest.mark.parametrize("block", range(8))
def test_voice_window_default_block_boundaries(block):
    h = block * 3
    w = music.voice_window
    assert w(_kst(h)) == (True, _kst(h + 2, 55))
    assert w(_kst(h + 2, 54, 59)) == (True, _kst(h + 2, 55))
    end = _kst(h + 3) if h + 3 < 24 else _kst(0, day=2)
    assert w(_kst(h + 2, 55)) == (False, end)
    assert w(_kst(h + 2, 59, 59)) == (False, end)


def test_voice_window_named_boundaries():
    w = music.voice_window
    assert w(_kst(0)) == (True, _kst(2, 55))
    assert w(_kst(2, 54, 59)) == (True, _kst(2, 55))
    assert w(_kst(2, 55)) == (False, _kst(3))
    assert w(_kst(2, 59, 59)) == (False, _kst(3))
    assert w(_kst(3)) == (True, _kst(5, 55))
    assert w(_kst(23, 54, 59)) == (True, _kst(23, 55))
    assert w(_kst(23, 55)) == (False, _kst(0, day=2))
    assert w(_kst(23, 59, 59)) == (False, _kst(0, day=2))
    assert w(_kst(0, day=2)) == (True, _kst(2, 55, day=2))


def test_voice_window_accepts_utc_and_naive():
    utc = timezone.utc
    # 2026-01-01 17:55 UTC == 02:55 KST (1/2) → 퇴장
    assert music.voice_window(datetime(2026, 1, 1, 17, 55, tzinfo=utc)) == (False, _kst(3, day=2))
    assert music.voice_window(datetime(2026, 1, 1, 17, 54, 59, tzinfo=utc))[0] is True
    # 14:55 UTC == 23:55 KST → 퇴장, 14:59:59 UTC 도 퇴장
    assert music.voice_window(datetime(2026, 1, 1, 14, 55, tzinfo=utc)) == (False, _kst(0, day=2))
    assert music.voice_window(datetime(2026, 1, 1, 14, 54, 59, tzinfo=utc))[0] is True
    # 15:00 UTC == 00:00 KST 다음 날 → 접속
    active, change = music.voice_window(datetime(2026, 1, 1, 15, 0, tzinfo=utc))
    assert active and change == _kst(2, 55, day=2)
    assert change.utcoffset() == timedelta(hours=9)
    # 시간대 없는 값은 KST 로 봐요
    assert music.voice_window(datetime(2026, 1, 1, 2, 57))[0] is False
    assert music.voice_window(datetime(2026, 1, 1, 2, 30))[0] is True


def test_voice_window_env_120_30(monkeypatch):
    monkeypatch.setenv("ANON_BOT_MUSIC_CYCLE_MINUTES", "120")
    monkeypatch.setenv("ANON_BOT_MUSIC_ACTIVE_MINUTES", "30")
    w = music.voice_window
    assert music.cycle_minutes() == (120, 30)
    assert w(_kst(0)) == (True, _kst(0, 30))
    assert w(_kst(0, 29, 59)) == (True, _kst(0, 30))
    assert w(_kst(0, 30)) == (False, _kst(2))
    assert w(_kst(1, 59, 59)) == (False, _kst(2))
    assert w(_kst(2)) == (True, _kst(2, 30))
    assert w(_kst(23, 30)) == (False, _kst(0, day=2))
    assert music.next_join_time(_kst(0, 10)) == _kst(2)


@pytest.mark.parametrize("cyc,act", [
    ("abc", "30"), ("120", "x"), ("0", "30"), ("-60", "30"), ("120", "0"), ("120", "-5"),
    ("120", "120"), ("120", "130"), ("700", "30"), ("7", "3"), ("1.5", "1"), ("2880", "30"),
])
def test_invalid_env_falls_back_to_default_and_warns_once(monkeypatch, caplog, cyc, act):
    music._warned_invalid.clear()
    monkeypatch.setenv("ANON_BOT_MUSIC_CYCLE_MINUTES", cyc)
    monkeypatch.setenv("ANON_BOT_MUSIC_ACTIVE_MINUTES", act)
    with caplog.at_level("WARNING", logger="anonworry.music"):
        for _ in range(3):
            assert music.cycle_minutes() == (180, 175)
            assert music.voice_window(_kst(2, 55))[0] is False
    warns = [r for r in caplog.records if r.levelname == "WARNING"]
    assert len(warns) == 1


def test_partial_env_uses_default_for_other(monkeypatch):
    _clear_cycle_env(monkeypatch)
    monkeypatch.setenv("ANON_BOT_MUSIC_ACTIVE_MINUTES", "60")
    assert music.cycle_minutes() == (180, 60)
    _clear_cycle_env(monkeypatch)
    monkeypatch.setenv("ANON_BOT_MUSIC_CYCLE_MINUTES", "240")
    assert music.cycle_minutes() == (240, 175)
    _clear_cycle_env(monkeypatch)
    assert music.cycle_minutes() == (180, 175)


def test_format_minutes():
    assert music.format_minutes(175) == "2시간55분"
    assert music.format_minutes(5) == "5분"
    assert music.format_minutes(180) == "3시간"
    assert music.format_minutes(30) == "30분"


def test_voice_window_ignores_server_timezone(monkeypatch):
    import time as _t
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    _t.tzset()
    try:
        assert music.voice_window(datetime(2026, 7, 1, 2, 56, tzinfo=_KST))[0] is False
    finally:
        monkeypatch.undo()
        _t.tzset()


def test_next_join_time():
    assert music.next_join_time(_kst(1)) == _kst(3)       # 접속 중 → 다음 블록 시작
    assert music.next_join_time(_kst(2, 54, 59)) == _kst(3)
    assert music.next_join_time(_kst(2, 56)) == _kst(3)
    assert music.next_join_time(_kst(23, 56)) == _kst(0, day=2)
    assert music.next_join_time(_kst(21)) == _kst(0, day=2)


def test_cycle_env_off(monkeypatch):
    monkeypatch.setenv("ANON_BOT_MUSIC_CYCLE", "off")
    assert not music.cycle_enabled()
    monkeypatch.setenv("ANON_BOT_MUSIC_CYCLE", "OFF ")
    assert not music.cycle_enabled()
    monkeypatch.delenv("ANON_BOT_MUSIC_CYCLE")
    assert music.cycle_enabled()
    monkeypatch.setenv("ANON_BOT_MUSIC_CYCLE", "on")
    assert music.cycle_enabled()


class _Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def _cycle_on(monkeypatch, t):
    monkeypatch.delenv("ANON_BOT_MUSIC_CYCLE", raising=False)
    monkeypatch.setattr(music, "missing_environment", lambda *_: None)
    monkeypatch.setattr(music, "missing_permissions", lambda ch: [])
    clock = _Clock(t)
    monkeypatch.setattr(music, "now_kst", clock)
    return clock


class _LiveVC(_DeadVC):
    def __init__(self, channel_id=7):
        super().__init__()
        self.channel = SimpleNamespace(id=channel_id)
        self.playing = False

    def is_connected(self):
        return True

    def is_playing(self):
        return self.playing

    async def disconnect(self, force=False):
        self.disconnects.append(force)


def test_rest_window_join_loop_does_not_connect(monkeypatch):
    import asyncio
    _cycle_on(monkeypatch, _kst(2, 57))

    async def run():
        ctl, guild, ch = _guild_with(None)

        async def connect(timeout, reconnect):
            pytest.fail("퇴장 시간에는 접속하면 안 돼요")

        ch.connect = connect
        await ctl._join_loop(guild, 0)

    asyncio.run(run())


def test_rest_window_evaluate_does_not_join_and_disconnects(monkeypatch):
    import asyncio
    _cycle_on(monkeypatch, _kst(5, 58))

    async def run():
        ctl, guild, _ = _guild_with(None)
        ctl._schedule_join = lambda g, d: pytest.fail("접속 예약 금지")
        await ctl.evaluate(guild)
        vc = _LiveVC()
        guild.voice_client = vc
        ctl._play_next = lambda g, v: pytest.fail("재생 금지")
        await ctl.evaluate(guild)
        assert vc.disconnects == [True]
        assert ctl.status(guild) == ("resting", None)

    asyncio.run(run())


def test_rest_window_watchdog_and_voice_event_do_not_reconnect(monkeypatch):
    import asyncio
    _cycle_on(monkeypatch, _kst(23, 57))

    async def run():
        ctl, guild, ch = _guild_with(_DeadVC())
        ctl._schedule_join = lambda g, d: pytest.fail("재접속 금지")
        ctl._play_next = lambda g, v: pytest.fail("재생 금지")
        assert await ctl.watchdog_check(guild) == "rest"
        guild.voice_client = None
        assert await ctl.watchdog_check(guild) == "rest"
        member = SimpleNamespace(guild=guild, id=99)
        state = SimpleNamespace(channel=ch)
        await ctl.on_voice_state_update(member, state, SimpleNamespace(channel=None))
        # 퇴장 중에 남은 연결은 워치독이 끊어요
        vc = _LiveVC()
        guild.voice_client = vc
        assert await ctl.watchdog_check(guild) == "rest"
        assert vc.disconnects == [True]

    asyncio.run(run())


def test_join_loop_disconnects_if_window_closes_during_connect(monkeypatch):
    import asyncio
    clock = _cycle_on(monkeypatch, _kst(2, 54, 59))

    async def run():
        ctl, guild, ch = _guild_with(None)
        new_vc = _LiveVC()

        async def connect(timeout, reconnect):
            clock.t = _kst(2, 55)
            guild.voice_client = new_vc
            return new_vc

        ch.connect = connect
        ctl._play_next = lambda g, v: pytest.fail("재생 금지")
        await ctl._join_loop(guild, 0)
        assert new_vc.disconnects == [True]

    asyncio.run(run())


def test_boundary_timer_disconnects_on_time_and_rejoins(monkeypatch):
    import asyncio
    clock = _cycle_on(monkeypatch, _kst(2, 54, 59))
    monkeypatch.setattr(music, "BOUNDARY_MAX_SLEEP_SECONDS", 0.05)

    async def run():
        vc = _LiveVC()
        ctl, guild, _ = _guild_with(vc)
        vc.playing = True
        joins = []
        ctl._schedule_join = lambda g, d: joins.append(d)
        task = asyncio.ensure_future(ctl._boundary_loop())
        await asyncio.sleep(0.2)
        assert vc.disconnects == []          # 아직 접속 시간
        clock.t = _kst(2, 55)                # 정시 경계
        await asyncio.sleep(0.2)
        assert vc.disconnects == [True]
        guild.voice_client = None
        clock.t = _kst(2, 59, 59)
        await asyncio.sleep(0.2)
        assert joins == []                   # 퇴장 끝 1초 전까지는 접속 안 해요
        clock.t = _kst(3)
        await asyncio.sleep(0.2)
        assert joins == [0]                  # 접속 시작에 다시 접속 예약
        task.cancel()

    asyncio.run(run())


def test_boundary_timer_dedup_and_stop(monkeypatch):
    import asyncio
    _cycle_on(monkeypatch, _kst(1))

    async def run():
        ctl, _, _ = _guild_with(None)
        ctl.start_watchdog()
        first = ctl._boundary_task
        ctl.start_watchdog()
        assert ctl._boundary_task is first
        ctl.stop_watchdog()
        await asyncio.sleep(0)
        assert first.cancelled() or first.done()
        assert ctl._boundary_task is None

    asyncio.run(run())


def test_playlist_resets_to_first_track_when_window_opens(monkeypatch):
    import asyncio
    clock = _cycle_on(monkeypatch, _kst(0, 30))

    def first_tracks(ctl, guild):
        return ctl._lists[guild.id].next().filename

    async def run():
        ctl, guild, _ = _guild_with(None)
        ctl.music_dir = ROOT / "music"
        ctl._schedule_join = lambda g, d: None
        assert ctl._window_active()
        ctl._play_next = lambda g, v: None
        # 프로세스 시작 직후: 첫 곡이 멘델스존
        assert first_tracks_new(ctl, guild) == music.FIRST_TRACK_FILENAME
        ctl._lists[guild.id].next()  # 한두 곡 더 진행
        # 접속 창 도중에는 리셋하지 않아요
        clock.t = _kst(2, 54, 59)
        assert ctl._window_active()
        assert ctl._lists[guild.id]._started
        # 퇴장 → 접속 전환 시 리셋
        clock.t = _kst(2, 57)
        assert not ctl._window_active()
        clock.t = _kst(3)
        assert ctl._window_active()
        assert ctl._lists == {}
        assert first_tracks_new(ctl, guild) == music.FIRST_TRACK_FILENAME

    def first_tracks_new(ctl, guild):
        pl = ctl._lists.get(guild.id)
        if pl is None:
            pl = ctl._lists[guild.id] = music.ShufflePlaylist(music.load_playlist(ctl.music_dir))
        return pl.next().filename

    asyncio.run(run())


def test_playlist_actually_reset_via_play_next(monkeypatch):
    clock = _cycle_on(monkeypatch, _kst(0))
    played = []

    class VC:
        def play(self, source, after=None):
            played.append(source)

    monkeypatch.setattr(music.discord, "FFmpegPCMAudio",
                        lambda path, options=None: SimpleNamespace(path=path, cleanup=lambda: None))
    ctl, guild, _ = _guild_with(None)
    ctl.music_dir = ROOT / "music"
    ctl._window_active()
    ctl._play_next(guild, VC())
    ctl._play_next(guild, VC())
    clock.t = _kst(2, 55)
    ctl._window_active()
    clock.t = _kst(3)
    ctl._window_active()
    ctl._play_next(guild, VC())
    assert played[0].path.endswith(music.FIRST_TRACK_FILENAME)
    assert played[2].path.endswith(music.FIRST_TRACK_FILENAME)


def test_cycle_off_always_joins_and_never_rests(monkeypatch):
    import asyncio
    monkeypatch.setenv("ANON_BOT_MUSIC_CYCLE", "off")
    monkeypatch.setattr(music, "missing_environment", lambda *_: None)
    monkeypatch.setattr(music, "missing_permissions", lambda ch: [])
    monkeypatch.setattr(music, "now_kst", _Clock(_kst(2, 57)))  # 스케줄이라면 퇴장 시간

    async def run():
        ctl, guild, ch = _guild_with(None)
        new_vc = _LiveVC()
        played = []

        async def connect(timeout, reconnect):
            return new_vc

        ch.connect = connect
        ctl._play_next = lambda g, v: played.append(v)
        await ctl._join_loop(guild, 0)
        assert played == [new_vc]
        assert ctl.schedule() == (True, None)
        assert ctl.status(guild)[0] == "waiting"
        guild.voice_client = new_vc
        assert await ctl.watchdog_check(guild) in ("wait", "ok")
        assert new_vc.disconnects == []

    asyncio.run(run())


def test_boundary_loop_logs_and_survives_errors(monkeypatch):
    import asyncio
    _cycle_on(monkeypatch, _kst(1))
    monkeypatch.setattr(music, "BOUNDARY_MAX_SLEEP_SECONDS", 0.01)

    async def run():
        ctl, _, _ = _guild_with(None)
        calls = []

        def boom():
            calls.append(1)
            raise RuntimeError("x")

        ctl.schedule = boom
        real_sleep = asyncio.sleep

        async def fast_sleep(t):
            await real_sleep(0)

        monkeypatch.setattr(music.asyncio, "sleep", fast_sleep)
        ctl._window_active = lambda: True
        task = asyncio.ensure_future(ctl._boundary_loop())
        await real_sleep(0.05)
        assert len(calls) > 1 and not task.done()
        task.cancel()

    asyncio.run(run())


def test_rest_five_minutes_never_joins_or_reconnects(monkeypatch):
    import asyncio
    clock = _cycle_on(monkeypatch, _kst(2, 55))

    async def run():
        ctl, guild, ch = _guild_with(None)
        ctl._schedule_join = lambda g, d: pytest.fail("퇴장 중 접속 예약 금지")
        ctl._play_next = lambda g, v: pytest.fail("퇴장 중 재생 금지")

        async def connect(timeout, reconnect):
            pytest.fail("퇴장 중 접속 금지")

        ch.connect = connect
        for t in (_kst(2, 55), _kst(2, 55, 1), _kst(2, 57), _kst(2, 59, 59)):
            clock.t = t
            await ctl.evaluate(guild)
            assert await ctl.watchdog_check(guild) == "rest"
            await ctl._join_loop(guild, 0)
            assert ctl.status(guild) == ("resting", None)

    asyncio.run(run())


def test_rest_end_rejoins_with_mendelssohn_first(monkeypatch):
    import asyncio
    clock = _cycle_on(monkeypatch, _kst(2, 59, 59))

    async def run():
        ctl, guild, _ = _guild_with(None)
        ctl.music_dir = ROOT / "music"
        ctl._lists[guild.id] = music.ShufflePlaylist(music.load_playlist(ctl.music_dir))
        ctl._lists[guild.id].next()
        ctl._lists[guild.id].next()
        assert not ctl._window_active()
        joins = []
        ctl._schedule_join = lambda g, d: joins.append(d)
        await ctl.evaluate(guild)
        assert joins == []
        clock.t = _kst(3)
        await ctl.evaluate(guild)
        assert joins == [0]
        assert ctl._lists == {}
        pl = music.ShufflePlaylist(music.load_playlist(ctl.music_dir))
        assert pl.next().filename == music.FIRST_TRACK_FILENAME

    asyncio.run(run())


def test_rejoin_delay_across_boundary(monkeypatch):
    """퇴장 직전에 잡힌 12초 재입장 대기가 퇴장 창을 넘기면 퇴장 중엔 접속하지 않아요."""
    import asyncio
    clock = _cycle_on(monkeypatch, _kst(2, 54, 55))
    monkeypatch.setattr(music, "REJOIN_DELAY_SECONDS", 0.05)

    async def run():
        ctl, guild, ch = _guild_with(None)

        async def connect(timeout, reconnect):
            pytest.fail("퇴장 중 접속 금지")

        ch.connect = connect
        task = asyncio.ensure_future(ctl._join_loop(guild, 0.05))
        clock.t = _kst(2, 55, 7)  # 대기 사이에 퇴장 시작
        await task

    asyncio.run(run())


def test_schedule_messages_follow_settings(monkeypatch):
    music._warned_invalid.clear()
    assert music.format_minutes(180 - 175) == "5분"
    monkeypatch.setenv("ANON_BOT_MUSIC_CYCLE_MINUTES", "120")
    monkeypatch.setenv("ANON_BOT_MUSIC_ACTIVE_MINUTES", "30")
    cyc, act = music.cycle_minutes()
    assert (music.format_minutes(cyc), music.format_minutes(act), music.format_minutes(cyc - act)) == (
        "2시간", "30분", "1시간30분")


def test_licenses_marks_mendelssohn_as_edited():
    lic = (ROOT / "music" / "LICENSES.md").read_text(encoding="utf-8")
    row = next(l for l in lic.splitlines() if "mendelssohn-violin-concerto" in l and l.startswith("|"))
    assert "편집됨" in row
    credit = lic.split("## 크레딧")[1].split("## ")[0]
    assert "편집됨" in credit and "수정은 하지 않았어요" not in credit.split("Mendelssohn")[1]
    assert "creativecommons.org/licenses/by/3.0" in credit
