"""모달(입력창)과 버튼(Persistent View).

모든 답장은 ephemeral(나만 보임)이고, 유저 ID/이름은 어디에도 쓰거나 남기지 않아요.
유저 ID는 도배 방지(해시)에만 잠깐 쓰여요.
"""
import asyncio
import logging

import discord

import config
from cooldown import Cooldown
from storage import Storage

log = logging.getLogger("anonworry")


class Services:
    """저장소/도배방지처럼 모두가 같이 쓰는 것들."""

    def __init__(self, storage: Storage):
        self.storage = storage
        self.worry_cooldown = Cooldown(config.WORRY_COOLDOWN_SECONDS)
        self.empathy_cooldown = Cooldown(config.EMPATHY_COOLDOWN_SECONDS)
        self.thread_lock = asyncio.Lock()


_services = None


def init_services(storage: Storage) -> Services:
    global _services
    _services = Services(storage)
    return _services


def services() -> Services:
    if _services is None:
        raise RuntimeError("services not initialised")
    return _services


def _cooldown_text(seconds: float) -> str:
    return f"앗, 조금만 천천히 해요 🌿 {int(seconds) + 1}초 뒤에 다시 시도해 줘!"


async def _reply(interaction: discord.Interaction, text: str):
    """항상 ephemeral로 답장해요. (defer 했으면 followup으로)"""
    if interaction.response.is_done():
        await interaction.followup.send(text, ephemeral=True)
    else:
        await interaction.response.send_message(text, ephemeral=True)


async def _safe_error(interaction: discord.Interaction, error: Exception):
    # 에러 종류만 남겨요. 유저 정보가 섞일 수 있어서 상세 내용/트레이스백은 안 남겨요.
    log.error("모달 처리 중 오류: %s", type(error).__name__)
    try:
        await _reply(interaction, "미안, 뭔가 문제가 생겼어 😢 잠시 뒤에 다시 해 줄래?")
    except discord.HTTPException:
        pass


# ---------------------------------------------------------------- 고민 모달
class WorryModal(discord.ui.Modal, title="🤫 익명으로 고민 털어놓기"):
    content = discord.ui.TextInput(
        label="고민 내용",
        style=discord.TextStyle.paragraph,
        placeholder="여기 쓴 글은 누가 썼는지 남지 않아요. 편하게 적어 줘 🌿",
        min_length=1,
        max_length=config.WORRY_MAX_LENGTH,
        required=True,
    )

    async def on_submit(self, interaction: discord.Interaction):
        svc = services()
        left = svc.worry_cooldown.remaining(interaction.user.id)
        if left > 0:
            await _reply(interaction, _cooldown_text(left))
            return

        channel_id = (
            svc.storage.get_channel(interaction.guild_id) if interaction.guild_id else None
        )
        if channel_id is None:
            await _reply(
                interaction,
                "아직 고민방이 정해지지 않았어 🥲 관리자에게 `/고민방설정` 을 부탁해 줘!",
            )
            return

        await interaction.response.defer(ephemeral=True)

        channel = interaction.client.get_channel(channel_id)
        if channel is None:
            try:
                channel = await interaction.client.fetch_channel(channel_id)
            except discord.HTTPException:
                channel = None
        if channel is None:
            await _reply(
                interaction,
                "고민방을 찾을 수 없어 😢 관리자에게 `/고민방설정` 을 다시 부탁해 줘!",
            )
            return

        number = svc.storage.next_worry_number()
        embed = discord.Embed(
            title=f"🤫 익명 고민 #{number}",
            description=self.content.value,
            color=discord.Color.from_rgb(150, 170, 220),
        )
        embed.set_footer(text=f"🌿 {config.EMPATHY_NOTICE}")
        try:
            message = await channel.send(embed=embed, view=PostView())
        except discord.Forbidden:
            await _reply(
                interaction,
                "고민방에 글을 쓸 권한이 없어 😢 관리자에게 봇 권한을 확인해 달라고 해 줘!",
            )
            return
        except discord.HTTPException:
            await _reply(interaction, "글을 올리다가 문제가 생겼어 😢 잠시 뒤에 다시 해 줄래?")
            return

        svc.storage.register_post(message.id, number)
        svc.worry_cooldown.start(interaction.user.id)
        await _reply(interaction, f"고민 #{number} 을 익명으로 올렸어 🌿 용기 내줘서 고마워.")

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        await _safe_error(interaction, error)


