"""익명 고민봇 진입점.  실행: ./run.sh  또는  .venv/bin/python bot.py"""
import logging
import sys

import discord
from discord import app_commands

import config
from storage import Storage
from views import GuideView, PostView, WorryModal, init_services, services

log = logging.getLogger("anonworry")


class AnonWorryBot(discord.Client):
    def __init__(self, storage: Storage):
        # 기본 intents 만 써요. Message Content Intent 는 필요 없어요.
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)
        init_services(storage)
        register_commands(self.tree)

    async def setup_hook(self):
        # 재시작해도 옛 메시지의 버튼이 동작하도록 Persistent View 등록
        self.add_view(PostView())
        self.add_view(GuideView())
        await self.tree.sync()

    async def on_ready(self):
        log.info("봇이 준비됐어요! (서버 %d개)", len(self.guilds))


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
    bot = AnonWorryBot(Storage(config.STATE_FILE))
    try:
        bot.run(token, log_handler=None)
    except discord.LoginFailure:
        print(config.BAD_TOKEN_MESSAGE)
        return config.EXIT_TOKEN_PROBLEM
    return 0


if __name__ == "__main__":
    sys.exit(main())
