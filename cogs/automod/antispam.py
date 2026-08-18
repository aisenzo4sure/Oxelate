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

import time
from collections import defaultdict, deque

import discord

from utils.automod_runtime import BaseAutomodFilter


class AntiSpam(BaseAutomodFilter):
    filter_key = "spam"
    threshold = 6
    window_seconds = 6

    def __init__(self, bot):
        super().__init__(bot)
        self.messages: dict[tuple[int, int], deque[float]] = defaultdict(deque)

    async def violation_reason(self, message: discord.Message) -> str | None:
        key = (message.guild.id, message.author.id)
        now = time.monotonic()
        bucket = self.messages[key]
        bucket.append(now)
        while bucket and now - bucket[0] > self.window_seconds:
            bucket.popleft()
        if len(bucket) < self.threshold:
            return None
        bucket.clear()
        return f"Message spam detected ({self.threshold} messages in {self.window_seconds}s)"


async def setup(bot):
    await bot.add_cog(AntiSpam(bot))
