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

import asyncio
from datetime import datetime, timedelta

import aiosqlite
import discord
from discord.ext import commands, tasks
from discord.ui import Select, View

from utils import DescriptionEmbedPaginator, Paginator
from utils.config import (
    BOT_LOG_CHANNEL_ID,
    BotName,
    HEADQUARTERS_GUILD_ID,
    NOPREFIX_ROLE_ID,
    No_Prefix,
    OWNER_IDS,
    serverLink,
)


async def is_owner_or_staff(ctx: commands.Context) -> bool:
    if ctx.author.id in OWNER_IDS:
        return True
    async with aiosqlite.connect("database/np.db") as db:
        await db.execute("CREATE TABLE IF NOT EXISTS staff (id INTEGER PRIMARY KEY)")
        async with db.execute("SELECT 1 FROM staff WHERE id = ?", (ctx.author.id,)) as cursor:
            return await cursor.fetchone() is not None


class NoPrefixDurationSelect(Select):
    def __init__(self, cog: "Noprefix", user: discord.User, author: discord.User):
        self.cog = cog
        self.target_user = user
        self.author = author
        options = [
            discord.SelectOption(label="12 Hours", value="12h"),
            discord.SelectOption(label="1 Week", value="1w"),
            discord.SelectOption(label="1 Month", value="1m"),
            discord.SelectOption(label="6 Months", value="6m"),
            discord.SelectOption(label="1 Year", value="1y"),
            discord.SelectOption(label="Lifetime", value="lifetime"),
        ]
        super().__init__(placeholder="Select the no-prefix duration", options=options)

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.author.id:
            return await interaction.response.send_message(
                "Only the staff member who opened this menu can use it.", ephemeral=True
            )

        selected = self.values[0]
        durations = {
            "12h": timedelta(hours=12),
            "1w": timedelta(weeks=1),
            "1m": timedelta(days=30),
            "6m": timedelta(days=180),
            "1y": timedelta(days=365),
        }
        expires_at = None if selected == "lifetime" else datetime.utcnow() + durations[selected]
        expiry_value = expires_at.isoformat() if expires_at else None

        await self.cog.set_no_prefix(self.target_user.id, expiry_value)
        await self.cog.update_hq_role(self.target_user.id, add=True)

        expiry_text = (
            "Lifetime"
            if expires_at is None
            else f"<t:{int(expires_at.timestamp())}:F>"
        )
        await self.cog.send_log(
            "No Prefix Added",
            f"User: {self.target_user.mention} (`{self.target_user.id}`)\n"
            f"Added by: {self.author.mention} (`{self.author.id}`)\n"
            f"Expiry: {expiry_text}",
        )

        embed = discord.Embed(
            title="No Prefix Added",
            description=(
                f"**User:** {self.target_user.mention}\n"
                f"**Added by:** {self.author.mention}\n"
                f"**Expiry:** {expiry_text}"
            ),
            color=0x000000,
        )
        await interaction.response.edit_message(embed=embed, view=None)


class NoPrefixDurationView(View):
    def __init__(self, cog: "Noprefix", user: discord.User, author: discord.User):
        super().__init__(timeout=60)
        self.add_item(NoPrefixDurationSelect(cog, user, author))


