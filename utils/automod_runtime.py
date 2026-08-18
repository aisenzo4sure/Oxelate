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

"""Shared, category-aware Oxelate AutoMod runtime."""

from __future__ import annotations

import asyncio
import contextlib
import time
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Awaitable, Callable

import aiosqlite
import discord
from discord.ext import commands

from utils.antinuke_runtime import (
    EMOJI_ERROR,
    EMOJI_INFO,
    EMOJI_SUCCESS,
    EMOJI_WARNING,
    ERROR_COLOR,
    SUCCESS_COLOR,
    WARNING_COLOR,
)


DATABASE_PATH = Path("database/automod.db")
GLOBAL_BYPASS_KEY = "all"


@dataclass(frozen=True)
class FilterSpec:
    key: str
    event: str
    label: str
    role_name: str
    mute_minutes: int


FILTERS: dict[str, FilterSpec] = {
    "links": FilterSpec("links", "Anti link", "Link Protection", "Oxelate Link Bypass", 5),
    "invites": FilterSpec("invites", "Anti invites", "Invite Protection", "Oxelate Invites Bypass", 10),
    "spam": FilterSpec("spam", "Anti spam", "Message Spam", "Oxelate Spam Bypass", 10),
    "mentions": FilterSpec("mentions", "Anti mass mention", "Mass Mention", "Oxelate Mention Bypass", 2),
    "emoji": FilterSpec("emoji", "Anti emoji spam", "Emoji Spam", "Oxelate Emoji Bypass", 2),
    "caps": FilterSpec("caps", "Anti caps", "Excessive Caps", "Oxelate Caps Bypass", 2),
}
GLOBAL_BYPASS_ROLE = "Oxelate Automod Bypass"

_role_locks: dict[int, asyncio.Lock] = {}
_handled_messages: dict[int, float] = {}


def _role_lock(guild_id: int) -> asyncio.Lock:
    lock = _role_locks.get(guild_id)
    if lock is None:
        lock = asyncio.Lock()
        _role_locks[guild_id] = lock
    return lock