# ---------------------------------------------------------------- 공감 모달
class EmpathyModal(discord.ui.Modal, title="💬 익명으로 공감 남기기"):
    content = discord.ui.TextInput(
        label="공감 한마디",
        style=discord.TextStyle.paragraph,
        placeholder="조언보다는 따뜻한 공감을 남겨 줘 🌿",
        min_length=1,
        max_length=config.EMPATHY_MAX_LENGTH,
        required=True,
    )

    def __init__(self, message: discord.Message, client: discord.Client):
        super().__init__()
        self.message = message
        self.client = client

    async def _get_or_create_thread(self, number: int):
        """고민 글에 붙은 스레드를 찾고, 없으면 공개 스레드를 만들어요.
        (메시지에서 만든 스레드는 ID가 메시지 ID와 같아요.)"""
        svc = services()
        message = self.message
        async with svc.thread_lock:
            thread = message.thread
            if thread is None and message.guild is not None:
                thread = message.guild.get_thread(message.id)
            if thread is None:
                try:
                    fetched = await self.client.fetch_channel(message.id)
                    if isinstance(fetched, discord.Thread):
                        thread = fetched
                except discord.NotFound:
                    thread = None
            if thread is None:
                thread = await message.create_thread(
                    name=f"🤫 익명 고민 #{number}",
                    auto_archive_duration=1440,
                )
            svc.storage.set_thread(message.id, thread.id)
            return thread

    async def on_submit(self, interaction: discord.Interaction):
        svc = services()
        left = svc.empathy_cooldown.remaining(interaction.user.id)
        if left > 0:
            await _reply(interaction, _cooldown_text(left))
            return

        await interaction.response.defer(ephemeral=True)

        post = svc.storage.get_post(self.message.id)
        number = post["number"] if post and post["number"] else _number_from_embed(self.message)

        try:
            thread = await self._get_or_create_thread(number)
            k = svc.storage.next_empathy_number(self.message.id, number)
            embed = discord.Embed(
                title=f"익명 공감 #{k}",
                description=self.content.value,
                color=discord.Color.from_rgb(240, 190, 160),
            )
            await thread.send(embed=embed)
        except discord.Forbidden:
            await _reply(
                interaction,
                "스레드를 만들거나 글을 쓸 권한이 없어 😢 관리자에게 봇 권한을 확인해 달라고 해 줘!",
            )
            return
        except discord.HTTPException:
            await _reply(interaction, "공감을 남기다가 문제가 생겼어 😢 잠시 뒤에 다시 해 줄래?")
            return

        svc.empathy_cooldown.start(interaction.user.id)
        await _reply(interaction, "따뜻한 공감을 익명으로 남겼어 💌")

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        await _safe_error(interaction, error)


def _number_from_embed(message: discord.Message) -> int:
    """저장소에 기록이 없는 옛 글이면 임베드 제목에서 번호를 읽어요."""
    if message.embeds and message.embeds[0].title:
        digits = "".join(ch for ch in message.embeds[0].title.split("#")[-1] if ch.isdigit())
        if digits:
            return int(digits)
    return 0


# ---------------------------------------------------------------- 버튼들
class PostView(discord.ui.View):
    """고민 글 아래 붙는 버튼 두 개. 고정 custom_id 라서 재시작 후에도 동작해요."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="💬 익명으로 공감하기",
        style=discord.ButtonStyle.primary,
        custom_id=config.CID_EMPATHY,
    )
    async def empathy(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.message is None:
            await _reply(interaction, "이 글을 찾을 수 없어 😢")
            return
        await interaction.response.send_modal(EmpathyModal(interaction.message, interaction.client))

    @discord.ui.button(
        label="🤫 나도 고민 올리기",
        style=discord.ButtonStyle.secondary,
        custom_id=config.CID_NEW_WORRY,
    )
    async def new_worry(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(WorryModal())


class GuideView(discord.ui.View):
    """고민방 안내 메시지의 '고민 올리기' 버튼."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="고민 올리기",
        emoji="🤫",
        style=discord.ButtonStyle.primary,
        custom_id=config.CID_GUIDE_NEW_WORRY,
    )
    async def new_worry(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(WorryModal())
