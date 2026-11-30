"""익명 고민봇 진입점.  실행: ./run.sh  또는  .venv/bin/python bot.py"""
import logging
import sys
from typing import Optional

import discord
from discord import app_commands

import config
from storage import Storage
import music
import welcome
from views import GuideView, PostView, WorryModal, init_services, services

log = logging.getLogger("anonworry")


def make_intents(members: bool) -> discord.Intents:
    """기본 intents + (선택) 서버 멤버 인텐트. Message Content Intent 는 필요 없어요."""
    intents = discord.Intents.default()
    intents.members = members
    return intents


class AnonWorryBot(discord.Client):
    def __init__(self, storage: Storage, members: bool = True):
        super().__init__(intents=make_intents(members))
        self.members_enabled = members
        self.tree = app_commands.CommandTree(self)
        init_services(storage)
        self.music = music.MusicController(self, storage)
        register_commands(self.tree)

    async def setup_hook(self):
        # 재시작해도 옛 메시지의 버튼이 동작하도록 Persistent View 등록
        self.add_view(PostView())
        self.add_view(GuideView())
        await self.tree.sync()

    async def on_ready(self):
        log.info("봇이 준비됐어요! (서버 %d개)", len(self.guilds))
        self.music.start_watchdog()  # 중복 시작은 알아서 막아요
        try:
            dave_problem = music.davey_warning()
            if dave_problem:
                log.warning(dave_problem)  # 경고만 하고 음악은 그대로 시도해요
            problem = music.missing_environment()
            if problem:
                log.warning(problem)  # 고민/환영 기능은 그대로 동작해요
            else:
                await self.music.evaluate_all()
        except Exception as e:
            log.error("쉬는방 음악 시작 실패: %s", type(e).__name__)

    async def close(self):
        self.music.stop_watchdog()
        await super().close()

    async def on_voice_state_update(self, member, before, after):
        try:
            await self.music.on_voice_state_update(member, before, after)
        except Exception as e:
            log.error("쉬는방 음악 이벤트 오류: %s", type(e).__name__)

    async def on_member_join(self, member: discord.Member):
        channel_id = services().storage.get_welcome_channel(member.guild.id)
        if not channel_id:
            return  # 입장방을 안 정한 서버
        channel = member.guild.get_channel(channel_id)
        if channel is None:
            log.error("환영 카드 실패: 채널을 찾을 수 없어요")
            return
        try:
            await channel.send(
                embed=welcome.build_embed(member, member.guild),
                view=welcome.build_view(member.guild),
                allowed_mentions=discord.AllowedMentions(users=[member]),
            )
        except Exception as e:  # 에러 종류만 기록 (멤버 정보 없음)
            log.error("환영 카드 실패: %s", type(e).__name__)


