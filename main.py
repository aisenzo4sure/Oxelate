# ╔══════════════════════════════════════════════════════════════╗
# ║                    OXELATE DISCORD BOT                       ║
# ║          Original Developer & Sole Owner: Aisenzo4sure       ║
# ║                                                              ║
# ║  Copyright (c) 2025 Aisenzo4sure — All Rights Reserved       ║
# ║  Unauthorized copying, redistribution, or reuse of this      ║
# ║  source code, in whole or in part, is strictly prohibited.   ║
# ║                                                              ║
# ║  GitHub: https://github.com/Aisenzo4sure                     ║
# ╚══════════════════════════════════════════════════════════════╝

"""Oxelate bot entry point."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
os.chdir(BASE_DIR)
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR / "stats.env")

from discord.ext import commands

from core.Oxelate import Oxelate
from public_stats_api import start_public_stats_api
from utils.config import BotName, TOKEN
from utils.database import init_db

os.environ["JISHAKU_NO_DM_TRACEBACK"] = "True"
os.environ["JISHAKU_HIDE"] = "True"
os.environ["JISHAKU_NO_UNDERSCORE"] = "True"
os.environ["JISHAKU_FORCE_PAGINATOR"] = "True"

client = Oxelate()


@client.command(hidden=True)
@commands.is_owner()
async def guildinfo(ctx: commands.Context, guild_id: int):
    """Show information about a guild cached by Oxelate (owner only)."""
    guild = client.get_guild(guild_id)

    if guild is None:
        return await ctx.send("Guild not found.")

    invites = await guild.invites()
    invite_text = invites[0].url if invites else "No active invite found."

    await ctx.send(
        f"Guild: **{guild.name}** (`{guild.id}`)\n"
        f"Invite: {invite_text}"
    )


@client.command(hidden=True)
@commands.is_owner()
async def find_guild(ctx: commands.Context, channel_id: int):
    """Resolve a cached channel to its guild (owner only)."""
    channel = client.get_channel(channel_id)

    if channel is None or not getattr(channel, "guild", None):
        return await ctx.send("Channel not found or not in cache.")

    await ctx.send(
        f"Channel belongs to **{channel.guild.name}** "
        f"(`{channel.guild.id}`)."
    )


@client.event
async def on_ready():
    print(f"{BotName} is loaded and online.")
    print(f"Logged in as: {client.user} (ID: {client.user.id})")
    print(
        f"Connected to {len(client.guilds)} guilds "
        f"and {len(client.users)} cached users."
    )


async def load_extensions() -> list[tuple[str, Exception]]:
    """Load cogs while allowing optional broken extensions to be skipped."""
    failures: list[tuple[str, Exception]] = []

    for root, directories, files in os.walk("cogs"):
        directories[:] = [
            directory
            for directory in directories
            if directory != "__pycache__"
        ]

        for filename in sorted(files):
            if not filename.endswith(".py") or filename == "__init__.py":
                continue

            module_path = os.path.join(
                root,
                filename[:-3],
            ).replace(os.sep, ".")

            try:
                await client.load_extension(module_path)
            except commands.ExtensionAlreadyLoaded:
                continue
            except Exception as error:
                failures.append((module_path, error))
                print(
                    f"Failed to load {module_path}: "
                    f"{type(error).__name__}: {error}"
                )

    return failures


async def main():
    if not TOKEN:
        raise RuntimeError(
            "Bot token is empty. Set the TOKEN environment variable on your "
            "host, or paste the token into the TOKEN field in info.json."
        )

    os.makedirs("database", exist_ok=True)
    init_db()

    async with client:
        await client.load_extension("jishaku")

        failures = await load_extensions()
        if failures:
            print(
                f"Startup continued with "
                f"{len(failures)} optional extension failure(s)."
            )

        stats_runner = None

        try:
            stats_runner = await start_public_stats_api(client)
            print("Oxelate statistics service started successfully.")
        except Exception as error:
            print(
                f"Statistics service failed to start: "
                f"{type(error).__name__}: {error}"
            )
            print("Oxelate bot will continue starting without live statistics.")

        try:
            await client.start(TOKEN)
        finally:
            if stats_runner is not None:
                await stats_runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
