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


class AntiEmojiSpam(BaseAutomodFilter):
    filter_key = "emoji"
    threshold = 5
    custom_emoji = re.compile(r"<a?:[A-Za-z0-9_]+:\d+>")
    unicode_emoji = re.compile(
        "[\U0001F1E6-\U0001F1FF\U0001F300-\U0001FAFF\u2600-\u27BF]"
    )

    async def violation_reason(self, message: discord.Message) -> str | None:
        count = len(self.custom_emoji.findall(message.content))
        count += len(self.unicode_emoji.findall(message.content))
        if count <= self.threshold:
            return None
        return f"Emoji spam detected ({count} emojis)"


async def setup(bot):
    await bot.add_cog(AntiEmojiSpam(bot))