def register_commands(tree: app_commands.CommandTree):
    @tree.command(name="고민", description="익명으로 고민을 털어놓아요")
    @app_commands.guild_only()
    async def worry(interaction: discord.Interaction):
        await interaction.response.send_modal(WorryModal())

    @tree.command(name="고민방설정", description="익명 고민이 올라올 채널을 정해요 (관리자 전용)")
    @app_commands.describe(채널="고민이 올라올 텍스트 채널")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def setup_channel(interaction: discord.Interaction, 채널: discord.TextChannel):
        me = 채널.guild.me
        perms = 채널.permissions_for(me)
        missing = [
            name
            for name, ok in {
                "View Channels": perms.view_channel,
                "Send Messages": perms.send_messages,
                "Embed Links": perms.embed_links,
                "Read Message History": perms.read_message_history,
                "Create Public Threads": perms.create_public_threads,
                "Send Messages in Threads": perms.send_messages_in_threads,
            }.items()
            if not ok
        ]
        if missing:
            await interaction.response.send_message(
                "그 채널에서 봇 권한이 부족해 😢 이 권한을 켜 줘: " + ", ".join(missing),
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)
        guide = discord.Embed(
            title="🌿 쾌락주의 익명 고민방",
            description=(
                "지친 마음, 여기서는 편하게 내려놓아도 돼요.\n"
                "아래 버튼을 누르면 **누가 썼는지 남지 않게** 고민을 올릴 수 있어요.\n\n"
                f"💬 {config.EMPATHY_NOTICE}."
            ),
            color=discord.Color.from_rgb(150, 170, 220),
        )
        try:
            await 채널.send(embed=guide, view=GuideView())
        except discord.HTTPException:
            await interaction.followup.send(
                "안내 메시지를 올리지 못했어 😢 봇 권한을 확인해 줘!", ephemeral=True
            )
            return
        services().storage.set_channel(interaction.guild_id, 채널.id)
        await interaction.followup.send(
            f"고민방을 {채널.mention} 으로 정했어 🌿 안내 메시지도 올려 뒀어!", ephemeral=True
        )

    @tree.command(name="입장방설정", description="새 멤버 환영 카드가 올라올 채널을 정해요 (관리자 전용)")
    @app_commands.describe(채널="환영 카드가 올라올 텍스트 채널 (비우면 지금 채널)")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def setup_welcome(
        interaction: discord.Interaction, 채널: Optional[discord.TextChannel] = None
    ):
        target = 채널 or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await interaction.response.send_message(
                "여기선 정할 수 없어 😢 환영 카드가 올라올 텍스트 채널을 골라 줘!", ephemeral=True
            )
            return
        services().storage.set_welcome_channel(interaction.guild_id, target.id)
        perms = target.permissions_for(target.guild.me)
        missing = [
            name
            for name, ok in {
                "View Channels": perms.view_channel,
                "Send Messages": perms.send_messages,
                "Embed Links": perms.embed_links,
            }.items()
            if not ok
        ]
        text = f"입장방을 {target.mention} 으로 정했어 🛏️ 새 손님이 오면 여기에 환영 카드가 올라와!"
        if missing:
            text += "\n근데 그 채널에서 봇 권한이 부족해 😢 이 권한을 켜 줘: " + ", ".join(missing)
        if not getattr(interaction.client, "members_enabled", True):
            text += (
                "\n참고로 지금은 서버 멤버 인텐트가 꺼져 있어서 카드가 안 올라가. "
                "Developer Portal > Bot > Privileged Gateway Intents 에서 Server Members Intent 를 켜고 "
                "봇을 다시 켜 줘!"
            )
        await interaction.response.send_message(text, ephemeral=True)

    def _schedule_line() -> str:
        if not music.cycle_enabled():
            return "🕒 지금은 스케줄 없이 항상 들어와 있어."
        cyc, act = music.cycle_minutes()
        rest = cyc - act
        return (f"🕒 한국 시간 {music.format_minutes(cyc)} 주기로 앞 {music.format_minutes(act)}은 들어와서 틀고, "
                f"마지막 {music.format_minutes(rest)}은 쉬어 (00:00부터 {music.format_minutes(cyc)} 블록)\n"
                f"지금은 {_schedule_now()}")

    def _schedule_now() -> str:
        active, change = music.voice_window(music.now_kst())
        if active:
            return f"접속 시간이고 {music.hhmm(change)}(KST)까지야"
        return f"쉬는 시간이고 {music.hhmm(change)}(KST)에 다시 들어올게"

    @tree.command(name="쉬는방음악설정", description="쉬는방에서 잔잔한 고전음악을 틀어요 (관리자 전용)")
    @app_commands.describe(채널="음악을 틀 음성 채널 (비우면 지금 들어와 있는 음성 채널)")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def setup_music(
        interaction: discord.Interaction, 채널: Optional[discord.VoiceChannel] = None
    ):
        target = 채널 or interaction.channel
        if not isinstance(target, discord.VoiceChannel):
            await interaction.response.send_message(
                "음성 채널을 골라 줘! `채널` 칸에서 쉬는방 음성 채널을 선택하면 돼 🎧", ephemeral=True
            )
            return
        missing = music.missing_permissions(target)
        problem = music.missing_environment()
        storage = services().storage
        storage.set_music(interaction.guild_id, target.id, True)
        text = f"쉬는방 음악을 {target.mention} 에 정했어 🎻 사람이 없어도, 사람만 있어도 잔잔한 고전음악이 나올 거야!"
        if missing:
            text += "\n근데 그 채널에서 봇 권한이 부족해 😢 이 권한을 켜 줘: " + ", ".join(missing)
            text += "\n(초대 링크에 Connect/Speak 가 없었다면 봇을 다시 초대해야 할 수도 있어)"
        if problem:
            text += "\n" + problem
        text += "\n" + _schedule_line()
        await interaction.response.defer(ephemeral=True)
        if not missing and not problem:
            await interaction.client.music.evaluate(interaction.guild)
            kind, _ = interaction.client.music.status(interaction.guild)
            if kind != "playing":
                text += "\n지금은 다른 봇이 있거나 접속 중이야. 잠시 뒤에 `/지금방송` 으로 확인해 줘!"
        await interaction.followup.send(text, ephemeral=True)

    @tree.command(name="쉬는방음악끄기", description="쉬는방 음악을 끄고 나가요 (관리자 전용)")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def stop_music(interaction: discord.Interaction):
        services().storage.disable_music(interaction.guild_id)
        await interaction.client.music.stop(interaction.guild)
        await interaction.response.send_message(
            "쉬는방 음악을 껐어 🌙 다시 켜려면 `/쉬는방음악설정` 을 쓰면 돼!", ephemeral=True
        )

    @tree.command(name="지금방송", description="쉬는방 음악이 지금 나오는지 알려줘요")
    @app_commands.guild_only()
    async def now_playing(interaction: discord.Interaction):
        kind, track = interaction.client.music.status(interaction.guild)
        _, change = interaction.client.music.schedule()
        until = f" ({music.hhmm(change)} KST 까지)" if change else ""
        if kind == "resting":
            text = f"지금은 잠깐 쉬는 시간이야 😴 {music.hhmm(music.next_join_time(music.now_kst()))}(KST)에 다시 들어올게"
        elif kind == "playing" and track:
            text = f"🎻 지금 나오는 곡: **{track.display}**{until}"
        elif kind == "playing":
            text = f"🎻 쉬는방에서 음악이 나오는 중이야!{until}"
        elif kind == "waiting":
            text = "⏳ 지금은 쉬고 있어. 다른 봇이 방에 있거나 다시 들어가는 중일 거야. 곧 다시 틀게!" + until
        else:
            text = "🌙 쉬는방 음악은 꺼져 있어. 관리자가 `/쉬는방음악설정` 으로 켤 수 있어!"
        await interaction.response.send_message(text, ephemeral=True)

    @tree.error
    async def on_tree_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.MissingPermissions):
            text = "이 명령어는 서버 관리 권한이 있는 사람만 쓸 수 있어 🙏"
        else:
            # 에러 종류만 기록 (유저 정보 없음)
            log.error("명령어 오류: %s", type(error).__name__)
            text = "미안, 뭔가 문제가 생겼어 😢 잠시 뒤에 다시 해 줄래?"
        try:
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        except discord.HTTPException:
            pass


def load_env():
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(config.BASE_DIR / ".env")


def run_with_fallback(token: str, storage: Storage, members: bool, bot_factory=AnonWorryBot) -> int:
    """멤버 인텐트로 먼저 접속하고, 포털에서 꺼져 있어 거절되면 끈 채로 다시 접속해요."""
    try:
        bot_factory(storage, members=members).run(token, log_handler=None)
    except discord.PrivilegedIntentsRequired:
        if not members:
            raise
        log.warning(config.MEMBERS_INTENT_OFF_WARNING)
        bot_factory(storage, members=False).run(token, log_handler=None)
    return 0


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    load_env()
    token = config.get_token()
    if not token:
        print(config.MISSING_TOKEN_MESSAGE)
        return config.EXIT_TOKEN_PROBLEM
    if "--check-token" in argv:
        return 0

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    storage = Storage(config.STATE_FILE)
    try:
        return run_with_fallback(token, storage, config.members_intent_wanted())
    except discord.LoginFailure:
        print(config.BAD_TOKEN_MESSAGE)
        return config.EXIT_TOKEN_PROBLEM


if __name__ == "__main__":
    sys.exit(main())
