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

"""Persistent, exact-match autoresponders for Oxelate."""

from __future__ import annotations

import time
from collections import defaultdict
from pathlib import Path

import aiosqlite
import discord
from discord.ext import commands

from utils.Tools import blacklist_check, ignore_check
from utils.antinuke_runtime import (
    EMOJI_ERROR,
    EMOJI_INFO,
    EMOJI_SUCCESS,
    ERROR_COLOR,
    SUCCESS_COLOR,
    WARNING_COLOR,
)


DATABASE_PATH = Path("database/autoresponder.db")
MAX_RESPONDERS = 50
MAX_TRIGGER_LENGTH = 80
MAX_RESPONSE_LENGTH = 1500
RESPONSE_COOLDOWN = 3.0


def normalize_trigger(value: str) -> str:
    return " ".join(value.split()).casefold()


class Autoresponder(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.db: aiosqlite.Connection | None = None
        self._cooldowns: dict[tuple[int, int, str], float] = defaultdict(float)

    async def cog_load(self) -> None:
        self.db = await aiosqlite.connect(DATABASE_PATH)
        await self.db.execute(
            """
            CREATE TABLE IF NOT EXISTS autoresponder_settings (
                guild_id INTEGER PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 1
            )
            """
        )
        await self.db.execute(
            """
            CREATE TABLE IF NOT EXISTS autoresponders (
                guild_id INTEGER NOT NULL,
                trigger_norm TEXT NOT NULL,
                trigger_display TEXT NOT NULL,
                response TEXT NOT NULL,
                created_by INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (guild_id, trigger_norm)
            )
            """
        )
        await self.db.commit()

    async def cog_unload(self) -> None:
        if self.db is not None:
            await self.db.close()

    async def _enabled(self, guild_id: int) -> bool:
        assert self.db is not None
        async with self.db.execute(
            "SELECT enabled FROM autoresponder_settings WHERE guild_id = ?",
            (guild_id,),
        ) as cursor:
            row = await cursor.fetchone()
        return row is None or int(row[0]) == 1

    @commands.hybrid_group(
        name="autoresponder",
        aliases=["ar"],
        invoke_without_command=True,
        description="Manage automatic exact-match replies.",
    )
    @commands.guild_only()
    @blacklist_check()
    @ignore_check()
    async def autoresponder(self, ctx: commands.Context) -> None:
        prefix = ctx.prefix or "."
        embed = discord.Embed(
            description=(
                f"{EMOJI_INFO} **__Autoresponder Commands__**\n\n"
                f"`{prefix}ar add <trigger> <response>`\n"
                f"`{prefix}ar edit <trigger> <new response>`\n"
                f"`{prefix}ar remove <trigger>`\n"
                f"`{prefix}ar info <trigger>`\n"
                f"`{prefix}ar list`\n"
                f"`{prefix}ar enable` / `{prefix}ar disable`\n"
                f"`{prefix}ar clear`\n\n"
                f"{EMOJI_INFO} Use quotes for a multiword trigger:\n"
                f"`{prefix}ar add \"server link\" Join our headquarters.`"
            ),
            color=WARNING_COLOR,
        )
        await ctx.send(embed=embed)

    @autoresponder.command(name="add", description="Create an autoresponder.")
    @commands.has_permissions(manage_guild=True)
    async def add(
        self, ctx: commands.Context, trigger: str, *, response: str
    ) -> None:
        assert self.db is not None
        trigger_display = " ".join(trigger.split())
        trigger_norm = normalize_trigger(trigger_display)
        response = response.strip()
        if not trigger_norm or len(trigger_display) > MAX_TRIGGER_LENGTH:
            return await ctx.send(
                embed=discord.Embed(
                    description=f"{EMOJI_ERROR} Trigger must be 1–{MAX_TRIGGER_LENGTH} characters.",
                    color=ERROR_COLOR,
                )
            )
        if not response or len(response) > MAX_RESPONSE_LENGTH:
            return await ctx.send(
                embed=discord.Embed(
                    description=f"{EMOJI_ERROR} Response must be 1–{MAX_RESPONSE_LENGTH} characters.",
                    color=ERROR_COLOR,
                )
            )
        async with self.db.execute(
            "SELECT 1 FROM autoresponders WHERE guild_id = ? AND trigger_norm = ?",
            (ctx.guild.id, trigger_norm),
        ) as cursor:
            if await cursor.fetchone():
                return await ctx.send(
                    embed=discord.Embed(
                        description=(
                            f"{EMOJI_ERROR} An autoresponder for "
                            f"`{trigger_display}` already exists."
                        ),
                        color=ERROR_COLOR,
                    )
                )
        async with self.db.execute(
            "SELECT COUNT(*) FROM autoresponders WHERE guild_id = ?",
            (ctx.guild.id,),
        ) as cursor:
            count = int((await cursor.fetchone())[0])
        if count >= MAX_RESPONDERS:
            return await ctx.send(
                embed=discord.Embed(
                    description=f"{EMOJI_ERROR} This server reached the {MAX_RESPONDERS}-responder limit.",
                    color=ERROR_COLOR,
                )
            )
        await self.db.execute(
            """
            INSERT INTO autoresponders
            (guild_id, trigger_norm, trigger_display, response, created_by)
            VALUES (?, ?, ?, ?, ?)
            """,
            (ctx.guild.id, trigger_norm, trigger_display, response, ctx.author.id),
        )
        await self.db.execute(
            "INSERT OR IGNORE INTO autoresponder_settings (guild_id, enabled) VALUES (?, 1)",
            (ctx.guild.id,),
        )
        await self.db.commit()
        await ctx.send(
            embed=discord.Embed(
                description=(
                    f"{EMOJI_SUCCESS} **__Autoresponder Added__**\n"
                    f"{EMOJI_INFO} **Trigger:** `{trigger_display}`\n"
                    f"{EMOJI_INFO} **Response:** *{response}*"
                ),
                color=SUCCESS_COLOR,
            )
        )

    @autoresponder.command(name="edit", description="Edit an autoresponder response.")
    @commands.has_permissions(manage_guild=True)
    async def edit(
        self, ctx: commands.Context, trigger: str, *, response: str
    ) -> None:
        assert self.db is not None
        trigger_norm = normalize_trigger(trigger)
        response = response.strip()
        if not response or len(response) > MAX_RESPONSE_LENGTH:
            return await ctx.send(
                embed=discord.Embed(
                    description=f"{EMOJI_ERROR} Response must be 1–{MAX_RESPONSE_LENGTH} characters.",
                    color=ERROR_COLOR,
                )
            )
        cursor = await self.db.execute(
            """
            UPDATE autoresponders SET response = ?
            WHERE guild_id = ? AND trigger_norm = ?
            """,
            (response, ctx.guild.id, trigger_norm),
        )
        await self.db.commit()
        if cursor.rowcount == 0:
            return await ctx.send(
                embed=discord.Embed(
                    description=f"{EMOJI_ERROR} That trigger does not exist.",
                    color=ERROR_COLOR,
                )
            )
        await ctx.send(
            embed=discord.Embed(
                description=f"{EMOJI_SUCCESS} Autoresponder response updated.",
                color=SUCCESS_COLOR,
            )
        )

    @autoresponder.command(
        name="remove", aliases=["delete"], description="Remove an autoresponder."
    )
    @commands.has_permissions(manage_guild=True)
    async def remove(self, ctx: commands.Context, *, trigger: str) -> None:
        assert self.db is not None
        cursor = await self.db.execute(
            "DELETE FROM autoresponders WHERE guild_id = ? AND trigger_norm = ?",
            (ctx.guild.id, normalize_trigger(trigger)),
        )
        await self.db.commit()
        description = (
            f"{EMOJI_SUCCESS} Autoresponder removed."
            if cursor.rowcount
            else f"{EMOJI_ERROR} That trigger does not exist."
        )
        await ctx.send(
            embed=discord.Embed(
                description=description,
                color=SUCCESS_COLOR if cursor.rowcount else ERROR_COLOR,
            )
        )

    @autoresponder.command(name="list", aliases=["show"], description="List autoresponders.")
    @commands.has_permissions(manage_guild=True)
    async def list_responders(self, ctx: commands.Context) -> None:
        assert self.db is not None
        async with self.db.execute(
            """
            SELECT trigger_display FROM autoresponders
            WHERE guild_id = ? ORDER BY trigger_display COLLATE NOCASE
            """,
            (ctx.guild.id,),
        ) as cursor:
            rows = await cursor.fetchall()
        if not rows:
            return await ctx.send(
                embed=discord.Embed(
                    description=f"{EMOJI_INFO} No autoresponders are configured.",
                    color=WARNING_COLOR,
                )
            )
        lines = [f"`{index}.` {row[0]}" for index, row in enumerate(rows, 1)]
        chunks = [lines[index:index + 20] for index in range(0, len(lines), 20)]
        for page, chunk in enumerate(chunks, 1):
            await ctx.send(
                embed=discord.Embed(
                    description=(
                        f"{EMOJI_INFO} **__Autoresponders__** "
                        f"*({page}/{len(chunks)})*\n\n" + "\n".join(chunk)
                    ),
                    color=WARNING_COLOR,
                )
            )

    @autoresponder.command(name="info", description="Show one autoresponder.")
    @commands.has_permissions(manage_guild=True)
    async def info(self, ctx: commands.Context, *, trigger: str) -> None:
        assert self.db is not None
        async with self.db.execute(
            """
            SELECT trigger_display, response, created_by, created_at
            FROM autoresponders WHERE guild_id = ? AND trigger_norm = ?
            """,
            (ctx.guild.id, normalize_trigger(trigger)),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return await ctx.send(
                embed=discord.Embed(
                    description=f"{EMOJI_ERROR} That trigger does not exist.",
                    color=ERROR_COLOR,
                )
            )
        await ctx.send(
            embed=discord.Embed(
                description=(
                    f"{EMOJI_INFO} **__Autoresponder Information__**\n\n"
                    f"{EMOJI_INFO} **Trigger:** `{row[0]}`\n"
                    f"{EMOJI_INFO} **Response:** *{row[1]}*\n"
                    f"{EMOJI_INFO} **Created by:** <@{row[2]}>\n"
                    f"{EMOJI_INFO} **Created:** `{row[3]} UTC`"
                ),
                color=WARNING_COLOR,
            )
        )

    async def _set_enabled(self, ctx: commands.Context, enabled: bool) -> None:
        assert self.db is not None
        await self.db.execute(
            """
            INSERT INTO autoresponder_settings (guild_id, enabled)
            VALUES (?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET enabled = excluded.enabled
            """,
            (ctx.guild.id, int(enabled)),
        )
        await self.db.commit()
        await ctx.send(
            embed=discord.Embed(
                description=(
                    f"{EMOJI_SUCCESS} Autoresponders are now "
                    f"**{'enabled' if enabled else 'disabled'}**."
                ),
                color=SUCCESS_COLOR,
            )
        )

    @autoresponder.command(name="enable", description="Enable autoresponder replies.")
    @commands.has_permissions(manage_guild=True)
    async def enable(self, ctx: commands.Context) -> None:
        await self._set_enabled(ctx, True)

    @autoresponder.command(name="disable", description="Pause autoresponder replies.")
    @commands.has_permissions(manage_guild=True)
    async def disable(self, ctx: commands.Context) -> None:
        await self._set_enabled(ctx, False)

    @autoresponder.command(name="clear", description="Delete all server autoresponders.")
    @commands.has_permissions(manage_guild=True)
    async def clear(self, ctx: commands.Context) -> None:
        assert self.db is not None
        cursor = await self.db.execute(
            "DELETE FROM autoresponders WHERE guild_id = ?", (ctx.guild.id,)
        )
        await self.db.commit()
        await ctx.send(
            embed=discord.Embed(
                description=f"{EMOJI_SUCCESS} Removed **{cursor.rowcount}** autoresponder(s).",
                color=SUCCESS_COLOR,
            )
        )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if (
            self.db is None
            or message.guild is None
            or message.webhook_id is not None
            or message.author.bot
            or not message.content
            or not await self._enabled(message.guild.id)
        ):
            return
        trigger_norm = normalize_trigger(message.content)
        if not trigger_norm or len(trigger_norm) > MAX_TRIGGER_LENGTH:
            return
        async with self.db.execute(
            """
            SELECT response FROM autoresponders
            WHERE guild_id = ? AND trigger_norm = ?
            """,
            (message.guild.id, trigger_norm),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return
        cooldown_key = (message.guild.id, message.channel.id, trigger_norm)
        now = time.monotonic()
        if now - self._cooldowns[cooldown_key] < RESPONSE_COOLDOWN:
            return
        self._cooldowns[cooldown_key] = now
        try:
            await message.channel.send(
                str(row[0]),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except (discord.Forbidden, discord.HTTPException):
            return


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Autoresponder(bot))