class Noprefix(commands.Cog):
    def __init__(self, client):
        self.client = client
        self.db_path = "database/np.db"
        self.db: aiosqlite.Connection | None = None
        self.database_ready = asyncio.Event()
        self.client.loop.create_task(self.initialize_database())
        self.expiry_check.start()

    async def initialize_database(self):
        self.db = await aiosqlite.connect(self.db_path)
        await self.db.execute(
            "CREATE TABLE IF NOT EXISTS np (id INTEGER PRIMARY KEY, expiry_time TEXT)"
        )
        await self.db.execute(
            "CREATE TABLE IF NOT EXISTS staff (id INTEGER PRIMARY KEY)"
        )
        for user_id in No_Prefix:
            await self.db.execute(
                "INSERT OR REPLACE INTO np (id, expiry_time) VALUES (?, NULL)",
                (int(user_id),),
            )
        await self.db.commit()
        self.database_ready.set()

    async def cog_unload(self):
        self.expiry_check.cancel()
        if self.db is not None:
            await self.db.close()

    async def set_no_prefix(self, user_id: int, expiry_time: str | None):
        await self.database_ready.wait()
        await self.db.execute(
            "INSERT OR REPLACE INTO np (id, expiry_time) VALUES (?, ?)",
            (int(user_id), expiry_time),
        )
        await self.db.commit()

    async def remove_no_prefix(self, user_id: int):
        await self.database_ready.wait()
        await self.db.execute("DELETE FROM np WHERE id = ?", (int(user_id),))
        await self.db.commit()

    async def update_hq_role(self, user_id: int, *, add: bool):
        guild = self.client.get_guild(HEADQUARTERS_GUILD_ID)
        if guild is None:
            return
        member = guild.get_member(int(user_id))
        role = guild.get_role(NOPREFIX_ROLE_ID)
        if member is None or role is None:
            return
        try:
            if add and role not in member.roles:
                await member.add_roles(role, reason=f"{BotName} no-prefix access")
            elif not add and role in member.roles:
                await member.remove_roles(role, reason=f"{BotName} no-prefix removed")
        except discord.Forbidden:
            pass

    async def send_log(self, title: str, description: str):
        channel = self.client.get_channel(BOT_LOG_CHANNEL_ID)
        if channel is None:
            return
        embed = discord.Embed(title=title, description=description, color=0x000000)
        embed.set_footer(text=f"{BotName} • No Prefix")
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            pass

    @commands.Cog.listener()
    async def on_ready(self):
        await self.database_ready.wait()
        for user_id in No_Prefix:
            await self.update_hq_role(user_id, add=True)

    @tasks.loop(minutes=10)
    async def expiry_check(self):
        await self.database_ready.wait()
        now = datetime.utcnow().isoformat()
        async with self.db.execute(
            "SELECT id FROM np WHERE expiry_time IS NOT NULL AND expiry_time <= ?",
            (now,),
        ) as cursor:
            expired_users = [row[0] for row in await cursor.fetchall()]

        for user_id in expired_users:
            await self.remove_no_prefix(user_id)
            await self.update_hq_role(user_id, add=False)
            user = self.client.get_user(user_id)
            mention = user.mention if user else f"<@{user_id}>"
            await self.send_log(
                "No Prefix Expired", f"User: {mention} (`{user_id}`)"
            )
            if user:
                embed = discord.Embed(
                    title="No Prefix Expired",
                    description=(
                        "Your global no-prefix access has expired. "
                        "Use the normal server prefix again."
                    ),
                    color=0x000000,
                )
                view = View()
                view.add_item(
                    discord.ui.Button(
                        label="Oxelate Headquarters",
                        style=discord.ButtonStyle.link,
                        url=serverLink,
                    )
                )
                try:
                    await user.send(embed=embed, view=view)
                except (discord.Forbidden, discord.HTTPException):
                    pass

    @expiry_check.before_loop
    async def before_expiry_check(self):
        await self.client.wait_until_ready()
        await self.database_ready.wait()

    @commands.group(
        name="np",
        invoke_without_command=True,
        help="Manage global no-prefix access (owner/staff only).",
    )
    @commands.check(is_owner_or_staff)
    async def np(self, ctx):
        await ctx.send_help(ctx.command)

    @np.command(name="list", help="List no-prefix users.")
    @commands.check(is_owner_or_staff)
    async def np_list(self, ctx):
        await self.database_ready.wait()
        async with self.db.execute(
            "SELECT id, expiry_time FROM np ORDER BY id"
        ) as cursor:
            rows = await cursor.fetchall()
        if not rows:
            return await ctx.reply("No users are in the no-prefix list.", mention_author=False)

        entries = []
        for index, (user_id, expiry) in enumerate(rows, start=1):
            expiry_text = "Lifetime" if not expiry else f"<t:{int(datetime.fromisoformat(expiry).timestamp())}:R>"
            entries.append(f"`#{index}` <@{user_id}> (`{user_id}`) — {expiry_text}")
        paginator = Paginator(
            source=DescriptionEmbedPaginator(
                entries=entries,
                title=f"No Prefix Users [{len(rows)}]",
                description="",
                per_page=10,
                color=0x000000,
            ),
            ctx=ctx,
        )
        await paginator.paginate()

    @np.command(name="add", help="Add a user to no-prefix with a duration.")
    @commands.check(is_owner_or_staff)
    async def np_add(self, ctx, user: discord.User):
        await self.database_ready.wait()
        async with self.db.execute("SELECT 1 FROM np WHERE id = ?", (user.id,)) as cursor:
            if await cursor.fetchone():
                return await ctx.reply(f"**{user}** already has no-prefix access.")
        embed = discord.Embed(
            title="Select No Prefix Duration",
            description=f"Choose how long no-prefix should be enabled for {user.mention}.",
            color=0x000000,
        )
        await ctx.reply(embed=embed, view=NoPrefixDurationView(self, user, ctx.author))

    @np.command(name="remove", help="Remove a user from no-prefix.")
    @commands.check(is_owner_or_staff)
    async def np_remove(self, ctx, user: discord.User):
        await self.database_ready.wait()
        async with self.db.execute("SELECT 1 FROM np WHERE id = ?", (user.id,)) as cursor:
            if not await cursor.fetchone():
                return await ctx.reply(f"**{user}** does not have no-prefix access.")

        await self.remove_no_prefix(user.id)
        await self.update_hq_role(user.id, add=False)
        await self.send_log(
            "No Prefix Removed",
            f"User: {user.mention} (`{user.id}`)\n"
            f"Removed by: {ctx.author.mention} (`{ctx.author.id}`)",
        )
        await ctx.reply(f"Removed global no-prefix access from {user.mention}.")

    @np.command(name="status", help="Show a user's no-prefix status.")
    @commands.check(is_owner_or_staff)
    async def np_status(self, ctx, user: discord.User):
        await self.database_ready.wait()
        async with self.db.execute(
            "SELECT expiry_time FROM np WHERE id = ?", (user.id,)
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return await ctx.reply(f"**{user}** does not have no-prefix access.")

        expiry = row[0]
        expiry_text = "Lifetime" if not expiry else f"<t:{int(datetime.fromisoformat(expiry).timestamp())}:F>"
        embed = discord.Embed(
            title="No Prefix Status",
            description=f"**User:** {user.mention}\n**Expiry:** {expiry_text}",
            color=0x000000,
        )
        embed.set_thumbnail(url=user.display_avatar.url)
        await ctx.reply(embed=embed)


async def setup(client):
    await client.add_cog(Noprefix(client))
