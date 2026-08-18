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

import discord

from utils.automod_runtime import BaseAutomodFilter


class AntiMassMention(BaseAutomodFilter):
    filter_key = "mentions"
    threshold = 5

    async def violation_reason(self, message: discord.Message) -> str | None:
        mention_count = len({member.id for member in message.mentions})
        mention_count += len({role.id for role in message.role_mentions})
        mention_count += 1 if message.mention_everyone else 0
        if mention_count < self.threshold:
            return None
        return f"Mass mention detected ({mention_count} targets)"


async def setup(bot):
    await bot.add_cog(AntiMassMention(bot))
