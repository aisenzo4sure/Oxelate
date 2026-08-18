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

import aiosqlite
import discord
from discord.ext import commands

from utils import DescriptionEmbedPaginator, Paginator
from utils.Tools import restart_program
from utils.config import BotName, OWNER_IDS


class Owner(commands.Cog):
    def __init__(self, client):
        self.client = client
        self.db_path = "database/np.db"
        self.color = 0x2F3136
        self.staff: set[int] = set()
        self.ready = asyncio.Event()
        self.client.loop.create_task(self.initialize_staff())

    async def initialize_staff(self):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("CREATE TABLE IF NOT EXISTS staff (id INTEGER PRIMARY KEY)")
            await db.commit()
            async with db.execute("SELECT id FROM staff") as cursor:
                self.staff = {row[0] for row in await cursor.fetchall()}
        self.ready.set()

    @commands.command(
        name="staff_add",
        aliases=["staffadd", "addstaff"],
        help="Add a user to the bot staff list.",
    )
    @commands.is_owner()
    async def staff_add(self, ctx, user: discord.User):
        await self.ready.wait()
        if user.id in self.staff:
            return await ctx.reply(f"{user} is already in the staff list.", mention_author=False)
        self.staff.add(user.id)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("INSERT OR IGNORE INTO staff (id) VALUES (?)", (user.id,))
            await db.commit()
        await ctx.reply(f"Added {user} to the staff list.", mention_author=False)

    @commands.command(
        name="staff_remove",
        aliases=["staffremove", "removestaff"],
        help="Remove a user from the bot staff list.",
    )
    @commands.is_owner()
    async def staff_remove(self, ctx, user: discord.User):
        await self.ready.wait()
        if user.id not in self.staff:
            return await ctx.reply(f"{user} is not in the staff list.", mention_author=False)
        self.staff.remove(user.id)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM staff WHERE id = ?", (user.id,))
            await db.commit()
        await ctx.reply(f"Removed {user} from the staff list.", mention_author=False)

    @commands.command(
        name="staff_list",
        aliases=["stafflist", "liststaff", "staffs"],
        help="List bot staff members.",
    )
    @commands.is_owner()
    async def staff_list(self, ctx):
        await self.ready.wait()
        if not self.staff:
            return await ctx.send("The staff list is currently empty.")
        entries = []
        for index, staff_id in enumerate(sorted(self.staff), start=1):
            user = self.client.get_user(staff_id)
            label = str(user) if user else "Unknown User"
            entries.append(f"`{index}.` {label} (<@{staff_id}>) — `{staff_id}`")
        paginator = Paginator(
            source=DescriptionEmbedPaginator(
                entries=entries,
                title=f"{BotName} Staff — {len(entries)}",
                description="",
                per_page=10,
                color=self.color,
            ),
            ctx=ctx,
        )
        await paginator.paginate()

    @commands.command(name="oxelate.restart", help="Restart Oxelate.", hidden=True)
    @commands.is_owner()
    async def restart(self, ctx):
        await ctx.reply(f"Restarting {BotName}.", mention_author=False)
        restart_program()

    @commands.command(name="slist", hidden=True)
    @commands.is_owner()
    async def server_list(self, ctx):
        guilds = sorted(self.client.guilds, key=lambda guild: guild.member_count, reverse=True)
        entries = [
            f"`[{index}]` [{guild.name}](https://discord.com/channels/{guild.id}) "
            f"— {guild.member_count} members (`{guild.id}`)"
            for index, guild in enumerate(guilds, start=1)
        ]
        paginator = Paginator(
            source=DescriptionEmbedPaginator(
                entries=entries,
                title=f"Server List of {self.client.user.name} — {len(guilds)}",
                description="",
                per_page=10,
                color=self.color,
            ),
            ctx=ctx,
        )
        await paginator.paginate()

    @commands.command(name="owners", hidden=True)
    @commands.is_owner()
    async def owner_list(self, ctx):
        entries = []
        for index, owner_id in enumerate(OWNER_IDS, start=1):
            user = self.client.get_user(owner_id)
            label = str(user) if user else "Unknown User"
            entries.append(f"`[{index}]` [{label}](https://discord.com/users/{owner_id}) (`{owner_id}`)")
        paginator = Paginator(
            source=DescriptionEmbedPaginator(
                entries=entries,
                title=f"Owner List of {self.client.user.name} — {len(entries)}",
                description="",
                per_page=10,
                color=self.color,
            ),
            ctx=ctx,
        )
        await paginator.paginate()

    @commands.command(hidden=True)
    @commands.is_owner()
    async def dm(self, ctx, user: discord.User, *, message: str):
        try:
            await user.send(message)
            await ctx.send(f"Successfully sent a DM to **{user}**.")
        except discord.Forbidden:
            await ctx.send("That user has DMs disabled or cannot receive this message.")

    @commands.group(invoke_without_command=True, hidden=True)
    @commands.is_owner()
    async def change(self, ctx):
        await ctx.send_help(ctx.command)

    @change.command(name="nickname", hidden=True)
    @commands.is_owner()
    async def change_nickname(self, ctx, *, name: str | None = None):
        try:
            await ctx.guild.me.edit(nick=name)
            await ctx.send(
                f"Changed my nickname to **{name}**."
                if name
                else "Removed my server nickname."
            )
        except discord.Forbidden:
            await ctx.send("I cannot change my nickname in this server.")

    @commands.command(name="sleave", hidden=True)
    @commands.is_owner()
    async def leave_server(self, ctx, guild_id: int):
        guild = self.client.get_guild(guild_id)
        if guild is None:
            return await ctx.send(f"Guild `{guild_id}` was not found.")
        name = guild.name
        await guild.leave()
        await ctx.send(f"Left **{name}** (`{guild_id}`).")


async def setup(client):
    await client.add_cog(Owner(client))
