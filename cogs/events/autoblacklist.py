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

"""Guard against previously blacklisted guilds.

Permanent blacklist entries are intentionally controlled by Oxelate owners through
the blacklist commands. Normal bursts of commands never permanently blacklist a
user or make the bot leave a legitimate server.
"""

from __future__ import annotations

import aiosqlite
from discord.ext import commands


class BlacklistGuard(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.database_path = "database/block.db"

    async def cog_load(self) -> None:
        async with aiosqlite.connect(self.database_path) as database:
            await database.execute(
                """
                CREATE TABLE IF NOT EXISTS user_blacklist (
                    user_id INTEGER PRIMARY KEY,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            await database.execute(
                """
                CREATE TABLE IF NOT EXISTS guild_blacklist (
                    guild_id INTEGER PRIMARY KEY,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            await database.commit()

    @commands.Cog.listener()
    async def on_guild_join(self, guild) -> None:
        async with aiosqlite.connect(self.database_path) as database:
            async with database.execute(
                "SELECT 1 FROM guild_blacklist WHERE guild_id = ?", (guild.id,)
            ) as cursor:
                if await cursor.fetchone():
                    await guild.leave()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(BlacklistGuard(bot))
