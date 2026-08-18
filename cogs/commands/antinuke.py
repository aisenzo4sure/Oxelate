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

"""Oxelate AntiNuke commands and interactive configuration panels."""

from __future__ import annotations

import asyncio
from datetime import datetime

import aiosqlite
import discord
from discord.ext import commands

from utils.antinuke_runtime import (
    EMOJI_DISABLED,
    EMOJI_ENABLED,
    EMOJI_ERROR,
    EMOJI_INFO,
    EMOJI_SUCCESS,
    EMOJI_WARNING,
    ERROR_COLOR,
    SUCCESS_COLOR,
    WARNING_COLOR,
)
from utils.antinuke_store import (
    WHITELIST_CATEGORIES,
    add_whitelist,
    clear_whitelist,
    get_settings,
    get_whitelist_categories,
    is_enabled,
    list_whitelist,
    remove_whitelist,
    set_enabled,
    set_punishment,
)
from utils.tool import getConfig, updateConfig


def _engine(bot: commands.Bot):
    return bot.get_cog("OxelateAntiNuke")


def _is_manager(guild: discord.Guild, user_id: int) -> bool:
    if user_id == guild.owner_id:
        return True
    owners = {str(value) for value in getConfig(guild.id).get("owners", [])}
    return str(user_id) in owners


def _error(description: str, *, title: str | None = None) -> discord.Embed:
    return discord.Embed(
        title=title,
        description=f"{EMOJI_ERROR} {description}",
        color=ERROR_COLOR,
    )


def _warning(description: str, *, title: str | None = None) -> discord.Embed:
    return discord.Embed(
        title=title,
        description=f"{EMOJI_WARNING} {description}",
        color=WARNING_COLOR,
    )


def _success(description: str, *, title: str | None = None) -> discord.Embed:
    return discord.Embed(
        title=title,
        description=f"{EMOJI_SUCCESS} {description}",
        color=SUCCESS_COLOR,
    )


async def is_premium_guild(guild_id: int) -> bool:
    """Retain the existing extra-owner limits without the old missing-await bug."""
    try:
        async with aiosqlite.connect("database/premium_codes.db") as database:
            async with database.execute(
                "SELECT expires_at FROM premium_users WHERE guild_id=? ORDER BY expires_at DESC LIMIT 1",
                (guild_id,),
            ) as cursor:
                row = await cursor.fetchone()
        if not row or not row[0]:
            return False
        expiry = datetime.fromisoformat(str(row[0]))
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=discord.utils.utcnow().tzinfo)
        return expiry > discord.utils.utcnow()
    except (ValueError, aiosqlite.Error):
        return False


def build_dashboard(bot: commands.Bot, guild: discord.Guild) -> discord.Embed:
    settings = get_settings(guild.id)
    enabled = bool(settings.get("enabled"))
    engine = _engine(bot)
    missing, warnings = engine.permission_report(guild) if engine else (["Security engine unavailable"], [])
    color = SUCCESS_COLOR if enabled and not missing else WARNING_COLOR
    status = f"{EMOJI_ENABLED} Active" if enabled else f"{EMOJI_DISABLED} Temporarily disabled"
    whitelist_count = len(list_whitelist(guild.id))
    log_channel_id = settings.get("log_channel_id")

    embed = discord.Embed(
        title=f"Oxelate Security • {guild.name}",
        description=(
            f"**Protection:** {status}\n"
            f"**Punishment:** `{settings.get('punishment', 'Ban')}`\n"
            f"**Auto Recovery:** {EMOJI_ENABLED}\n"
            f"**Trusted Targets:** `{whitelist_count}`\n"
            f"**Incident Logs:** {f'<#{log_channel_id}>' if log_channel_id else 'Not created'}"
        ),
        color=color,
        timestamp=discord.utils.utcnow(),
    )
    if engine:
        for heading, modules in engine.module_groups():
            lines = "\n".join(f"{EMOJI_ENABLED if enabled else EMOJI_DISABLED} {module}" for module in modules)
            embed.add_field(name=heading, value=lines, inline=False)
    if missing:
        embed.add_field(
            name=f"{EMOJI_ERROR} Missing requirements",
            value="\n".join(f"• {item}" for item in missing)[:1024],
            inline=False,
        )
    elif warnings:
        embed.add_field(
            name=f"{EMOJI_WARNING} Hierarchy notice",
            value="\n".join(warnings)[:1024],
            inline=False,
        )
    embed.set_footer(text="All supported safeguards are controlled by the master AntiNuke switch.")
    if bot.user:
        embed.set_thumbnail(url=bot.user.display_avatar.url)
    return embed