async def init_automod_schema(db: aiosqlite.Connection) -> None:
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS automod (
            guild_id INTEGER PRIMARY KEY,
            enabled INTEGER DEFAULT 0
        )
        """
    )
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS automod_punishments (
            guild_id INTEGER,
            event TEXT,
            punishment TEXT,
            PRIMARY KEY (guild_id, event)
        )
        """
    )
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS automod_ignored (
            guild_id INTEGER,
            type TEXT,
            id INTEGER,
            PRIMARY KEY (guild_id, type, id)
        )
        """
    )
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS automod_logging (
            guild_id INTEGER,
            log_channel INTEGER,
            PRIMARY KEY (guild_id)
        )
        """
    )
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS automod_bypass_roles (
            guild_id INTEGER NOT NULL,
            category TEXT NOT NULL,
            role_id INTEGER NOT NULL,
            PRIMARY KEY (guild_id, category)
        )
        """
    )
    await db.commit()


def claim_message(message_id: int) -> bool:
    """Allow only one AutoMod filter to enforce the same Discord message."""
    now = time.monotonic()
    for stored_id, recorded_at in tuple(_handled_messages.items()):
        if now - recorded_at > 60:
            _handled_messages.pop(stored_id, None)
    if message_id in _handled_messages:
        return False
    _handled_messages[message_id] = now
    return True


async def ensure_bypass_roles(
    guild: discord.Guild, db: aiosqlite.Connection | None = None
) -> dict[str, discord.Role]:
    """Create/reuse all no-permission AutoMod marker roles without duplicates."""
    owns_connection = db is None
    if db is None:
        db = await aiosqlite.connect(DATABASE_PATH)
    assert db is not None
    try:
        await init_automod_schema(db)
        async with _role_lock(guild.id):
            result: dict[str, discord.Role] = {}
            desired = {GLOBAL_BYPASS_KEY: GLOBAL_BYPASS_ROLE}
            desired.update({key: spec.role_name for key, spec in FILTERS.items()})

            async with db.execute(
                "SELECT category, role_id FROM automod_bypass_roles WHERE guild_id = ?",
                (guild.id,),
            ) as cursor:
                stored = {str(key): int(role_id) for key, role_id in await cursor.fetchall()}

            for key, name in desired.items():
                role = guild.get_role(stored.get(key, 0))
                if role is None:
                    role = discord.utils.get(guild.roles, name=name)
                if role is None:
                    role = await guild.create_role(
                        name=name,
                        permissions=discord.Permissions.none(),
                        mentionable=False,
                        hoist=False,
                        reason="Oxelate AutoMod bypass role setup",
                    )
                result[key] = role
                await db.execute(
                    """
                    INSERT OR REPLACE INTO automod_bypass_roles
                    (guild_id, category, role_id) VALUES (?, ?, ?)
                    """,
                    (guild.id, key, role.id),
                )
            await db.commit()
            return result
    finally:
        if owns_connection:
            await db.close()


async def automod_enabled(
    db: aiosqlite.Connection, guild_id: int, spec: FilterSpec
) -> tuple[bool, str]:
    async with db.execute(
        "SELECT enabled FROM automod WHERE guild_id = ?", (guild_id,)
    ) as cursor:
        master = await cursor.fetchone()
    if not master or int(master[0]) != 1:
        return False, "Mute"
    async with db.execute(
        """
        SELECT punishment FROM automod_punishments
        WHERE guild_id = ? AND event = ?
        """,
        (guild_id, spec.event),
    ) as cursor:
        row = await cursor.fetchone()
    return (row is not None), (str(row[0] or "Mute") if row else "Mute")


async def should_bypass(
    db: aiosqlite.Connection, message: discord.Message, spec: FilterSpec
) -> bool:
    member = message.author
    guild = message.guild
    if guild is None or not isinstance(member, discord.Member):
        return True
    if member.guild_permissions.administrator:
        return True

    async with db.execute(
        """
        SELECT type, id FROM automod_ignored
        WHERE guild_id = ?
        """,
        (guild.id,),
    ) as cursor:
        ignored = await cursor.fetchall()
    ignored_channels = {int(item_id) for item_type, item_id in ignored if item_type == "channel"}
    ignored_roles = {int(item_id) for item_type, item_id in ignored if item_type == "role"}
    if message.channel.id in ignored_channels:
        return True
    if any(role.id in ignored_roles for role in member.roles):
        return True

    async with db.execute(
        """
        SELECT role_id FROM automod_bypass_roles
        WHERE guild_id = ? AND category IN (?, ?)
        """,
        (guild.id, GLOBAL_BYPASS_KEY, spec.key),
    ) as cursor:
        role_ids = {int(row[0]) for row in await cursor.fetchall()}
    return any(role.id in role_ids for role in member.roles)


def _preview(content: str) -> str:
    cleaned = " ".join(content.replace("`", "ˋ").split())
    return cleaned[:180] + ("…" if len(cleaned) > 180 else "")


async def _apply_punishment(
    member: discord.Member, punishment: str, spec: FilterSpec, reason: str
) -> tuple[str, bool]:
    selected = punishment.strip().title()
    try:
        if selected == "Ban":
            await member.ban(reason=reason, delete_message_seconds=0)
            return "Banned", True
        if selected == "Kick":
            await member.kick(reason=reason)
            return "Kicked", True
        until = discord.utils.utcnow() + timedelta(minutes=spec.mute_minutes)
        await member.edit(timed_out_until=until, reason=reason)
        return f"Muted for {spec.mute_minutes} minute(s)", True
    except discord.Forbidden:
        return "Failed — Oxelate role or permission is too low", False
    except discord.HTTPException as error:
        return f"Failed — Discord HTTP {getattr(error, 'status', 'error')}", False


async def _log_action(
    db: aiosqlite.Connection,
    message: discord.Message,
    spec: FilterSpec,
    action: str,
    reason: str,
    success: bool,
) -> None:
    assert message.guild is not None
    async with db.execute(
        "SELECT log_channel FROM automod_logging WHERE guild_id = ?",
        (message.guild.id,),
    ) as cursor:
        row = await cursor.fetchone()
    if not row:
        return
    channel = message.guild.get_channel(int(row[0]))
    if not isinstance(channel, discord.TextChannel):
        return

    icon = EMOJI_WARNING if success else EMOJI_ERROR
    color = WARNING_COLOR if success else ERROR_COLOR
    embed = discord.Embed(
        description=(
            f"{icon} **__AutoMod Action__**\n\n"
            f"{EMOJI_INFO} **Filter:** *{spec.label}*\n"
            f"{EMOJI_INFO} **Member:** {message.author.mention}\n"
            f"{EMOJI_INFO} **Channel:** {message.channel.mention}\n"
            f"{EMOJI_INFO} **Response:** *{action}*\n"
            f"{EMOJI_INFO} **Reason:** *{reason}*\n"
            f"{EMOJI_INFO} **Message:** `{_preview(message.content) or 'No text content'}`"
        ),
        color=color,
        timestamp=discord.utils.utcnow(),
    )
    embed.set_footer(text=f"User ID: {message.author.id}")
    with contextlib.suppress(discord.Forbidden, discord.HTTPException):
        await channel.send(embed=embed)


async def enforce_violation(
    db: aiosqlite.Connection,
    message: discord.Message,
    spec: FilterSpec,
    punishment: str,
    reason: str,
) -> None:
    if not isinstance(message.author, discord.Member):
        return
    with contextlib.suppress(discord.NotFound, discord.Forbidden, discord.HTTPException):
        await message.delete()
    action, success = await _apply_punishment(message.author, punishment, spec, reason)
    notice = discord.Embed(
        description=(
            f"{EMOJI_WARNING if success else EMOJI_ERROR} "
            f"**__Oxelate AutoMod__**\n"
            f"{EMOJI_INFO} **Response:** *{action}*\n"
            f"{EMOJI_INFO} **Reason:** *{reason}*"
        ),
        color=WARNING_COLOR if success else ERROR_COLOR,
    )
    with contextlib.suppress(discord.Forbidden, discord.HTTPException):
        await message.channel.send(embed=notice, delete_after=20)
    await _log_action(db, message, spec, action, reason, success)


ViolationCheck = Callable[[discord.Message], Awaitable[str | None]]


class BaseAutomodFilter(commands.Cog):
    """Shared listener plumbing; subclasses only implement detection."""

    filter_key: str

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.db: aiosqlite.Connection | None = None

    @property
    def spec(self) -> FilterSpec:
        return FILTERS[self.filter_key]

    async def cog_load(self) -> None:
        self.db = await aiosqlite.connect(DATABASE_PATH)
        await init_automod_schema(self.db)

    async def cog_unload(self) -> None:
        if self.db is not None:
            await self.db.close()

    async def violation_reason(self, message: discord.Message) -> str | None:
        raise NotImplementedError

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if (
            self.db is None
            or message.guild is None
            or message.webhook_id is not None
            or message.author.bot
            or not isinstance(message.author, discord.Member)
        ):
            return
        enabled, punishment = await automod_enabled(self.db, message.guild.id, self.spec)
        if not enabled or await should_bypass(self.db, message, self.spec):
            return
        reason = await self.violation_reason(message)
        if reason and claim_message(message.id):
            await enforce_violation(self.db, message, self.spec, punishment, reason)
