"""입장 환영 카드 만들기. 디스코드에 접속하지 않아도 테스트할 수 있게 따로 뒀어요.

멤버의 ID / 이름 / 별명은 저장하지도 기록하지도 않아요. (멘션과 아바타는 카드에만 써요)
"""
import discord

WELCOME_COLOR = 0xD9C6F7
WELCOME_TITLE = "🛏️ 새 손님이 쉬러 왔어요"
REST_ROOM_KEYWORD = "쉬는방"
REST_ROOM_FALLBACK = "🛏️쉬는방"

# (버튼 라벨, 채널 이름에 들어 있어야 하는 말, 텍스트 채널만 찾을지)
LINK_BUTTONS = (
    ("😊 채팅방", "채팅방", True),
    ("🎶 노래신청방", "노래신청방", False),
    ("🤫 비밀고민방", "비밀고민방", False),
)


def find_channel(guild, keyword: str, text_only: bool = False):
    """이름에 keyword 가 들어 있는 채널을 찾아요 (이모지/장식은 무시). 없으면 None."""
    for ch in getattr(guild, "channels", []):
        if isinstance(ch, discord.CategoryChannel):
            continue
        if text_only and not isinstance(ch, discord.TextChannel):
            continue
        if keyword in ch.name:
            return ch
    return None


def build_embed(member, guild) -> discord.Embed:
    rest = find_channel(guild, REST_ROOM_KEYWORD)
    rest_text = rest.mention if rest else REST_ROOM_FALLBACK
    embed = discord.Embed(
        title=WELCOME_TITLE,
        description=(
            f"{member.mention} 님, 쾌락주의에 오신 걸 환영해요. "
            "여긴 아무것도 안 해도 되는 방이에요. "
            f"{rest_text}에 들어와서 음악 듣다 가세요."
        ),
        color=discord.Color(WELCOME_COLOR),
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    return embed


def build_view(guild):
    """찾은 채널만 링크 버튼으로 만들어요. 하나도 없으면 None."""
    view = discord.ui.View(timeout=None)
    for label, keyword, text_only in LINK_BUTTONS:
        ch = find_channel(guild, keyword, text_only)
        if ch is not None:
            view.add_item(
                discord.ui.Button(style=discord.ButtonStyle.link, label=label, url=ch.jump_url)
            )
    return view if view.children else None
