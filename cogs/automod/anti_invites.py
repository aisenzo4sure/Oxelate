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


class AntiInvite(BaseAutomodFilter):
    filter_key = "invites"
    invite_pattern = re.compile(
        r"(?:https?://)?(?:www\.)?"
        r"(?:discord\.gg|discordapp\.com/invite|discord\.com/invite)/[^\s]+",
        re.IGNORECASE,
    )

    async def violation_reason(self, message: discord.Message) -> str | None:
        match = self.invite_pattern.search(message.content)
        if match is None:
            return None
        invite_code = match.group(0).rstrip("/").split("/")[-1]
        try:
            own_invites = await message.guild.invites()
        except (discord.Forbidden, discord.HTTPException):
            own_invites = []
        if any(invite.code.lower() == invite_code.lower() for invite in own_invites):
            return None
        return "Posted an external Discord invite"


async def setup(bot):
    await bot.add_cog(AntiInvite(bot))
