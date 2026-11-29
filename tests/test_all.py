import json
import os
import py_compile
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PY_FILES = [p for p in ROOT.rglob("*.py") if ".venv" not in p.parts]


@pytest.mark.parametrize("path", PY_FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_py_compile(path):
    py_compile.compile(str(path), doraise=True)


def test_import_without_token(monkeypatch):
    monkeypatch.delenv("DISCORD_ANON_BOT_TOKEN", raising=False)
    import bot, config, cooldown, storage, views  # noqa: F401


def test_bot_object_and_commands_build_without_connecting():
    import bot
    from storage import Storage
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        b = bot.AnonWorryBot(Storage(Path(d) / "s.json"))
        names = {c.name for c in b.tree.get_commands()}
        assert names == {"고민", "고민방설정", "입장방설정", "쉬는방음악설정", "쉬는방음악끄기", "지금방송"}
        assert not b.intents.message_content


def test_persistent_views_have_fixed_ids():
    import config
    from views import GuideView, PostView

    ids = {c.custom_id for v in (PostView(), GuideView()) for c in v.children}
    assert ids == {config.CID_EMPATHY, config.CID_NEW_WORRY, config.CID_GUIDE_NEW_WORRY}
    assert PostView().is_persistent() and GuideView().is_persistent()


def test_number_persistence(tmp_path):
    from storage import Storage

    f = tmp_path / "state.json"
    s = Storage(f)
    assert [s.next_worry_number() for _ in range(3)] == [1, 2, 3]
    s.register_post(111, 3)
    s.register_post(222, 2)
    assert s.next_empathy_number(111) == 1
    assert s.next_empathy_number(111) == 2
    assert s.next_empathy_number(222) == 1
    s.set_channel(9, 99)

    s2 = Storage(f)  # "재시작"
    assert s2.next_worry_number() == 4
    assert s2.next_empathy_number(111) == 3
    assert s2.next_empathy_number(222) == 2
    assert s2.get_channel(9) == 99


def test_corrupt_file_does_not_crash(tmp_path):
    from storage import Storage

    f = tmp_path / "state.json"
    f.write_text("{not json", encoding="utf-8")
    assert Storage(f).next_worry_number() == 1


def test_cooldown():
    from cooldown import Cooldown

    now = [100.0]
    c = Cooldown(60, clock=lambda: now[0])
    assert c.remaining(1) == 0
    c.start(1)
    assert 59 < c.remaining(1) <= 60
    assert c.remaining(2) == 0
    now[0] += 61
    assert c.remaining(1) == 0


def test_cooldown_stores_no_raw_id_and_salt_differs():
    from cooldown import Cooldown

    a, b = Cooldown(60), Cooldown(60)
    a.start(123456789)
    b.start(123456789)
    assert "123456789" not in "".join(a._until)
    assert set(a._until) != set(b._until)  # 프로세스마다 salt 가 달라요


FORBIDDEN = ("user_id", "userid", "author", "username", "user_name", "discriminator",
             "display_name", "nick", "member")


def _walk(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def test_saved_data_has_no_author_identifiers(tmp_path):
    from storage import Storage

    f = tmp_path / "state.json"
    s = Storage(f)
    n = s.next_worry_number()
    s.set_channel(1, 2)
    s.register_post(3, n)
    s.next_empathy_number(3)
    s.set_thread(3, 3)
    raw = f.read_text(encoding="utf-8").lower()
    for key in _walk(json.loads(raw)):
        assert not any(bad in key.lower() for bad in FORBIDDEN), key
    for bad in FORBIDDEN:
        assert bad not in raw


def test_source_never_writes_user_identity():
    """코드에서 user 의 이름/표시이름을 꺼내 쓰는 곳이 없어야 해요."""
    for name in ("bot.py", "views.py", "storage.py", "cooldown.py"):
        src = (ROOT / name).read_text(encoding="utf-8")
        for bad in ("user.name", "display_name", "discriminator", "user.mention", "global_name"):
            assert bad not in src, (name, bad)


def _clean_env():
    env = {k: v for k, v in os.environ.items() if k != "DISCORD_ANON_BOT_TOKEN"}
    env["HOME"] = "/nonexistent"
    return env


def test_entry_without_token_prints_korean_and_exits_nonzero(tmp_path):
    # .env 가 repo 에 있어도 영향 없게, 빈 토큰을 명시
    env = _clean_env()
    env["DISCORD_ANON_BOT_TOKEN"] = ""
    if (ROOT / ".env").exists():
        pytest.skip(".env 가 있어서 건너뜀")
    r = subprocess.run([sys.executable, str(ROOT / "bot.py")], env=env,
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 2
    assert "토큰" in r.stdout and "DISCORD_ANON_BOT_TOKEN" in r.stdout


def test_run_sh_without_token_exits_without_looping():
    if (ROOT / ".env").exists():
        pytest.skip(".env 가 있어서 건너뜀")
    env = _clean_env()
    env["DISCORD_ANON_BOT_TOKEN"] = ""
    r = subprocess.run(["bash", str(ROOT / "run.sh")], env=env,
                       capture_output=True, text=True, timeout=30)
    assert r.returncode != 0
    assert "토큰" in r.stdout
    assert "다시 시작" not in r.stdout  # 재시작 루프에 들어가지 않음


def test_ensure_running_without_token(tmp_path):
    """토큰이 없으면 한국어 안내 + 비정상 종료, 남는 프로세스 없음 (반복 실행도 OK)."""
    import shutil

    work = tmp_path / "proj"
    work.mkdir()
    for name in ["bot.py", "config.py", "cooldown.py", "storage.py", "views.py", "welcome.py", "music.py",
                 "run.sh", "ensure_running.sh", "requirements.txt"]:
        shutil.copy(ROOT / name, work / name)
    (work / ".venv").symlink_to(ROOT / ".venv")  # .env 는 복사하지 않아요
    env = {**os.environ, "DISCORD_ANON_BOT_TOKEN": ""}
    for _ in range(2):
        r = subprocess.run(["bash", str(work / "ensure_running.sh")], cwd=work, env=env,
                           capture_output=True, text=True, timeout=60)
        assert r.returncode != 0
        assert "토큰" in r.stdout
        assert not (work / "logs" / "bot.pid").exists()
    ps = subprocess.run(["pgrep", "-f", str(work)], capture_output=True, text=True)
    assert ps.stdout.strip() == ""
