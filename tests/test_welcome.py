import json
from types import SimpleNamespace

import discord
import pytest

import bot
import config
import welcome
from storage import Storage


def ch(name, cid, cls=discord.TextChannel):
    """접속 없이 쓰는 가짜 채널 (실제 클래스의 서브클래스라 isinstance 가 맞아요)."""

    class Fake(cls):
        mention = f"<#{cid}>"
        jump_url = f"https://discord.com/channels/1/{cid}"

        def __init__(self):
            self.name = name
            self.id = cid

    return Fake()


def guild(*chs):
    return SimpleNamespace(channels=list(chs))


def member():
    return SimpleNamespace(
        mention="<@42>", display_avatar=SimpleNamespace(url="https://cdn.example/a.png")
    )


def test_find_channel_ignores_decoration():
    g = guild(ch("🛏️쉬는방", 1), ch("┃📜｜한문장✨", 2), ch("잡담", 3))
    assert welcome.find_channel(g, "쉬는방").id == 1
    assert welcome.find_channel(g, "한문장").id == 2
    assert welcome.find_channel(g, "노래신청방") is None
    assert welcome.find_channel(guild(ch("한문장", 5)), "한문장").id == 5


def test_category_not_matched():
    cat = ch("쉬는방 카테고리", 9, discord.CategoryChannel)
    assert welcome.find_channel(guild(cat), "쉬는방") is None


def test_embed_fields_with_rest_room():
    e = welcome.build_embed(member(), guild(ch("🛏️쉬는방", 7)))
    assert e.title == "🛏️ 새 손님이 쉬러 왔어요"
    assert e.color.value == 0xD9C6F7
    assert e.description.startswith("<@42> 님, 쾌락주의에 오신 걸 환영해요.")
    assert "<#7>에 들어와서 음악 듣다 가세요." in e.description
    assert e.thumbnail.url == "https://cdn.example/a.png"


def test_embed_rest_room_fallback():
    e = welcome.build_embed(member(), guild(ch("잡담", 1)))
    assert "🛏️쉬는방에 들어와서 음악 듣다 가세요." in e.description


def test_buttons_omit_only_missing():
    v = welcome.build_view(guild(ch("😊채팅방", 1), ch("🤫｜비밀고민방", 3), ch("📜한문장", 4)))
    assert [(b.label, b.url, b.style) for b in v.children] == [
        ("😊 채팅방", "https://discord.com/channels/1/1", discord.ButtonStyle.link),
        ("🤫 비밀고민방", "https://discord.com/channels/1/3", discord.ButtonStyle.link),
    ]
    assert welcome.build_view(guild(ch("잡담", 1))) is None
    assert [b.label for b in welcome.build_view(guild(ch("비밀고민방", 3), ch("노래신청방", 2), ch("채팅방", 1))).children] == [
        "😊 채팅방", "🎶 노래신청방", "🤫 비밀고민방"]
    # 텍스트 채널만: 이름에 채팅방이 든 음성 채널은 링크하지 않아요
    assert welcome.build_view(guild(ch("채팅방", 1, discord.VoiceChannel))) is None


def test_welcome_storage_roundtrip_keeps_worry_data(tmp_path):
    f = tmp_path / "state.json"
    s = Storage(f)
    n = s.next_worry_number()
    s.set_channel(1, 10)
    s.register_post(5, n)
    s.set_welcome_channel(1, 20)
    s.set_welcome_channel(2, 30)
    s2 = Storage(f)
    assert s2.get_welcome_channel(1) == 20 and s2.get_welcome_channel(2) == 30
    assert s2.get_welcome_channel(3) is None
    assert s2.get_channel(1) == 10 and s2.get_post(5)["number"] == n
    assert s2.next_worry_number() == 2
    raw = json.loads(f.read_text(encoding="utf-8"))
    assert set(raw) == {"worry_counter", "channels", "posts", "welcome_channels", "idle_music"}
    for bad in ("author", "user", "member", "name", "nick"):
        assert bad not in f.read_text(encoding="utf-8").lower()


def test_old_state_file_without_welcome_key(tmp_path):
    f = tmp_path / "state.json"
    f.write_text(json.dumps({"worry_counter": 4, "channels": {"1": 2}, "posts": {}}))
    s = Storage(f)
    assert s.get_welcome_channel(1) is None
    s.set_welcome_channel(1, 3)
    assert Storage(f).next_worry_number() == 5


def test_make_intents():
    assert bot.make_intents(True).members is True
    assert bot.make_intents(False).members is False
    assert not bot.make_intents(True).message_content


def test_env_override(monkeypatch):
    monkeypatch.delenv(config.MEMBERS_INTENT_ENV_NAME, raising=False)
    assert config.members_intent_wanted() is True
    for v in ("off", "0", "False", "no"):
        monkeypatch.setenv(config.MEMBERS_INTENT_ENV_NAME, v)
        assert config.members_intent_wanted() is False


def test_fallback_retries_without_members(tmp_path):
    calls = []

    class Fake:
        def __init__(self, storage, members=True):
            self.members = members

        def run(self, token, log_handler=None):
            calls.append(self.members)
            if self.members:
                raise discord.PrivilegedIntentsRequired(None)

    assert bot.run_with_fallback("t", None, True, bot_factory=Fake) == 0
    assert calls == [True, False]


def test_no_retry_when_members_already_off():
    class Fake:
        def __init__(self, storage, members=True):
            pass

        def run(self, token, log_handler=None):
            raise discord.PrivilegedIntentsRequired(None)

    with pytest.raises(discord.PrivilegedIntentsRequired):
        bot.run_with_fallback("t", None, False, bot_factory=Fake)


def test_welcome_command_registered(tmp_path):
    b = bot.AnonWorryBot(Storage(tmp_path / "s.json"), members=False)
    cmd = b.tree.get_command("입장방설정")
    assert cmd is not None and b.members_enabled is False
    assert [p.name for p in cmd.parameters] == ["채널"]
    assert cmd.parameters[0].required is False
    assert cmd.guild_only