def build_whitelist_embed(
    bot: commands.Bot,
    guild: discord.Guild,
    target: discord.Member,
    actor: discord.abc.User,
    *,
    color: int = WARNING_COLOR,
    notice: str | None = None,
) -> discord.Embed:
    engine = _engine(bot)
    labels = engine.category_labels() if engine else {name: name.replace("_", " ").title() for name in WHITELIST_CATEGORIES}
    selected = set(get_whitelist_categories(guild.id, target.id))
    all_trusted = "all" in selected
    lines = []
    for category in WHITELIST_CATEGORIES:
        icon = EMOJI_ENABLED if all_trusted or category in selected else EMOJI_DISABLED
        lines.append(f"{icon} {labels.get(category, category.title())}")
    embed = discord.Embed(
        title=f"Oxelate Whitelist • {guild.name}",
        description=(f"{notice}\n\n" if notice else "") + "\n".join(lines),
        color=color,
    )
    embed.add_field(name="Executor", value=actor.mention, inline=True)
    embed.add_field(name="Target", value=f"{target.mention}\n`{target.id}`", inline=True)
    embed.add_field(
        name="Scope",
        value="Every safeguard" if all_trusted else f"{len(selected)} selected categor{'y' if len(selected) == 1 else 'ies'}",
        inline=True,
    )
    embed.set_footer(text="Bots and humans are authorized only for their selected safeguard categories.")
    if bot.user:
        embed.set_thumbnail(url=bot.user.display_avatar.url)
    return embed


class ManagerView(discord.ui.View):
    def __init__(self, guild_id: int, author_id: int, *, timeout: float = 120) -> None:
        super().__init__(timeout=timeout)
        self.guild_id = guild_id
        self.author_id = author_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        guild = interaction.guild
        if guild is None or guild.id != self.guild_id:
            return False
        if interaction.user.id != self.author_id or not _is_manager(guild, interaction.user.id):
            await interaction.response.send_message(
                embed=_error("Only the server owner or a configured extra owner can use this panel."),
                ephemeral=True,
            )
            return False
        return True


