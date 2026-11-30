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


def test_playlist_loads_ten_files_with_titles():
    tracks = music.load_playlist(ROOT / "music")
    assert len(tracks) == 7
    for t in tracks:
        assert t.title and t.composer and t.performer
        assert (ROOT / "music" / t.filename).stat().st_size > 0
        assert t.filename in (ROOT / "music" / "LICENSES.md").read_text(encoding="utf-8")
    # 크레딧이 필요한(CC BY) 곡은 표시에 연주자와 라이선스가 함께 나와야 해요
    cc = [t for t in tracks if t.credit]
    assert [t.filename for t in cc] == ["debussy-clair-de-lune-goedhart.ogg",
                                        "mendelssohn-violin-concerto-op64-andante-hankyung.ogg",
                                        "mendelssohn-violin-concerto-op64-allegro-hankyung.ogg"]
    assert "Laurens Goedhart" in cc[0].display and "CC BY 3.0" in cc[0].display
    assert "CC BY" not in "".join(t.display for t in tracks if not t.credit)
    lic = (ROOT / "music" / "LICENSES.md").read_text(encoding="utf-8")
    assert "Hankyung Arte Philharmonic" in cc[1].display and "CC BY 3.0" in cc[1].display
    assert "Laurens Goedhart" in lic and "Hankyung Arte Philharmonic" in lic and "creativecommons.org/licenses/by/3.0" in lic


def test_playlist_missing_folder_is_empty(tmp_path):
    assert music.load_playlist(tmp_path / "nope") == []


def test_shuffle_covers_all_and_no_immediate_repeat():
    tracks = music.load_playlist(ROOT / "music")
    pl = music.ShufflePlaylist(tracks)
    first = [pl.next() for _ in range(10)]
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
