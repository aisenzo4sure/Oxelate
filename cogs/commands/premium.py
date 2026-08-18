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

from __future__ import annotations

import random
import string
from datetime import datetime, timedelta

import aiosqlite
import discord
from discord.ext import commands, tasks

from utils.config import (
    BOT_LOG_CHANNEL_ID,
    BotName,
    HEADQUARTERS_GUILD_ID,
    NOPREFIX_ROLE_ID,
    No_Prefix,
    OWNER_IDS,
    PREMIUM_ROLE_ID,
    serverLink,
)


class PremiumNoPrefixView(discord.ui.View):
    def __init__(self, cog: "Premium", user: discord.User, expires_at: datetime):
        super().__init__(timeout=60)
        self.cog = cog
        self.user = user
        self.expires_at = expires_at

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message(
                "This premium panel belongs to another user.", ephemeral=True
            )
            return False
        return True

    @discord.ui.button(label="Add No Prefix", style=discord.ButtonStyle.green)
    async def add_no_prefix(self, interaction: discord.Interaction, _button):
        async with aiosqlite.connect("database/np.db") as db:
            await db.execute(
                "INSERT OR REPLACE INTO np (id, expiry_time) VALUES (?, ?)",
                (self.user.id, self.expires_at.isoformat()),
            )
            await db.commit()
        await self.cog.update_hq_role(self.user.id, NOPREFIX_ROLE_ID, add=True)
        await interaction.response.send_message(
            "Global no-prefix has been enabled until your premium expires.",
            ephemeral=True,
        )

    @discord.ui.button(label="Remove No Prefix", style=discord.ButtonStyle.red)
    async def remove_no_prefix(self, interaction: discord.Interaction, _button):
        if self.user.id in No_Prefix:
            return await interaction.response.send_message(
                "This account has configured lifetime no-prefix access.", ephemeral=True
            )
        async with aiosqlite.connect("database/np.db") as db:
            await db.execute("DELETE FROM np WHERE id = ?", (self.user.id,))
            await db.commit()
        await self.cog.update_hq_role(self.user.id, NOPREFIX_ROLE_ID, add=False)
        await interaction.response.send_message("Global no-prefix removed.", ephemeral=True)


