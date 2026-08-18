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


class AntiCaps(BaseAutomodFilter):
    filter_key = "caps"
    minimum_length = 45
    threshold = 70

    async def violation_reason(self, message: discord.Message) -> str | None:
        letters = [character for character in message.content if character.isalpha()]
        if len(message.content) < self.minimum_length or not letters:
            return None
        percentage = (sum(character.isupper() for character in letters) / len(letters)) * 100
        if percentage <= self.threshold:
            return None
        return f"Excessive capital letters ({percentage:.0f}%)"


async def setup(bot):
    await bot.add_cog(AntiCaps(bot))