class DisableView(ManagerView):
    @discord.ui.button(
        label="Temporarily Disable",
        style=discord.ButtonStyle.danger,
        emoji=discord.PartialEmoji.from_str(EMOJI_DISABLED),
    )
    async def disable(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        assert interaction.guild is not None
        set_enabled(interaction.guild.id, False, interaction.user.id)
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(
            embed=_success(
                "AntiNuke is temporarily disabled. Whitelists, punishment and log settings are saved.",
                title="Oxelate AntiNuke Disabled",
            ),
            view=self,
        )
        self.stop()

    @discord.ui.button(
        label="Keep Enabled",
        style=discord.ButtonStyle.secondary,
        emoji=discord.PartialEmoji.from_str(EMOJI_ENABLED),
    )
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(
            embed=_warning("No settings were changed. AntiNuke remains enabled."),
            view=self,
        )
        self.stop()


class PunishmentView(ManagerView):
    async def _choose(self, interaction: discord.Interaction, value: str) -> None:
        assert interaction.guild is not None
        selected = set_punishment(interaction.guild.id, value)
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(
            embed=_success(
                f"Default punishment for unauthorized executors is now **{selected}**.",
                title="Punishment Updated",
            ),
            view=self,
        )
        self.stop()

    @discord.ui.button(label="Ban", style=discord.ButtonStyle.danger, emoji=discord.PartialEmoji.from_str(EMOJI_ERROR))
    async def ban(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._choose(interaction, "Ban")

    @discord.ui.button(label="Kick", style=discord.ButtonStyle.primary, emoji=discord.PartialEmoji.from_str(EMOJI_WARNING))
    async def kick(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._choose(interaction, "Kick")

    @discord.ui.button(label="Strip", style=discord.ButtonStyle.secondary, emoji=discord.PartialEmoji.from_str(EMOJI_INFO))
    async def strip(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._choose(interaction, "Strip")


class WhitelistCategorySelect(discord.ui.Select):
    def __init__(self, parent_view: "WhitelistView") -> None:
        self.parent_view = parent_view
        engine = _engine(parent_view.bot)
        labels = engine.category_labels() if engine else {}
        options = [
            discord.SelectOption(
                label=labels.get(category, category.replace("_", " ").title()),
                value=category,
                emoji=discord.PartialEmoji.from_str(EMOJI_ENABLED),
            )
            for category in WHITELIST_CATEGORIES
        ]
        super().__init__(
            placeholder="Choose one or more authorized categories",
            min_values=1,
            max_values=len(options),
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        categories = add_whitelist(
            interaction.guild.id,
            self.parent_view.target.id,
            self.values,
            interaction.user.id,
        )
        embed = build_whitelist_embed(
            self.parent_view.bot,
            interaction.guild,
            self.parent_view.target,
            interaction.user,
            color=SUCCESS_COLOR,
            notice=f"{EMOJI_SUCCESS} Trusted categories saved: **{len(categories)}**.",
        )
        await interaction.response.edit_message(embed=embed, view=self.parent_view)


class WhitelistView(ManagerView):
    def __init__(self, bot: commands.Bot, guild_id: int, author_id: int, target: discord.Member) -> None:
        super().__init__(guild_id, author_id)
        self.bot = bot
        self.target = target
        self.add_item(WhitelistCategorySelect(self))

    @discord.ui.button(
        label="Trust In Every Safeguard",
        style=discord.ButtonStyle.success,
        emoji=discord.PartialEmoji.from_str(EMOJI_ENABLED),
        row=1,
    )
    async def trust_all(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        assert interaction.guild is not None
        add_whitelist(interaction.guild.id, self.target.id, ["all"], interaction.user.id)
        embed = build_whitelist_embed(
            self.bot,
            interaction.guild,
            self.target,
            interaction.user,
            color=SUCCESS_COLOR,
            notice=f"{EMOJI_SUCCESS} {self.target.mention} is authorized for every safeguard.",
        )
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(
        label="Remove From All Categories",
        style=discord.ButtonStyle.danger,
        emoji=discord.PartialEmoji.from_str(EMOJI_DISABLED),
        row=1,
    )
    async def remove_all(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        assert interaction.guild is not None
        removed = remove_whitelist(interaction.guild.id, self.target.id)
        embed = build_whitelist_embed(
            self.bot,
            interaction.guild,
            self.target,
            interaction.user,
            color=SUCCESS_COLOR if removed else WARNING_COLOR,
            notice=(
                f"{EMOJI_SUCCESS} Successfully removed {self.target.mention} from every whitelist category."
                if removed else f"{EMOJI_WARNING} {self.target.mention} was not whitelisted."
            ),
        )
        await interaction.response.edit_message(embed=embed, view=self)


class AntinukeCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _require_manager(self, ctx: commands.Context) -> bool:
        if ctx.guild and _is_manager(ctx.guild, ctx.author.id):
            return True
        await ctx.send(embed=_error("Only the server owner or a configured extra owner can use this command."))
        return False

    @commands.hybrid_group(
        name="antinuke",
        aliases=["anti", "security", "protection"],
        invoke_without_command=True,
        help="Configure Oxelate AntiNuke.",
    )
    @commands.guild_only()
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def antinuke(self, ctx: commands.Context) -> None:
        if not await self._require_manager(ctx):
            return
        prefix = ctx.prefix or "."
        embed = discord.Embed(
            title=f"{EMOJI_INFO} Oxelate AntiNuke Commands",
            description=(
                f"`{prefix}antinuke enable` — enable every safeguard\n"
                f"`{prefix}antinuke disable` — temporarily pause protection\n"
                f"`{prefix}antinuke show` — open the live dashboard\n"
                f"`{prefix}antinuke wl add @user` — open whitelist categories\n"
                f"`{prefix}antinuke wl remove @user` — remove from all categories\n"
                f"`{prefix}antinuke punishment set` — select Ban, Kick or Strip\n"
                f"`{prefix}antinuke logs` — show the private incident channel"
            ),
            color=WARNING_COLOR,
        )
        embed.set_footer(text="Individual module toggles were removed; enable activates every supported guard.")
        await ctx.send(embed=embed)

    @antinuke.command(name="enable", aliases=["on"])
    @commands.guild_only()
    @commands.cooldown(1, 10, commands.BucketType.guild)
    async def antinuke_enable(self, ctx: commands.Context) -> None:
        if not await self._require_manager(ctx):
            return
        assert ctx.guild is not None
        current_settings = get_settings(ctx.guild.id)
        if is_enabled(ctx.guild.id) and current_settings.get("setup_complete"):
            embed = build_dashboard(self.bot, ctx.guild)
            embed.description = f"{EMOJI_WARNING} **AntiNuke is already enabled for this server.**\n\n{embed.description}"
            embed.color = WARNING_COLOR
            await ctx.send(embed=embed)
            return
        engine = _engine(self.bot)
        if engine is None:
            await ctx.send(embed=_error("The security engine did not load. Check startup logs before enabling AntiNuke."))
            return

        lines: list[str] = []
        embed = discord.Embed(
            title="Oxelate Security Setup",
            description=f"{EMOJI_INFO} Preparing the server security profile...",
            color=WARNING_COLOR,
        )
        message = await ctx.send(embed=embed)

        async def complete(text: str) -> None:
            lines.append(f"{EMOJI_SUCCESS} {text}")
            embed.description = "\n".join(lines)
            await message.edit(embed=embed)
            await asyncio.sleep(0.45)

        try:
            get_settings(ctx.guild.id)
            await complete("Loaded the persistent AntiNuke policy")

            missing, hierarchy_warnings = engine.permission_report(ctx.guild)
            if missing:
                lines.append(f"{EMOJI_ERROR} Missing: **{', '.join(missing)}**")
                embed.description = "\n".join(lines)
                embed.color = ERROR_COLOR
                embed.set_footer(text="AntiNuke was not enabled. Restore permissions and run the command again.")
                await message.edit(embed=embed)
                await engine._notify_permission_loss(ctx.guild, missing, None)
                return
            await complete("Verified Discord permissions and audit access")

            if hierarchy_warnings:
                lines.append(f"{EMOJI_WARNING} Role hierarchy has {len(hierarchy_warnings)} warning(s); protection will report blocked actions")
                embed.description = "\n".join(lines)
                await message.edit(embed=embed)
                await asyncio.sleep(0.45)
            else:
                await complete("Confirmed the Oxelate role hierarchy")

            await engine.ensure_log_channel(ctx.guild)
            await complete("Prepared the private AntiNuke incident channel")
            await complete("Connected audit attribution and recovery controls")
            await complete("Activated authorization and permission safeguards")

            set_enabled(ctx.guild.id, True, ctx.author.id)
            await complete("Saved and launched every supported defense module")
        except (discord.Forbidden, discord.HTTPException) as error:
            set_enabled(ctx.guild.id, False, ctx.author.id)
            lines.append(f"{EMOJI_ERROR} Discord rejected setup: **{type(error).__name__}**")
            embed.description = "\n".join(lines)
            embed.color = ERROR_COLOR
            embed.set_footer(text="No partial AntiNuke activation was kept.")
            await message.edit(embed=embed)
            return
        except Exception as error:
            set_enabled(ctx.guild.id, False, ctx.author.id)
            lines.append(f"{EMOJI_ERROR} Setup stopped safely: **{type(error).__name__}**")
            embed.description = "\n".join(lines)
            embed.color = ERROR_COLOR
            embed.set_footer(text="Check the host console for the detailed error. No partial activation was kept.")
            await message.edit(embed=embed)
            print(f"[AntiNuke Setup Error] {type(error).__name__}: {error}")
            return

        await message.edit(embed=build_dashboard(self.bot, ctx.guild))

    @antinuke.command(name="disable", aliases=["off"])
    @commands.guild_only()
    async def antinuke_disable(self, ctx: commands.Context) -> None:
        if not await self._require_manager(ctx):
            return
        assert ctx.guild is not None
        if not is_enabled(ctx.guild.id):
            await ctx.send(embed=_warning("AntiNuke is already disabled. Saved settings are unchanged."))
            return
        await ctx.send(
            embed=_warning(
                "This pauses enforcement but preserves whitelists, punishment, incidents and the logs channel.",
                title="Temporarily disable AntiNuke?",
            ),
            view=DisableView(ctx.guild.id, ctx.author.id),
        )

    @antinuke.command(name="show", aliases=["config", "status"])
    @commands.guild_only()
    async def antinuke_show(self, ctx: commands.Context) -> None:
        if not await self._require_manager(ctx):
            return
        assert ctx.guild is not None
        await ctx.send(embed=build_dashboard(self.bot, ctx.guild))

    @antinuke.command(name="logs", aliases=["logging"])
    @commands.guild_only()
    async def antinuke_logs(self, ctx: commands.Context) -> None:
        if not await self._require_manager(ctx):
            return
        assert ctx.guild is not None
        channel_id = get_settings(ctx.guild.id).get("log_channel_id")
        channel = ctx.guild.get_channel(channel_id) if channel_id else None
        if channel is None and is_enabled(ctx.guild.id):
            engine = _engine(self.bot)
            if engine:
                try:
                    channel = await engine.ensure_log_channel(ctx.guild)
                except (discord.Forbidden, discord.HTTPException):
                    await ctx.send(embed=_error("The private AntiNuke log channel could not be created."))
                    return
        if channel:
            await ctx.send(embed=_success(f"Security incidents for this server are reported in {channel.mention}."))
        else:
            await ctx.send(embed=_warning("Enable AntiNuke to create its private incident channel."))

    @antinuke.group(name="whitelist", aliases=["wl"], invoke_without_command=True)
    @commands.guild_only()
    async def whitelist(self, ctx: commands.Context) -> None:
        if not await self._require_manager(ctx):
            return
        prefix = ctx.prefix or "."
        await ctx.send(
            embed=discord.Embed(
                title=f"{EMOJI_INFO} AntiNuke Whitelist",
                description=(
                    f"`{prefix}antinuke wl add @user` — choose authorized categories\n"
                    f"`{prefix}antinuke wl remove @user` — remove every category\n"
                    f"`{prefix}antinuke wl info @user` — view one target\n"
                    f"`{prefix}antinuke wl show` — list authorized targets\n"
                    f"`{prefix}antinuke wl reset` — clear normal whitelist records"
                ),
                color=WARNING_COLOR,
            )
        )

    @whitelist.command(name="add")
    @commands.guild_only()
    async def whitelist_add(self, ctx: commands.Context, target: discord.Member) -> None:
        if not await self._require_manager(ctx):
            return
        assert ctx.guild is not None
        if not is_enabled(ctx.guild.id):
            await ctx.send(embed=_error("Enable AntiNuke before configuring its whitelist."))
            return
        view = WhitelistView(self.bot, ctx.guild.id, ctx.author.id, target)
        await ctx.send(
            embed=build_whitelist_embed(self.bot, ctx.guild, target, ctx.author),
            view=view,
        )

    @whitelist.command(name="remove", aliases=["rmv", "delete", "unwl"])
    @commands.guild_only()
    async def whitelist_remove(self, ctx: commands.Context, target: discord.Member) -> None:
        if not await self._require_manager(ctx):
            return
        assert ctx.guild is not None
        removed = remove_whitelist(ctx.guild.id, target.id)
        if removed:
            await ctx.send(embed=_success(f"Successfully removed {target.mention} from every whitelist category."))
        else:
            await ctx.send(embed=_warning(f"{target.mention} is not present in the AntiNuke whitelist."))

    @whitelist.command(name="info")
    @commands.guild_only()
    async def whitelist_info(self, ctx: commands.Context, target: discord.Member) -> None:
        if not await self._require_manager(ctx):
            return
        assert ctx.guild is not None
        await ctx.send(embed=build_whitelist_embed(self.bot, ctx.guild, target, ctx.author))

    @whitelist.command(name="show", aliases=["list"])
    @commands.guild_only()
    async def whitelist_show(self, ctx: commands.Context) -> None:
        if not await self._require_manager(ctx):
            return
        assert ctx.guild is not None
        records = list_whitelist(ctx.guild.id)
        extra_owners = getConfig(ctx.guild.id).get("owners", [])
        lines = [f"{EMOJI_ENABLED} <@{owner}> — `Extra owner / every safeguard`" for owner in extra_owners]
        for record in records[:35]:
            categories = str(record.get("categories") or "").split(",")
            scope = "All safeguards" if "all" in categories else f"{len(categories)} categories"
            lines.append(f"{EMOJI_ENABLED} <@{record['target_id']}> — `{scope}`")
        if not lines:
            lines.append(f"{EMOJI_WARNING} No category whitelist records are configured.")
        if len(records) > 35:
            lines.append(f"\n…and {len(records) - 35} more target(s).")
        embed = discord.Embed(
            title=f"Oxelate Whitelist • {ctx.guild.name}",
            description="\n".join(lines)[:4000],
            color=SUCCESS_COLOR if records or extra_owners else WARNING_COLOR,
        )
        embed.set_footer(text="Server owners and Oxelate extra owners are authorized for every safeguard.")
        await ctx.send(embed=embed)

    @whitelist.command(name="reset", aliases=["clear"])
    @commands.guild_only()
    async def whitelist_reset(self, ctx: commands.Context) -> None:
        if not await self._require_manager(ctx):
            return
        assert ctx.guild is not None
        count = clear_whitelist(ctx.guild.id)
        await ctx.send(
            embed=_success(f"Cleared {count} normal whitelist entr{'y' if count == 1 else 'ies'}. Extra owners were not changed.")
            if count else _warning("The normal whitelist is already empty.")
        )

    @antinuke.group(name="punishment", invoke_without_command=True)
    @commands.guild_only()
    async def punishment(self, ctx: commands.Context) -> None:
        if not await self._require_manager(ctx):
            return
        assert ctx.guild is not None
        current = get_settings(ctx.guild.id).get("punishment", "Ban")
        await ctx.send(embed=_warning(f"Current punishment: **{current}**. Use `{ctx.prefix}antinuke punishment set` to change it."))

    @punishment.command(name="set")
    @commands.guild_only()
    async def punishment_set(self, ctx: commands.Context) -> None:
        if not await self._require_manager(ctx):
            return
        assert ctx.guild is not None
        embed = discord.Embed(
            title="Select the AntiNuke Punishment",
            description=(
                "**Ban** — remove and ban the executor\n"
                "**Kick** — remove the executor without a ban\n"
                "**Strip** — remove manageable dangerous roles\n\n"
                f"{EMOJI_WARNING} Punishment applies only to unauthorized executors."
            ),
            color=WARNING_COLOR,
        )
        await ctx.send(embed=embed, view=PunishmentView(ctx.guild.id, ctx.author.id))

    @punishment.command(name="show")
    @commands.guild_only()
    async def punishment_show(self, ctx: commands.Context) -> None:
        if not await self._require_manager(ctx):
            return
        assert ctx.guild is not None
        current = get_settings(ctx.guild.id).get("punishment", "Ban")
        await ctx.send(embed=_success(f"Current AntiNuke punishment is **{current}**."))

    @commands.hybrid_group(name="extraowner", aliases=["own"], invoke_without_command=True)
    @commands.guild_only()
    async def extraowner(self, ctx: commands.Context) -> None:
        if ctx.guild is None or not _is_manager(ctx.guild, ctx.author.id):
            await ctx.send(embed=_error("Only the server owner or an extra owner can view this group."))
            return
        await ctx.send(
            embed=_warning(
                f"Use `{ctx.prefix}extraowner add @user`, `{ctx.prefix}extraowner remove @user`, or `{ctx.prefix}extraowner show`. "
                "Only the actual server owner can add or remove extra owners."
            )
        )

    @extraowner.command(name="add")
    @commands.guild_only()
    async def extraowner_add(self, ctx: commands.Context, target: discord.Member) -> None:
        assert ctx.guild is not None
        if ctx.author.id != ctx.guild.owner_id:
            await ctx.send(embed=_error("Only the actual server owner can add an extra owner."))
            return
        data = getConfig(ctx.guild.id)
        owners = [str(value) for value in data.get("owners", [])]
        if str(target.id) in owners:
            await ctx.send(embed=_warning(f"{target.mention} is already an extra owner."))
            return
        maximum = 5 if await is_premium_guild(ctx.guild.id) else 3
        if len(owners) >= maximum:
            await ctx.send(embed=_error(f"This server has reached its extra-owner limit of {maximum}."))
            return
        owners.append(str(target.id))
        data["owners"] = owners
        updateConfig(ctx.guild.id, data)
        channel_id = get_settings(ctx.guild.id).get("log_channel_id")
        channel = ctx.guild.get_channel(channel_id) if channel_id else None
        if isinstance(channel, discord.TextChannel):
            try:
                await channel.set_permissions(
                    target,
                    view_channel=True,
                    read_message_history=True,
                    reason="Oxelate AntiNuke: extra owner log access",
                )
            except (discord.Forbidden, discord.HTTPException):
                pass
        await ctx.send(embed=_success(f"Added {target.mention} as an extra owner with authorization for every AntiNuke safeguard."))

    @extraowner.command(name="remove")
    @commands.guild_only()
    async def extraowner_remove(self, ctx: commands.Context, target: discord.Member) -> None:
        assert ctx.guild is not None
        if ctx.author.id != ctx.guild.owner_id:
            await ctx.send(embed=_error("Only the actual server owner can remove an extra owner."))
            return
        data = getConfig(ctx.guild.id)
        owners = [str(value) for value in data.get("owners", [])]
        if str(target.id) not in owners:
            await ctx.send(embed=_warning(f"{target.mention} is not an extra owner."))
            return
        owners.remove(str(target.id))
        data["owners"] = owners
        updateConfig(ctx.guild.id, data)
        channel_id = get_settings(ctx.guild.id).get("log_channel_id")
        channel = ctx.guild.get_channel(channel_id) if channel_id else None
        if isinstance(channel, discord.TextChannel):
            try:
                await channel.set_permissions(
                    target,
                    overwrite=None,
                    reason="Oxelate AntiNuke: removed extra owner log access",
                )
            except (discord.Forbidden, discord.HTTPException):
                pass
        await ctx.send(embed=_success(f"Removed {target.mention} from extra owners."))

    @extraowner.command(name="show", aliases=["list"])
    @commands.guild_only()
    async def extraowner_show(self, ctx: commands.Context) -> None:
        assert ctx.guild is not None
        if not _is_manager(ctx.guild, ctx.author.id):
            await ctx.send(embed=_error("Only the server owner or an extra owner can view this list."))
            return
        owners = getConfig(ctx.guild.id).get("owners", [])
        if not owners:
            await ctx.send(embed=_warning("No extra owners are configured for this server."))
            return
        lines = "\n".join(f"{EMOJI_ENABLED} <@{owner}> (`{owner}`)" for owner in owners)
        await ctx.send(embed=discord.Embed(title=f"Extra Owners • {ctx.guild.name}", description=lines, color=SUCCESS_COLOR))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AntinukeCommands(bot))
