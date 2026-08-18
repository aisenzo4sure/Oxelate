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

"""Unified Oxelate AntiNuke enforcement and recovery engine.

Every protected action is attributed through Discord's audit log before an
authorization decision is made. Server owners and configured extra owners are
authorized everywhere; ordinary whitelist entries remain category-scoped.
Recovery is only executed for unauthorized actions.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
from collections.abc import Awaitable, Callable, Iterable, Sequence
from datetime import timedelta
from typing import Any

import discord
from discord.ext import commands, tasks

from utils.antinuke_runtime import (
    EMOJI_ERROR,
    EMOJI_INFO,
    EMOJI_SUCCESS,
    EMOJI_WARNING,
    ERROR_COLOR,
    SUCCESS_COLOR,
    WARNING_COLOR,
)
from utils.antinuke_store import (
    get_settings,
    is_enabled,
    is_whitelisted,
    record_incident,
    set_log_channel,
)
from utils.tool import getConfig


Recovery = Callable[[], Awaitable[str | None]]

DANGEROUS_PERMISSION_NAMES = (
    "administrator",
    "manage_guild",
    "manage_roles",
    "manage_channels",
    "manage_events",
    "manage_webhooks",
    "ban_members",
    "kick_members",
    "moderate_members",
    "manage_messages",
    "mention_everyone",
)

REQUIRED_BOT_PERMISSIONS = (
    "view_audit_log",
    "ban_members",
    "kick_members",
    "manage_roles",
    "manage_channels",
    "manage_webhooks",
    "manage_guild",
    "manage_messages",
    "manage_emojis_and_stickers",
)

MODULE_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Core Defense", ("Anti Ban / Unban", "Anti Kick / Prune", "Anti Bot Addition")),
    ("Structure Defense", ("Channel Create / Delete / Update", "Role Create / Delete / Update", "Member Role Changes", "Server Configuration")),
    ("Asset Defense", ("Webhook Create / Delete / Update", "Emoji Create / Delete / Update", "Sticker Create / Delete / Update")),
    ("Extended Defense", ("AutoMod Rules", "Scheduled Events", "Integrations")),
)

CATEGORY_LABELS = {
    "moderation": "Ban, Kick & Prune",
    "bots": "Bot Additions",
    "channels": "Channels",
    "roles": "Roles",
    "member_roles": "Member Roles",
    "webhooks": "Webhooks",
    "assets": "Emoji & Stickers",
    "server": "Server Updates",
    "automod": "AutoMod Rules",
    "events": "Scheduled Events",
    "integrations": "Integrations",
}


class OxelateAntiNuke(commands.Cog):
    """One policy engine for every AntiNuke listener."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._seen_audit_entries: dict[int, float] = {}
        self._guild_locks: dict[int, asyncio.Lock] = {}
        self._log_channel_locks: dict[int, asyncio.Lock] = {}
        self._permission_alerts: dict[int, tuple[str, ...]] = {}
        self._role_members: dict[tuple[int, int], set[int]] = {}
        self._onboarding_role_cache: dict[int, tuple[float, set[int], bool]] = {}

    async def cog_load(self) -> None:
        self.permission_health.start()

    async def cog_unload(self) -> None:
        self.permission_health.cancel()

    def _lock(self, guild_id: int) -> asyncio.Lock:
        lock = self._guild_locks.get(guild_id)
        if lock is None:
            lock = asyncio.Lock()
            self._guild_locks[guild_id] = lock
        return lock

    def _log_channel_lock(self, guild_id: int) -> asyncio.Lock:
        lock = self._log_channel_locks.get(guild_id)
        if lock is None:
            lock = asyncio.Lock()
            self._log_channel_locks[guild_id] = lock
        return lock

    @staticmethod
    def module_groups() -> tuple[tuple[str, tuple[str, ...]], ...]:
        return MODULE_GROUPS

    @staticmethod
    def category_labels() -> dict[str, str]:
        return dict(CATEGORY_LABELS)

    def is_manager(self, guild: discord.Guild, user_id: int) -> bool:
        if user_id == guild.owner_id:
            return True
        owners = {str(value) for value in getConfig(guild.id).get("owners", [])}
        return str(user_id) in owners

    def authorization_reason(
        self, guild: discord.Guild, user_id: int, category: str
    ) -> str | None:
        if self.bot.user and user_id == self.bot.user.id:
            return "Oxelate internal action"
        if user_id == guild.owner_id:
            return "Server Owner"
        owners = {str(value) for value in getConfig(guild.id).get("owners", [])}
        if str(user_id) in owners:
            return "Oxelate Extraowner"
        if is_whitelisted(guild.id, user_id, category):
            return f"Whitelisted for {CATEGORY_LABELS.get(category, category.title())}"
        return None

    def is_trusted(self, guild: discord.Guild, user_id: int, category: str) -> bool:
        """Backwards-compatible boolean authorization helper."""
        return self.authorization_reason(guild, user_id, category) is not None

    def permission_report(self, guild: discord.Guild) -> tuple[list[str], list[str]]:
        me = guild.me
        if me is None:
            return ["Oxelate member cache is unavailable"], []
        permissions = me.guild_permissions
        if permissions.administrator:
            missing: list[str] = []
        else:
            missing = [
                name.replace("_", " ").title()
                for name in REQUIRED_BOT_PERMISSIONS
                if not getattr(permissions, name, False)
            ]
        warnings: list[str] = []
        if me.top_role == guild.default_role:
            missing.append("A dedicated Oxelate role above @everyone")
        members_above = [
            member
            for member in guild.members
            if member.id != guild.owner_id
            and member.id != me.id
            and member.top_role >= me.top_role
        ]
        if members_above:
            warnings.append(
                f"{len(members_above)} member(s) are at or above Oxelate's role; "
                "Discord may block punishment for them."
            )
        return missing, warnings

    async def ensure_log_channel(
        self, guild: discord.Guild, *, force_new: bool = False
    ) -> discord.TextChannel:
        async with self._log_channel_lock(guild.id):
            settings = get_settings(guild.id)
            channel = (
                None
                if force_new
                else guild.get_channel(settings.get("log_channel_id"))
            )
            if not isinstance(channel, discord.TextChannel):
                channel = discord.utils.get(
                    guild.text_channels, name="oxelate-antinuke-logs"
                )
            if isinstance(channel, discord.TextChannel):
                for duplicate in guild.text_channels:
                    if (
                        duplicate.id != channel.id
                        and duplicate.name == "oxelate-antinuke-logs"
                        and duplicate.last_message_id is None
                    ):
                        with contextlib.suppress(
                            discord.Forbidden, discord.HTTPException
                        ):
                            await duplicate.delete(
                                reason="Oxelate AntiNuke duplicate empty log cleanup"
                            )
                set_log_channel(guild.id, channel.id)
                return channel

            me = guild.me
            if me is None:
                raise RuntimeError("Oxelate is not available in the guild member cache")
            overwrites: dict[Any, discord.PermissionOverwrite] = {
                guild.default_role: discord.PermissionOverwrite(view_channel=False),
                me: discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    embed_links=True,
                    read_message_history=True,
                    manage_messages=True,
                    manage_channels=True,
                ),
            }
            if guild.owner:
                overwrites[guild.owner] = discord.PermissionOverwrite(
                    view_channel=True, read_message_history=True
                )
            for owner_id in getConfig(guild.id).get("owners", []):
                with contextlib.suppress(TypeError, ValueError):
                    member = guild.get_member(int(owner_id))
                    if member:
                        overwrites[member] = discord.PermissionOverwrite(
                            view_channel=True, read_message_history=True
                        )

            channel = await guild.create_text_channel(
                "oxelate-antinuke-logs",
                overwrites=overwrites,
                reason="Oxelate AntiNuke automatic security logs",
            )
            set_log_channel(guild.id, channel.id)
            return channel

    async def _find_audit_entry(
        self,
        guild: discord.Guild,
        actions: Iterable[discord.AuditLogAction],
        *,
        target_id: int | None = None,
        max_age: float = 12.0,
    ) -> discord.AuditLogEntry | None:
        wanted = {action for action in actions if action is not None}
        if not wanted:
            return None
        for delay in (0.0, 0.45, 0.9):
            if delay:
                await asyncio.sleep(delay)
            after = discord.utils.utcnow() - timedelta(seconds=max_age)
            candidates: list[discord.AuditLogEntry] = []
            try:
                async for entry in guild.audit_logs(limit=15, after=after):
                    if entry.action not in wanted or entry.user is None:
                        continue
                    if entry.id in self._seen_audit_entries:
                        continue
                    if target_id is not None:
                        entry_target = getattr(entry.target, "id", None)
                        if entry_target != target_id:
                            continue
                    candidates.append(entry)
            except (discord.Forbidden, discord.HTTPException):
                return None
            if candidates:
                entry = max(candidates, key=lambda item: item.created_at)
                self._seen_audit_entries[entry.id] = asyncio.get_running_loop().time()
                self._prune_seen_audits()
                return entry
        return None

    def _prune_seen_audits(self) -> None:
        now = asyncio.get_running_loop().time()
        stale = [key for key, seen in self._seen_audit_entries.items() if now - seen > 90]
        for key in stale:
            self._seen_audit_entries.pop(key, None)

    async def _apply_punishment(
        self,
        guild: discord.Guild,
        executor_id: int,
        punishment: str,
        reason: str,
    ) -> str:
        if executor_id == guild.owner_id:
            return "blocked: Discord does not allow punishing the server owner"
        if self.bot.user and executor_id == self.bot.user.id:
            return "skipped: Oxelate internal action"

        member = guild.get_member(executor_id)
        me = guild.me
        if member and me and member.top_role >= me.top_role:
            return "blocked: executor role is at or above Oxelate"
        try:
            if punishment == "Ban":
                await guild.ban(
                    discord.Object(id=executor_id),
                    reason=reason,
                    delete_message_seconds=0,
                )
                return "success: banned"
            if punishment == "Kick":
                if member is None:
                    return "blocked: executor is no longer in the server"
                await member.kick(reason=reason)
                return "success: kicked"
            if punishment == "Strip":
                if member is None or me is None:
                    return "blocked: executor is no longer in the server"
                removable = [
                    role
                    for role in member.roles
                    if role != guild.default_role
                    and not role.managed
                    and role < me.top_role
                    and (
                        role.permissions.administrator
                        or role.permissions.manage_roles
                        or role.permissions.manage_channels
                        or role.permissions.manage_guild
                        or role.permissions.ban_members
                        or role.permissions.kick_members
                        or role.permissions.manage_webhooks
                    )
                ]
                if not removable:
                    return "success: no removable dangerous roles"
                await member.remove_roles(*removable, reason=reason)
                return f"success: stripped {len(removable)} dangerous role(s)"
            return "failed: unknown punishment"
        except discord.Forbidden:
            return "failed: Discord denied the punishment"
        except discord.HTTPException as error:
            return f"failed: Discord HTTP {getattr(error, 'status', 'error')}"

    async def _run_recoveries(self, recoveries: Sequence[Recovery | None]) -> str:
        unique: list[Recovery] = []
        seen: set[int] = set()
        for recovery in recoveries:
            if recovery is None or id(recovery) in seen:
                continue
            seen.add(id(recovery))
            unique.append(recovery)
        if not unique:
            return "unavailable for this Discord event"

        completed = 0
        failures: list[str] = []
        # Keep recovery order deterministic if a listener supplies more than
        # one rollback operation for a single unauthorized audit event.
        for recovery in reversed(unique):
            try:
                await recovery()
                completed += 1
            except discord.Forbidden:
                failures.append("Discord denied recovery")
            except discord.HTTPException as error:
                failures.append(f"Discord HTTP {getattr(error, 'status', 'error')}")
            except Exception as error:
                failures.append(type(error).__name__)
        if failures:
            return f"partial: {completed} restored; {', '.join(failures[:3])}"
        return f"success: {completed} change(s) restored"

    async def _handle_entry(
        self,
        guild: discord.Guild,
        entry: discord.AuditLogEntry,
        *,
        event_name: str,
        category: str,
        target_id: int | None,
        recovery: Recovery | None,
        details: str = "",
    ) -> str:
        if not is_enabled(guild.id) or entry.user is None:
            return "disabled"
        executor_id = entry.user.id
        if self.bot.user and executor_id == self.bot.user.id:
            return "internal"

        authorization = self.authorization_reason(guild, executor_id, category)
        if authorization is not None:
            await self._log_event(
                guild,
                event_name=event_name,
                executor_id=executor_id,
                target_id=target_id,
                authorized=True,
                punishment="None",
                punishment_result=f"Allowed — {authorization}",
                recovery_result="Not required",
                details=details,
                color=SUCCESS_COLOR,
            )
            return "allowed"

        settings = get_settings(guild.id)
        punishment = str(settings.get("punishment") or "Ban").title()
        reason = f"Oxelate AntiNuke | Unauthorized {event_name}"
        async with self._lock(guild.id):
            punishment_result = await self._apply_punishment(
                guild, executor_id, punishment, reason
            )
            recovery_result = await self._run_recoveries([recovery])

        if punishment_result.startswith("failed"):
            color = ERROR_COLOR
        elif punishment_result.startswith("blocked") or recovery_result.startswith("partial"):
            color = WARNING_COLOR
        else:
            color = SUCCESS_COLOR
        await self._log_event(
            guild,
            event_name=event_name,
            executor_id=executor_id,
            target_id=target_id,
            authorized=False,
            punishment=punishment,
            punishment_result=punishment_result,
            recovery_result=recovery_result,
            details=details,
            color=color,
        )
        return "enforced"

    @staticmethod
    def _display_result(value: str) -> str:
        prefixes = {
            "success: ": "",
            "blocked: ": "Blocked — ",
            "failed: ": "Failed — ",
            "partial: ": "Partial — ",
        }
        for prefix, replacement in prefixes.items():
            if value.lower().startswith(prefix):
                value = replacement + value[len(prefix):]
                break
        return value[:1].upper() + value[1:] if value else "Not available"

    async def _log_event(
        self,
        guild: discord.Guild,
        *,
        event_name: str,
        executor_id: int | None,
        target_id: int | None,
        authorized: bool,
        punishment: str | None,
        punishment_result: str,
        recovery_result: str,
        details: str,
        color: int,
    ) -> None:
        incident_id = record_incident(
            guild_id=guild.id,
            event_name=event_name,
            executor_id=executor_id,
            target_id=target_id,
            authorized=authorized,
            punishment=punishment,
            punishment_result=punishment_result,
            recovery_result=recovery_result,
            details=details,
        )
        try:
            channel = await self.ensure_log_channel(guild)
        except Exception:
            return
        icon = (
            EMOJI_SUCCESS
            if color == SUCCESS_COLOR
            else EMOJI_ERROR
            if color == ERROR_COLOR
            else EMOJI_WARNING
        )
        executor = (
            f"<@{executor_id}> (`{executor_id}`)" if executor_id else "*Unknown*"
        )
        target = f"`{target_id}`" if target_id else "*Not available*"
        response = (
            punishment_result
            if authorized
            else (
                f"{self._display_result(punishment_result)}"
                f" ({punishment or 'No punishment'})"
            )
        )
        recovery = self._display_result(recovery_result)
        embed = discord.Embed(
            description=(
                f"{icon} **__{event_name}__**\n\n"
                f"{EMOJI_INFO} **Executor:** {executor}\n"
                f"{EMOJI_INFO} **Target:** {target}\n"
                f"{EMOJI_INFO} **Response:** *{response}*\n"
                f"{EMOJI_INFO} **Recovery:** *{recovery}*"
            ),
            color=color,
            timestamp=discord.utils.utcnow(),
        )
        if details:
            embed.add_field(
                name=f"{EMOJI_INFO} Context",
                value=f"*{details[:1000]}*",
                inline=False,
            )
        embed.set_footer(
            text=(
                f"Incident #{incident_id}"
                + (f" • Executor ID: {executor_id}" if executor_id else "")
            )
        )
        with contextlib.suppress(discord.Forbidden, discord.HTTPException):
            await channel.send(embed=embed)

    async def _notify_permission_loss(
        self,
        guild: discord.Guild,
        missing: Sequence[str],
        executor_id: int | None,
    ) -> None:
        current = tuple(sorted(missing))
        if self._permission_alerts.get(guild.id) == current:
            return
        self._permission_alerts[guild.id] = current
        owner = guild.owner
        if owner is None:
            return
        embed = discord.Embed(
            title=f"{EMOJI_ERROR} Oxelate permissions were reduced",
            description=(
                f"AntiNuke protection in **{guild.name}** is limited until the missing "
                "permissions or role position are restored."
            ),
            color=ERROR_COLOR,
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Missing", value="\n".join(f"• {item}" for item in missing)[:1024], inline=False)
        embed.add_field(
            name="Detected executor",
            value=(f"<@{executor_id}> (`{executor_id}`)" if executor_id else "Could not verify — audit-log access may be missing"),
            inline=False,
        )
        embed.set_footer(text="Move Oxelate above protected roles and restore its requested permissions.")
        with contextlib.suppress(discord.Forbidden, discord.HTTPException):
            await owner.send(embed=embed)

    async def check_permission_health(
        self, guild: discord.Guild, executor_id: int | None = None
    ) -> None:
        if not is_enabled(guild.id):
            return
        missing, _ = self.permission_report(guild)
        if missing:
            await self._notify_permission_loss(guild, missing, executor_id)
        else:
            self._permission_alerts.pop(guild.id, None)

    @tasks.loop(minutes=5)
    async def permission_health(self) -> None:
        for guild in self.bot.guilds:
            with contextlib.suppress(Exception):
                if is_enabled(guild.id):
                    await self.ensure_log_channel(guild)
                await self.check_permission_health(guild)
            self._refresh_role_members(guild)

    @permission_health.before_loop
    async def before_permission_health(self) -> None:
        await self.bot.wait_until_ready()

    def _refresh_role_members(self, guild: discord.Guild) -> None:
        for role in guild.roles:
            self._role_members[(guild.id, role.id)] = {
                member.id for member in role.members
            }

    def _track_member_roles(
        self,
        guild: discord.Guild,
        member_id: int,
        before_roles: Sequence[discord.Role],
        after_roles: Sequence[discord.Role],
    ) -> None:
        """Keep role-recovery membership snapshots current for every update."""
        for role in before_roles:
            self._role_members.setdefault((guild.id, role.id), set()).discard(member_id)
        for role in after_roles:
            self._role_members.setdefault((guild.id, role.id), set()).add(member_id)

    @staticmethod
    def _role_has_sensitive_permissions(role: discord.Role) -> bool:
        permissions = role.permissions
        return any(
            bool(getattr(permissions, permission_name, False))
            for permission_name in DANGEROUS_PERMISSION_NAMES
        )

    async def _get_onboarding_role_ids(
        self, guild: discord.Guild
    ) -> tuple[set[int], bool]:
        """Return configured onboarding role IDs and whether Discord verified them.

        Guild onboarding support was added to discord.py after 2.4, so this
        helper intentionally works with both older and newer 2.x releases.
        """
        now = asyncio.get_running_loop().time()
        cached = self._onboarding_role_cache.get(guild.id)
        if cached and cached[0] > now:
            return set(cached[1]), cached[2]

        fetch_onboarding = getattr(guild, "onboarding", None)
        if not callable(fetch_onboarding):
            self._onboarding_role_cache[guild.id] = (now + 60.0, set(), False)
            return set(), False

        try:
            onboarding = await fetch_onboarding()
            role_ids: set[int] = set()
            for prompt in getattr(onboarding, "prompts", ()):
                for option in getattr(prompt, "options", ()):
                    role_ids.update(
                        int(role_id)
                        for role_id in getattr(option, "role_ids", ())
                    )
            self._onboarding_role_cache[guild.id] = (
                now + 300.0,
                role_ids,
                True,
            )
            return role_ids, True
        except (discord.Forbidden, discord.HTTPException, AttributeError, TypeError):
            self._onboarding_role_cache[guild.id] = (now + 60.0, set(), False)
            return set(), False

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        for guild in self.bot.guilds:
            self._refresh_role_members(guild)

    # ------------------------------ channels ------------------------------

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel) -> None:
        if not is_enabled(channel.guild.id):
            return
        entry = await self._find_audit_entry(
            channel.guild, [discord.AuditLogAction.channel_create], target_id=channel.id
        )
        if entry is None:
            return

        async def recover() -> str:
            await channel.delete(reason="Oxelate AntiNuke recovery: unauthorized channel creation")
            return "deleted unauthorized channel"

        await self._handle_entry(
            channel.guild,
            entry,
            event_name="Channel Created",
            category="channels",
            target_id=channel.id,
            recovery=recover,
            details=f"Channel: #{channel.name}",
        )

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        guild = channel.guild
        if not is_enabled(guild.id):
            return
        entry = await self._find_audit_entry(
            guild, [discord.AuditLogAction.channel_delete], target_id=channel.id
        )
        if entry is None:
            return
        was_log_channel = get_settings(guild.id).get("log_channel_id") == channel.id

        async def recover() -> str:
            if was_log_channel:
                await self.ensure_log_channel(guild, force_new=True)
                return "recreated the AntiNuke log channel"
            clone = await channel.clone(reason="Oxelate AntiNuke recovery: channel deletion")
            kwargs: dict[str, Any] = {"position": channel.position}
            if getattr(channel, "category", None):
                kwargs["category"] = channel.category
            await clone.edit(reason="Oxelate AntiNuke recovery: restore channel position", **kwargs)
            return "recreated deleted channel"

        result = await self._handle_entry(
            guild,
            entry,
            event_name="Channel Deleted",
            category="channels",
            target_id=channel.id,
            recovery=recover,
            details=f"Channel: #{channel.name}",
        )
        if was_log_channel and result == "allowed":
            with contextlib.suppress(Exception):
                await self.ensure_log_channel(guild, force_new=True)

    @commands.Cog.listener()
    async def on_guild_channel_update(
        self, before: discord.abc.GuildChannel, after: discord.abc.GuildChannel
    ) -> None:
        if not is_enabled(after.guild.id):
            return
        entry = await self._find_audit_entry(
            after.guild, [discord.AuditLogAction.channel_update], target_id=after.id
        )
        if entry is None:
            return

        async def recover() -> str:
            kwargs: dict[str, Any] = {
                "name": before.name,
                "position": before.position,
                "overwrites": before.overwrites,
            }
            if hasattr(before, "category"):
                kwargs["category"] = before.category
            for attribute in (
                "topic", "slowmode_delay", "nsfw", "bitrate", "user_limit",
                "rtc_region", "video_quality_mode", "default_auto_archive_duration",
                "default_thread_slowmode_delay",
            ):
                if hasattr(before, attribute):
                    kwargs[attribute] = getattr(before, attribute)
            await after.edit(reason="Oxelate AntiNuke recovery: channel update", **kwargs)
            return "restored channel settings"

        await self._handle_entry(
            after.guild,
            entry,
            event_name="Channel Updated",
            category="channels",
            target_id=after.id,
            recovery=recover,
            details=f"Channel: #{before.name}",
        )

    # -------------------------------- roles -------------------------------

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role) -> None:
        if not is_enabled(role.guild.id):
            return
        entry = await self._find_audit_entry(
            role.guild, [discord.AuditLogAction.role_create], target_id=role.id
        )
        if entry is None:
            return
        self._role_members[(role.guild.id, role.id)] = set()

        async def recover() -> str:
            await role.delete(reason="Oxelate AntiNuke recovery: unauthorized role creation")
            return "deleted unauthorized role"

        await self._handle_entry(
            role.guild,
            entry,
            event_name="Role Created",
            category="roles",
            target_id=role.id,
            recovery=recover,
            details=f"Role: {role.name}",
        )

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        guild = role.guild
        if not is_enabled(guild.id):
            return
        entry = await self._find_audit_entry(
            guild, [discord.AuditLogAction.role_delete], target_id=role.id
        )
        if entry is None:
            return
        member_ids = list(
            self._role_members.pop(
                (guild.id, role.id), {member.id for member in role.members}
            )
        )

        async def recover() -> str:
            if role.managed:
                return "managed role cannot be recreated by a bot"
            restored = await guild.create_role(
                name=role.name,
                permissions=role.permissions,
                colour=role.colour,
                hoist=role.hoist,
                mentionable=role.mentionable,
                reason="Oxelate AntiNuke recovery: role deletion",
            )
            await restored.edit(position=role.position, reason="Oxelate AntiNuke recovery: role position")
            for member_id in member_ids:
                member = guild.get_member(member_id)
                if member and guild.me and restored < guild.me.top_role:
                    with contextlib.suppress(discord.Forbidden, discord.HTTPException):
                        await member.add_roles(restored, reason="Oxelate AntiNuke recovery: role assignment")
            return f"recreated role and restored {len(member_ids)} assignment(s)"

        await self._handle_entry(
            guild,
            entry,
            event_name="Role Deleted",
            category="roles",
            target_id=role.id,
            recovery=recover,
            details=f"Role: {role.name}",
        )

    @commands.Cog.listener()
    async def on_guild_role_update(self, before: discord.Role, after: discord.Role) -> None:
        guild = after.guild
        if not is_enabled(guild.id):
            return
        entry = await self._find_audit_entry(
            guild, [discord.AuditLogAction.role_update], target_id=after.id
        )
        if entry is None:
            return
        dangerous_added = [
            name
            for name in DANGEROUS_PERMISSION_NAMES
            if getattr(after.permissions, name, False)
            and not getattr(before.permissions, name, False)
        ]

        async def recover() -> str:
            await after.edit(
                name=before.name,
                permissions=before.permissions,
                colour=before.colour,
                hoist=before.hoist,
                mentionable=before.mentionable,
                position=before.position,
                reason="Oxelate AntiNuke recovery: role update",
            )
            return "restored role name, colour, permissions and position"

        await self._handle_entry(
            guild,
            entry,
            event_name="Dangerous Permissions Granted" if dangerous_added else "Role Updated",
            category="roles",
            target_id=after.id,
            recovery=recover,
            details=(
                f"Role: {before.name}. Added: {', '.join(dangerous_added)}"
                if dangerous_added else f"Role: {before.name}"
            ),
        )
        if guild.me and after.id == guild.me.top_role.id:
            await self.check_permission_health(guild, entry.user.id if entry.user else None)

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        guild = after.guild
        if not is_enabled(guild.id) or before.roles == after.roles:
            return

        before_role_ids = {role.id for role in before.roles}
        after_role_ids = {role.id for role in after.roles}
        added_roles = [
            role
            for role in after.roles
            if role.id not in before_role_ids and role != guild.default_role
        ]
        removed_roles = [
            role
            for role in before.roles
            if role.id not in after_role_ids and role != guild.default_role
        ]
        changed_roles = added_roles + removed_roles
        self._track_member_roles(guild, after.id, before.roles, after.roles)

        # Discord integrations own managed roles. They cannot be manually
        # assigned and must never trigger a member-role punishment.
        if changed_roles and all(role.managed for role in changed_roles):
            return

        entry = await self._find_audit_entry(
            guild,
            [discord.AuditLogAction.member_role_update],
            target_id=after.id,
            max_age=5.0,
        )
        if entry is None:
            return

        executor_id = entry.user.id if entry.user else None
        executor_is_target = executor_id == after.id
        screening_completed = before.pending is True and after.pending is False
        changed_role_ids = {role.id for role in changed_roles}
        onboarding_role_ids: set[int] = set()
        if executor_is_target or screening_completed:
            onboarding_role_ids, _ = await self._get_onboarding_role_ids(guild)
        onboarding_roles_only = bool(changed_role_ids) and changed_role_ids.issubset(
            onboarding_role_ids
        )
        sensitive_role_added = any(
            self._role_has_sensitive_permissions(role) for role in added_roles
        )
        member_could_manage_roles = bool(
            before.guild_permissions.administrator
            or before.guild_permissions.manage_roles
        )

        native_allow_reason: str | None = None
        if executor_is_target and screening_completed and not sensitive_role_added:
            native_allow_reason = "Discord Membership Screening"
        elif executor_is_target and onboarding_roles_only and not sensitive_role_added:
            native_allow_reason = "Discord Onboarding"
        elif (
            executor_is_target
            and not member_could_manage_roles
            and not sensitive_role_added
        ):
            # A member without Manage Roles cannot call Discord's role API on
            # themselves. A self-attributed, non-sensitive change is therefore
            # Discord onboarding/screening or another native self-service flow.
            native_allow_reason = "Discord Self-Service Role Selection"

        role_summary = (
            f"Member: {after} | "
            f"Added: {', '.join(role.name for role in added_roles) or 'None'} | "
            f"Removed: {', '.join(role.name for role in removed_roles) or 'None'}"
        )
        if native_allow_reason is not None:
            await self._log_event(
                guild,
                event_name="Member Roles Updated",
                executor_id=executor_id,
                target_id=after.id,
                authorized=True,
                punishment="None",
                punishment_result=f"Allowed — {native_allow_reason}",
                recovery_result="Not required",
                details=role_summary,
                color=SUCCESS_COLOR,
            )
            return

        async def recover() -> str:
            await after.edit(
                roles=[
                    role
                    for role in before.roles
                    if role != guild.default_role and not role.managed
                ],
                reason="Oxelate AntiNuke recovery: member role update",
            )
            return "restored member roles"

        await self._handle_entry(
            guild,
            entry,
            event_name="Member Roles Updated",
            category="member_roles",
            target_id=after.id,
            recovery=recover,
            details=role_summary,
        )
        if self.bot.user and after.id == self.bot.user.id:
            await self.check_permission_health(guild, entry.user.id if entry.user else None)

    # ------------------------------ moderation ----------------------------

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User) -> None:
        if not is_enabled(guild.id):
            return
        entry = await self._find_audit_entry(
            guild, [discord.AuditLogAction.ban], target_id=user.id
        )
        if entry is None:
            return

        async def recover() -> str:
            await guild.unban(user, reason="Oxelate AntiNuke recovery: unauthorized ban")
            return "unbanned the affected user"

        await self._handle_entry(
            guild,
            entry,
            event_name="Member Banned",
            category="moderation",
            target_id=user.id,
            recovery=recover,
            details=f"Affected user: {user}",
        )

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User) -> None:
        if not is_enabled(guild.id):
            return
        entry = await self._find_audit_entry(
            guild, [discord.AuditLogAction.unban], target_id=user.id
        )
        if entry is None:
            return

        async def recover() -> str:
            await guild.ban(user, reason="Oxelate AntiNuke recovery: unauthorized unban", delete_message_seconds=0)
            return "restored the previous ban"

        await self._handle_entry(
            guild,
            entry,
            event_name="Member Unbanned",
            category="moderation",
            target_id=user.id,
            recovery=recover,
            details=f"Affected user: {user}",
        )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        guild = member.guild
        if not is_enabled(guild.id):
            return
        entry = await self._find_audit_entry(
            guild, [discord.AuditLogAction.kick], target_id=member.id, max_age=6
        )
        event_name = "Member Kicked"
        if entry is None:
            entry = await self._find_audit_entry(
                guild, [discord.AuditLogAction.member_prune], max_age=6
            )
            event_name = "Members Pruned"
        if entry is None:
            return
        await self._handle_entry(
            guild,
            entry,
            event_name=event_name,
            category="moderation",
            target_id=member.id if event_name == "Member Kicked" else None,
            recovery=None,
            details="Discord cannot automatically rejoin kicked or pruned members.",
        )

    # ------------------------------ bot adds ------------------------------

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        if not member.bot or not is_enabled(member.guild.id):
            return
        guild = member.guild
        entry = await self._find_audit_entry(
            guild, [discord.AuditLogAction.bot_add], target_id=member.id
        )
        if entry is None or entry.user is None:
            return
        verified = bool(getattr(member.public_flags, "verified_bot", False))
        authorization = self.authorization_reason(guild, entry.user.id, "bots")

        # Unverified bots are never permitted to remain in a protected guild.
        # An authorized adder is not punished, but the unverified bot itself is
        # removed and the policy decision is recorded.
        if not verified and authorization is not None:
            try:
                await guild.ban(
                    member,
                    reason="Oxelate AntiNuke | Unverified Bot Addition",
                    delete_message_seconds=0,
                )
                removal_result = "success: unverified bot banned"
                color = SUCCESS_COLOR
            except discord.Forbidden:
                removal_result = "failed: Discord denied unverified bot removal"
                color = ERROR_COLOR
            except discord.HTTPException as error:
                removal_result = (
                    f"failed: Discord HTTP {getattr(error, 'status', 'error')}"
                )
                color = ERROR_COLOR
            await self._log_event(
                guild,
                event_name="Unverified Bot Rejected",
                executor_id=entry.user.id,
                target_id=member.id,
                authorized=True,
                punishment="None",
                punishment_result=f"Allowed — {authorization}",
                recovery_result=removal_result,
                details="Authorized adder retained; unverified bot blocked by server policy.",
                color=color,
            )
            return

        async def recover() -> str:
            await guild.ban(
                member,
                reason="Oxelate AntiNuke: unauthorized bot addition",
                delete_message_seconds=0,
            )
            return "removed the added bot"

        await self._handle_entry(
            guild,
            entry,
            event_name="Bot Added",
            category="bots",
            target_id=member.id,
            recovery=recover,
            details=f"Bot verification: {'Verified' if verified else 'Unverified'}",
        )
    # -------------------------- webhooks/assets ---------------------------

    @commands.Cog.listener()
    async def on_webhooks_update(self, channel: discord.abc.GuildChannel) -> None:
        guild = channel.guild
        if not is_enabled(guild.id):
            return
        actions = [
            discord.AuditLogAction.webhook_create,
            discord.AuditLogAction.webhook_update,
            discord.AuditLogAction.webhook_delete,
        ]
        entry = await self._find_audit_entry(guild, actions)
        if entry is None:
            return
        target_id = getattr(entry.target, "id", None)

        async def recover() -> str:
            if entry.action == discord.AuditLogAction.webhook_create:
                for webhook in await channel.webhooks():
                    if webhook.id == target_id:
                        await webhook.delete(reason="Oxelate AntiNuke recovery: webhook creation")
                        return "deleted unauthorized webhook"
                return "webhook was already absent"
            if entry.action == discord.AuditLogAction.webhook_delete:
                name = getattr(entry.target, "name", None) or "Recovered Webhook"
                await channel.create_webhook(name=name, reason="Oxelate AntiNuke recovery: webhook deletion")
                return "created replacement webhook (Discord cannot restore its old token)"
            webhook = discord.utils.get(await channel.webhooks(), id=target_id)
            if webhook is None:
                return "updated webhook no longer exists"
            before_name = getattr(entry.before, "name", None)
            if before_name:
                await webhook.edit(name=before_name, reason="Oxelate AntiNuke recovery: webhook update")
            return "restored available webhook settings"

        await self._handle_entry(
            guild,
            entry,
            event_name=f"Webhook {entry.action.name.replace('webhook_', '').title()}",
            category="webhooks",
            target_id=target_id,
            recovery=recover,
            details=f"Channel: #{getattr(channel, 'name', 'unknown')}",
        )

    @commands.Cog.listener()
    async def on_guild_emojis_update(
        self,
        guild: discord.Guild,
        before: Sequence[discord.Emoji],
        after: Sequence[discord.Emoji],
    ) -> None:
        if not is_enabled(guild.id):
            return
        before_map = {item.id: item for item in before}
        after_map = {item.id: item for item in after}
        created = [item for item in after if item.id not in before_map]
        deleted = [item for item in before if item.id not in after_map]
        updated = [item for item in after if item.id in before_map and item.name != before_map[item.id].name]
        for item, action, label in (
            *((emoji, discord.AuditLogAction.emoji_create, "Emoji Created") for emoji in created),
            *((emoji, discord.AuditLogAction.emoji_delete, "Emoji Deleted") for emoji in deleted),
            *((emoji, discord.AuditLogAction.emoji_update, "Emoji Updated") for emoji in updated),
        ):
            entry = await self._find_audit_entry(guild, [action], target_id=item.id)
            if entry is None:
                continue
            old = before_map.get(item.id)
            image: bytes | None = None
            if action == discord.AuditLogAction.emoji_delete:
                with contextlib.suppress(discord.HTTPException):
                    image = await item.read()

            async def recover(
                current: discord.Emoji = item,
                audit_action: discord.AuditLogAction = action,
                previous: discord.Emoji | None = old,
                image_bytes: bytes | None = image,
            ) -> str:
                if audit_action == discord.AuditLogAction.emoji_create:
                    await current.delete(reason="Oxelate AntiNuke recovery: emoji creation")
                    return "deleted unauthorized emoji"
                if audit_action == discord.AuditLogAction.emoji_update and previous:
                    await current.edit(name=previous.name, reason="Oxelate AntiNuke recovery: emoji update")
                    return "restored emoji name"
                if image_bytes:
                    await guild.create_custom_emoji(name=current.name, image=image_bytes, reason="Oxelate AntiNuke recovery: emoji deletion")
                    return "recreated deleted emoji"
                return "emoji image was unavailable for recovery"

            await self._handle_entry(
                guild,
                entry,
                event_name=label,
                category="assets",
                target_id=item.id,
                recovery=recover,
                details=f"Emoji: {item.name}",
            )

    @commands.Cog.listener()
    async def on_guild_stickers_update(
        self,
        guild: discord.Guild,
        before: Sequence[discord.GuildSticker],
        after: Sequence[discord.GuildSticker],
    ) -> None:
        if not is_enabled(guild.id):
            return
        before_map = {item.id: item for item in before}
        after_map = {item.id: item for item in after}
        items = []
        items.extend((item, discord.AuditLogAction.sticker_create, "Sticker Created") for item in after if item.id not in before_map)
        items.extend((item, discord.AuditLogAction.sticker_delete, "Sticker Deleted") for item in before if item.id not in after_map)
        items.extend((item, discord.AuditLogAction.sticker_update, "Sticker Updated") for item in after if item.id in before_map and (item.name, item.description, item.emoji) != (before_map[item.id].name, before_map[item.id].description, before_map[item.id].emoji))
        for item, action, label in items:
            entry = await self._find_audit_entry(guild, [action], target_id=item.id)
            if entry is None:
                continue
            previous = before_map.get(item.id)
            image: bytes | None = None
            if action == discord.AuditLogAction.sticker_delete:
                with contextlib.suppress(discord.HTTPException):
                    image = await item.read()

            async def recover(
                current: discord.GuildSticker = item,
                audit_action: discord.AuditLogAction = action,
                old: discord.GuildSticker | None = previous,
                image_bytes: bytes | None = image,
            ) -> str:
                if audit_action == discord.AuditLogAction.sticker_create:
                    await current.delete(reason="Oxelate AntiNuke recovery: sticker creation")
                    return "deleted unauthorized sticker"
                if audit_action == discord.AuditLogAction.sticker_update and old:
                    await current.edit(name=old.name, description=old.description, emoji=old.emoji, reason="Oxelate AntiNuke recovery: sticker update")
                    return "restored sticker settings"
                if image_bytes:
                    extension = {
                        discord.StickerFormatType.png: "png",
                        discord.StickerFormatType.apng: "png",
                        discord.StickerFormatType.lottie: "json",
                        discord.StickerFormatType.gif: "gif",
                    }.get(current.format, "png")
                    file = discord.File(io.BytesIO(image_bytes), filename=f"{current.name}.{extension}")
                    await guild.create_sticker(
                        name=current.name,
                        description=current.description or "Recovered by Oxelate",
                        emoji=current.emoji,
                        file=file,
                        reason="Oxelate AntiNuke recovery: sticker deletion",
                    )
                    return "recreated deleted sticker"
                return "sticker image was unavailable for recovery"

            await self._handle_entry(
                guild,
                entry,
                event_name=label,
                category="assets",
                target_id=item.id,
                recovery=recover,
                details=f"Sticker: {item.name}",
            )

    # ---------------------- guild and extended events ---------------------

    @commands.Cog.listener()
    async def on_guild_update(self, before: discord.Guild, after: discord.Guild) -> None:
        if not is_enabled(after.id):
            return
        entry = await self._find_audit_entry(after, [discord.AuditLogAction.guild_update], target_id=after.id)
        if entry is None:
            return

        async def recover() -> str:
            icon = await before.icon.read() if before.icon else None
            await after.edit(
                name=before.name,
                description=before.description,
                verification_level=before.verification_level,
                default_notifications=before.default_notifications,
                explicit_content_filter=before.explicit_content_filter,
                afk_channel=before.afk_channel,
                afk_timeout=before.afk_timeout,
                system_channel=before.system_channel,
                rules_channel=before.rules_channel,
                public_updates_channel=before.public_updates_channel,
                premium_progress_bar_enabled=before.premium_progress_bar_enabled,
                icon=icon,
                reason="Oxelate AntiNuke recovery: server update",
            )
            return "restored available server settings"

        await self._handle_entry(
            after,
            entry,
            event_name="Server Configuration Updated",
            category="server",
            target_id=after.id,
            recovery=recover,
            details=f"Server: {after.name}",
        )

    @commands.Cog.listener()
    async def on_automod_rule_create(self, rule: discord.AutoModRule) -> None:
        await self._handle_automod(rule.guild, rule, discord.AuditLogAction.automod_rule_create, "AutoMod Rule Created", lambda: rule.delete(reason="Oxelate AntiNuke recovery: AutoMod creation"))

    @commands.Cog.listener()
    async def on_automod_rule_update(self, before: discord.AutoModRule, after: discord.AutoModRule) -> None:
        async def recover() -> str:
            await after.edit(
                name=before.name,
                event_type=before.event_type,
                trigger=before.trigger,
                actions=before.actions,
                enabled=before.enabled,
                exempt_roles=before.exempt_roles,
                exempt_channels=before.exempt_channels,
                reason="Oxelate AntiNuke recovery: AutoMod update",
            )
            return "restored AutoMod rule"
        await self._handle_automod(after.guild, after, discord.AuditLogAction.automod_rule_update, "AutoMod Rule Updated", recover)

    @commands.Cog.listener()
    async def on_automod_rule_delete(self, rule: discord.AutoModRule) -> None:
        async def recover() -> str:
            await rule.guild.create_automod_rule(
                name=rule.name,
                event_type=rule.event_type,
                trigger=rule.trigger,
                actions=rule.actions,
                enabled=rule.enabled,
                exempt_roles=rule.exempt_roles,
                exempt_channels=rule.exempt_channels,
                reason="Oxelate AntiNuke recovery: AutoMod deletion",
            )
            return "recreated AutoMod rule"
        await self._handle_automod(rule.guild, rule, discord.AuditLogAction.automod_rule_delete, "AutoMod Rule Deleted", recover)

    async def _handle_automod(
        self,
        guild: discord.Guild,
        rule: discord.AutoModRule,
        action: discord.AuditLogAction,
        label: str,
        recovery: Recovery,
    ) -> None:
        if not is_enabled(guild.id):
            return
        entry = await self._find_audit_entry(guild, [action], target_id=rule.id)
        if entry:
            await self._handle_entry(guild, entry, event_name=label, category="automod", target_id=rule.id, recovery=recovery, details=f"Rule: {rule.name}")

    @commands.Cog.listener()
    async def on_scheduled_event_create(self, event: discord.ScheduledEvent) -> None:
        async def recover() -> str:
            await event.delete(reason="Oxelate AntiNuke recovery: scheduled event creation")
            return "deleted unauthorized scheduled event"
        await self._handle_scheduled_event(event, discord.AuditLogAction.scheduled_event_create, "Scheduled Event Created", recover)

    @commands.Cog.listener()
    async def on_scheduled_event_update(self, before: discord.ScheduledEvent, after: discord.ScheduledEvent) -> None:
        async def recover() -> str:
            await after.edit(
                name=before.name,
                description=before.description,
                start_time=before.start_time,
                end_time=before.end_time,
                channel=before.channel,
                privacy_level=before.privacy_level,
                entity_type=before.entity_type,
                location=before.location,
                reason="Oxelate AntiNuke recovery: scheduled event update",
            )
            return "restored scheduled event"
        await self._handle_scheduled_event(after, discord.AuditLogAction.scheduled_event_update, "Scheduled Event Updated", recover)

    @commands.Cog.listener()
    async def on_scheduled_event_delete(self, event: discord.ScheduledEvent) -> None:
        async def recover() -> str:
            kwargs: dict[str, Any] = {
                "name": event.name,
                "start_time": event.start_time,
                "entity_type": event.entity_type,
                "privacy_level": event.privacy_level,
                "description": event.description,
                "reason": "Oxelate AntiNuke recovery: scheduled event deletion",
            }
            if event.channel:
                kwargs["channel"] = event.channel
            if event.location:
                kwargs["location"] = event.location
            if event.end_time:
                kwargs["end_time"] = event.end_time
            await event.guild.create_scheduled_event(**kwargs)
            return "recreated scheduled event"
        await self._handle_scheduled_event(event, discord.AuditLogAction.scheduled_event_delete, "Scheduled Event Deleted", recover)

    async def _handle_scheduled_event(
        self,
        event: discord.ScheduledEvent,
        action: discord.AuditLogAction,
        label: str,
        recovery: Recovery,
    ) -> None:
        if not is_enabled(event.guild.id):
            return
        entry = await self._find_audit_entry(event.guild, [action], target_id=event.id)
        if entry:
            await self._handle_entry(event.guild, entry, event_name=label, category="events", target_id=event.id, recovery=recovery, details=f"Event: {event.name}")

    @commands.Cog.listener()
    async def on_integrations_update(self, guild: discord.Guild) -> None:
        if not is_enabled(guild.id):
            return
        actions = [
            discord.AuditLogAction.integration_create,
            discord.AuditLogAction.integration_update,
            discord.AuditLogAction.integration_delete,
        ]
        entry = await self._find_audit_entry(guild, actions)
        if entry is None:
            return
        target_id = getattr(entry.target, "id", None)

        async def recover() -> str:
            if entry.action == discord.AuditLogAction.integration_create and hasattr(entry.target, "delete"):
                await entry.target.delete(reason="Oxelate AntiNuke recovery: integration creation")
                return "deleted unauthorized integration"
            return "Discord does not expose enough data to exactly restore this integration"

        await self._handle_entry(
            guild,
            entry,
            event_name=f"Integration {entry.action.name.replace('integration_', '').title()}",
            category="integrations",
            target_id=target_id,
            recovery=recover,
            details="Integration recovery depends on the external provider.",
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(OxelateAntiNuke(bot))
