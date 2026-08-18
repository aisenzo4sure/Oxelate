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

import re

import discord

from utils.automod_runtime import BaseAutomodFilter


class AntiLink(BaseAutomodFilter):
    filter_key = "links"
    link_pattern = re.compile(r"https?://[^\s]+", re.IGNORECASE)
    allowed_pattern = re.compile(
        r"(?:discord\.(?:gg|io|me|li)|discordapp\.com/invite|discord\.com/invite)"
        r"|(?:tenor\.com|giphy\.com|cdn\.discordapp\.com|media\.discordapp\.net)"
        r"|open\.spotify\.com/track/",
        re.IGNORECASE,
    )

    async def violation_reason(self, message: discord.Message) -> str | None:
        match = self.link_pattern.search(message.content)
        if match is None or self.allowed_pattern.search(match.group(0)):
            return None
        return "Posted an external link"


async def setup(bot):
    await bot.add_cog(AntiLink(bot))
