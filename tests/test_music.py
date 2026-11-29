import json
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
    assert len(tracks) == 8
    for t in tracks:
        assert t.title and t.composer and t.performer
        assert (ROOT / "music" / t.filename).stat().st_size > 0
        assert t.filename in (ROOT / "music" / "LICENSES.md").read_text(encoding="utf-8")
    # 크레딧이 필요한(CC BY) 곡은 표시에 연주자와 라이선스가 함께 나와야 해요
    cc = [t for t in tracks if t.credit]
    assert [t.filename for t in cc] == ["debussy-clair-de-lune-goedhart.ogg",
                                        "mendelssohn-violin-concerto-op64-andante-hankyung.ogg"]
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