class Premium(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.check_expired_premium.start()

    async def cog_unload(self):
        self.check_expired_premium.cancel()

    @commands.Cog.listener()
    async def on_ready(self):
        await self.ensure_tables()

    async def ensure_tables(self):
        async with aiosqlite.connect("database/premium_codes.db") as db:
            await db.execute(
                """CREATE TABLE IF NOT EXISTS premium_codes (
                    code TEXT PRIMARY KEY,
                    expires_at TEXT,
                    guild_count INTEGER DEFAULT 1
                )"""
            )
            await db.execute(
                """CREATE TABLE IF NOT EXISTS premium_users (
                    user_id INTEGER,
                    guild_id INTEGER,
                    activated_at TEXT,
                    expires_at TEXT,
                    code TEXT,
                    PRIMARY KEY (user_id, guild_id)
                )"""
            )
            await db.commit()
        async with aiosqlite.connect("database/np.db") as db:
            await db.execute(
                "CREATE TABLE IF NOT EXISTS np (id INTEGER PRIMARY KEY, expiry_time TEXT)"
            )
            await db.commit()

    async def update_hq_role(self, user_id: int, role_id: int, *, add: bool):
        guild = self.bot.get_guild(HEADQUARTERS_GUILD_ID)
        if guild is None:
            return
        member = guild.get_member(int(user_id))
        role = guild.get_role(int(role_id))
        if member is None or role is None:
            return
        try:
            if add and role not in member.roles:
                await member.add_roles(role, reason=f"{BotName} premium update")
            elif not add and role in member.roles:
                await member.remove_roles(role, reason=f"{BotName} premium update")
        except discord.Forbidden:
            pass

    async def log(self, title: str, description: str):
        channel = self.bot.get_channel(BOT_LOG_CHANNEL_ID)
        if channel is None:
            return
        embed = discord.Embed(title=title, description=description, color=0x000000)
        embed.set_footer(text=f"{BotName} • Premium")
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            pass

    def parse_duration(self, duration: str) -> datetime | None:
        if len(duration) < 2:
            return None
        try:
            amount = int(duration[:-1])
        except ValueError:
            return None
        if amount <= 0:
            return None
        units = {
            "m": timedelta(minutes=amount),
            "h": timedelta(hours=amount),
            "d": timedelta(days=amount),
            "w": timedelta(weeks=amount),
            "y": timedelta(days=amount * 365),
        }
        delta = units.get(duration[-1].lower())
        return discord.utils.utcnow() + delta if delta else None

    @commands.group(name="premium", invoke_without_command=True)
    async def premium(self, ctx):
        await ctx.send_help(ctx.command)

    @premium.command(name="generate")
    @commands.is_owner()
    async def generate(self, ctx, duration: str, guild_count: int):
        if guild_count < 1:
            return await ctx.send("Guild count must be at least 1.")
        expires_at = self.parse_duration(duration)
        if expires_at is None:
            return await ctx.send(
                "Invalid duration. Examples: `30m`, `12h`, `7d`, `4w`, `1y`."
            )
        code = "".join(random.choices(string.ascii_letters + string.digits, k=16))
        async with aiosqlite.connect("database/premium_codes.db") as db:
            await db.execute(
                "INSERT INTO premium_codes (code, expires_at, guild_count) VALUES (?, ?, ?)",
                (code, expires_at.isoformat(), guild_count),
            )
            await db.commit()
        embed = discord.Embed(title="Premium Code", color=0x000000)
        embed.description = (
            f"**Expires:** <t:{int(expires_at.timestamp())}:F>\n"
            f"**Valid for:** {guild_count} guild(s)\n"
            f"**Redeem code:**\n```{code}```"
        )
        embed.set_footer(text="Use premium activate <code> to activate it.")
        await ctx.send(embed=embed)

    @premium.command(name="activate")
    @commands.guild_only()
    async def activate(self, ctx, code: str):
        await self.ensure_tables()
        async with aiosqlite.connect("database/premium_codes.db") as db:
            async with db.execute(
                "SELECT user_id, expires_at FROM premium_users WHERE guild_id = ?",
                (ctx.guild.id,),
            ) as cursor:
                existing = await cursor.fetchone()
            if existing and datetime.fromisoformat(existing[1]) > discord.utils.utcnow():
                return await ctx.send(
                    f"This guild already has active premium until "
                    f"<t:{int(datetime.fromisoformat(existing[1]).timestamp())}:F>."
                )

            async with db.execute(
                "SELECT expires_at, guild_count FROM premium_codes WHERE code = ?",
                (code,),
            ) as cursor:
                code_row = await cursor.fetchone()
            if code_row is None:
                return await ctx.send("Invalid premium code.")

            expires_at = datetime.fromisoformat(code_row[0])
            if expires_at <= discord.utils.utcnow():
                return await ctx.send("This premium code has expired.")
            async with db.execute(
                "SELECT COUNT(*) FROM premium_users WHERE code = ?", (code,)
            ) as cursor:
                activations = (await cursor.fetchone())[0]
            if activations >= int(code_row[1]):
                return await ctx.send("This premium code has reached its activation limit.")

            now = discord.utils.utcnow()
            await db.execute(
                """INSERT INTO premium_users
                   (user_id, guild_id, activated_at, expires_at, code)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(user_id, guild_id) DO UPDATE SET
                   activated_at = excluded.activated_at,
                   expires_at = excluded.expires_at,
                   code = excluded.code""",
                (ctx.author.id, ctx.guild.id, now.isoformat(), expires_at.isoformat(), code),
            )
            await db.commit()

        try:
            await ctx.guild.me.edit(nick=f"{BotName} Prime")
        except discord.Forbidden:
            pass
        await self.update_hq_role(ctx.author.id, PREMIUM_ROLE_ID, add=True)
        await self.log(
            "Premium Activated",
            f"User: {ctx.author.mention} (`{ctx.author.id}`)\n"
            f"Guild: **{ctx.guild.name}** (`{ctx.guild.id}`)\n"
            f"Expires: <t:{int(expires_at.timestamp())}:F>",
        )
        embed = discord.Embed(
            title="Premium Activated",
            description=(
                f"Premium is active for **{ctx.guild.name}**.\n"
                f"**Ends:** <t:{int(expires_at.timestamp())}:F>"
            ),
            color=0x000000,
        )
        embed.set_thumbnail(url=self.bot.user.display_avatar.url)
        await ctx.send(embed=embed)

    @premium.command(name="deactivate")
    @commands.guild_only()
    async def deactivate(self, ctx):
        async with aiosqlite.connect("database/premium_codes.db") as db:
            async with db.execute(
                "SELECT user_id FROM premium_users WHERE guild_id = ?", (ctx.guild.id,)
            ) as cursor:
                row = await cursor.fetchone()
            if row is None:
                return await ctx.send("This guild does not have active premium.")
            if row[0] != ctx.author.id and ctx.author.id not in OWNER_IDS:
                return await ctx.send("Only the activating user or a bot owner can deactivate it.")
            owner_id = row[0]
            await db.execute("DELETE FROM premium_users WHERE guild_id = ?", (ctx.guild.id,))
            await db.commit()
            async with db.execute(
                "SELECT 1 FROM premium_users WHERE user_id = ?", (owner_id,)
            ) as cursor:
                has_other_premium = await cursor.fetchone() is not None

        if not has_other_premium:
            await self.update_hq_role(owner_id, PREMIUM_ROLE_ID, add=False)
        await self.log(
            "Premium Deactivated",
            f"User: <@{owner_id}> (`{owner_id}`)\nGuild: **{ctx.guild.name}** (`{ctx.guild.id}`)",
        )
        await ctx.send("Premium has been deactivated for this guild.")

    @premium.command(name="stats", aliases=["status"])
    @commands.guild_only()
    async def stats(self, ctx):
        async with aiosqlite.connect("database/premium_codes.db") as db:
            async with db.execute(
                "SELECT activated_at, expires_at FROM premium_users "
                "WHERE user_id = ? AND guild_id = ?",
                (ctx.author.id, ctx.guild.id),
            ) as cursor:
                row = await cursor.fetchone()
            if row is None:
                embed = discord.Embed(
                    title="Oxelate Premium",
                    description=(
                        "You do not have active premium in this server. "
                        f"Visit [Oxelate Headquarters]({serverLink}) for support."
                    ),
                    color=0x000000,
                )
                return await ctx.send(embed=embed)
            async with db.execute(
                "SELECT guild_id FROM premium_users WHERE user_id = ?", (ctx.author.id,)
            ) as cursor:
                guild_rows = await cursor.fetchall()

        activated_at = datetime.fromisoformat(row[0])
        expires_at = datetime.fromisoformat(row[1])
        guild_names = [
            guild.name
            for guild_id, in guild_rows
            if (guild := self.bot.get_guild(guild_id)) is not None
        ]
        embed = discord.Embed(title="Premium Status", color=0x000000)
        embed.description = (
            f"**Activated:** <t:{int(activated_at.timestamp())}:F>\n"
            f"**Ends:** <t:{int(expires_at.timestamp())}:F>\n"
            f"**Premium guilds:** {', '.join(guild_names) or 'Current guild'}"
        )
        await ctx.send(embed=embed)

    @premium.command(name="revoke")
    @commands.is_owner()
    async def revoke(self, ctx, user: discord.User):
        async with aiosqlite.connect("database/premium_codes.db") as db:
            async with db.execute(
                "SELECT 1 FROM premium_users WHERE user_id = ?", (user.id,)
            ) as cursor:
                if await cursor.fetchone() is None:
                    return await ctx.send(f"{user.mention} has no active premium.")
            await db.execute("DELETE FROM premium_users WHERE user_id = ?", (user.id,))
            await db.commit()
        if user.id not in No_Prefix:
            async with aiosqlite.connect("database/np.db") as db:
                await db.execute("DELETE FROM np WHERE id = ?", (user.id,))
                await db.commit()
            await self.update_hq_role(user.id, NOPREFIX_ROLE_ID, add=False)
        await self.update_hq_role(user.id, PREMIUM_ROLE_ID, add=False)
        await ctx.send(f"Revoked premium from {user.mention}.")

    @premium.command(name="guilds")
    @commands.is_owner()
    async def premium_guilds(self, ctx):
        async with aiosqlite.connect("database/premium_codes.db") as db:
            async with db.execute("SELECT DISTINCT guild_id FROM premium_users") as cursor:
                rows = await cursor.fetchall()
        names = [
            guild.name
            for guild_id, in rows
            if (guild := self.bot.get_guild(guild_id)) is not None
        ]
        await ctx.send(f"Total premium guilds: {len(rows)}\nGuilds: {', '.join(names) or 'None'}")

    @premium.command(name="users")
    @commands.is_owner()
    async def premium_users(self, ctx):
        async with aiosqlite.connect("database/premium_codes.db") as db:
            async with db.execute("SELECT DISTINCT user_id FROM premium_users") as cursor:
                rows = await cursor.fetchall()
        mentions = [f"<@{user_id}>" for user_id, in rows]
        await ctx.send(f"Total premium users: {len(rows)}\nUsers: {', '.join(mentions) or 'None'}")

    @premium.command(name="noprefix")
    @commands.guild_only()
    async def premium_noprefix(self, ctx):
        async with aiosqlite.connect("database/premium_codes.db") as db:
            async with db.execute(
                "SELECT expires_at FROM premium_users WHERE user_id = ? AND guild_id = ?",
                (ctx.author.id, ctx.guild.id),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None:
            return await ctx.send(
                f"You need active premium. Visit [Oxelate Headquarters]({serverLink})."
            )
        expires_at = datetime.fromisoformat(row[0])
        if expires_at <= discord.utils.utcnow():
            return await ctx.send("Your premium subscription has expired.")
        await ctx.send(
            "Manage global no-prefix for your premium subscription:",
            view=PremiumNoPrefixView(self, ctx.author, expires_at),
        )

    @tasks.loop(minutes=1)
    async def check_expired_premium(self):
        await self.ensure_tables()
        now = discord.utils.utcnow()
        async with aiosqlite.connect("database/premium_codes.db") as db:
            async with db.execute(
                "SELECT DISTINCT user_id FROM premium_users WHERE expires_at <= ?",
                (now.isoformat(),),
            ) as cursor:
                expired_user_ids = [row[0] for row in await cursor.fetchall()]
            await db.execute(
                "DELETE FROM premium_users WHERE expires_at <= ?", (now.isoformat(),)
            )
            await db.commit()
            for user_id in expired_user_ids:
                async with db.execute(
                    "SELECT 1 FROM premium_users WHERE user_id = ?", (user_id,)
                ) as cursor:
                    still_active = await cursor.fetchone() is not None
                if not still_active:
                    await self.update_hq_role(user_id, PREMIUM_ROLE_ID, add=False)

    @check_expired_premium.before_loop
    async def before_expiry_check(self):
        await self.bot.wait_until_ready()


def premium_check():
    async def predicate(ctx):
        async with aiosqlite.connect("database/premium_codes.db") as db:
            async with db.execute(
                "SELECT expires_at FROM premium_users WHERE user_id = ? AND guild_id = ?",
                (ctx.author.id, ctx.guild.id),
            ) as cursor:
                row = await cursor.fetchone()
        return bool(row and datetime.fromisoformat(row[0]) > discord.utils.utcnow())

    return commands.check(predicate)


async def setup(bot):
    await bot.add_cog(Premium(bot))
