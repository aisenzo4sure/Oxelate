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

"""Send privacy-conscious command and blacklist events to configured webhooks."""

from __future__ import annotations

import aiohttp
import discord
from discord.ext import commands

from utils.config import BotName, whBL, whCL


class DeploymentLogs(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.session: aiohttp.ClientSession | None = None

    async def cog_load(self) -> None:
        self.session = aiohttp.ClientSession()

    async def cog_unload(self) -> None:
        if self.session and not self.session.closed:
            await self.session.close()

    async def _send(self, webhook_url: str, embed: discord.Embed) -> None:
        if not webhook_url or not self.session:
            return
        try:
            webhook = discord.Webhook.from_url(webhook_url, session=self.session)
            await webhook.send(
                username=f"{BotName} Logs",
                embed=embed,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except (aiohttp.ClientError, discord.HTTPException, ValueError) as error:
            print(f"Webhook log delivery failed: {type(error).__name__}")

    @commands.Cog.listener()
    async def on_command_completion(self, ctx: commands.Context) -> None:
        if ctx.command is None:
            return

        qualified_name = ctx.command.qualified_name
        is_blacklist_action = qualified_name.startswith("blacklist ")
        embed = discord.Embed(
            title="Blacklist action" if is_blacklist_action else "Command used",
            color=discord.Color.red() if is_blacklist_action else discord.Color.blurple(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Command", value=f"`{qualified_name}`", inline=False)
        embed.add_field(
            name="User",
            value=f"{ctx.author} (`{ctx.author.id}`)",
            inline=False,
        )
        if ctx.guild:
            embed.add_field(
                name="Server",
                value=f"{ctx.guild.name} (`{ctx.guild.id}`)",
                inline=False,
            )
            embed.add_field(
                name="Channel",
                value=f"{getattr(ctx.channel, 'name', 'unknown')} (`{ctx.channel.id}`)",
                inline=False,
            )
        else:
            embed.add_field(name="Location", value="Direct message", inline=False)

        await self._send(whBL if is_blacklist_action else whCL, embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(DeploymentLogs(bot))
