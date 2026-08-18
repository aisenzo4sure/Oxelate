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

from utils import getConfig  
import discord
from discord.ext import commands
from utils.Tools import get_ignore_data
import aiosqlite
import wavelink
import datetime
import platform
import sys
import logging
from core import Oxelate
from utils.config import (
    DEVELOPER_ID,
    DEVELOPER_NAME,
    HEADQUARTERS_GUILD_ID,
    INVITE_URL,
    WEBSITE_URL,
    serverLink,
)
import psutil
import asyncio

start_time = datetime.datetime.now()

def get_uptime():
    now = datetime.datetime.now()
    uptime = now - start_time
    days, seconds = uptime.days, uptime.seconds
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    seconds = seconds % 60
    return f"{days} day, {hours}:{minutes}:{seconds}"

logging.basicConfig(
    level=logging.INFO,
    format="\x1b[38;5;197m[\x1b[0m%(asctime)s\x1b[38;5;197m]\x1b[0m -> \x1b[38;5;197m%(message)s\x1b[0m",
    datefmt="%H:%M:%S",
)

block_db = None

async def initialize_block_db():
    """Initialize the block.db connection."""
    global block_db
    if block_db is None:
        block_db = await aiosqlite.connect('database/block.db')
        await block_db.execute("PRAGMA journal_mode=WAL")  # Enable WAL mode for better concurrency
        await block_db.commit()

async def close_block_db():
    """Close the block.db connection."""
    global block_db
    if block_db:
        await block_db.close()
        block_db = None

class MenuView(discord.ui.View):
    def __init__(self, author, bot):
        super().__init__(timeout=30)
        self.author = author
        self.client = bot
        self.value = None
        
    @discord.ui.button(label="System Info", style=discord.ButtonStyle.success)
    async def system_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        
        try:
            if interaction.user.id != self.author.id:
                embed = discord.Embed()
                embed.description = f"<:MekoExclamation:1449445917500510229> I'm sorry, **{interaction.user.name}**, you cannot access this button.\n<:MekoArrowRight:1449445989436887090> Please ping the bot first then you can access this button"
                await interaction.response.send_message(embed=embed, ephemeral=True)
                return
            
            ram_info = psutil.virtual_memory()
            total_ram_gb = ram_info.total / (1024 ** 3)
            used_ram_gb = ram_info.used / (1024 ** 3)
            disk_info = psutil.disk_usage('/')
            uptime = get_uptime()
            total_users = sum(guild.member_count for guild in self.client.guilds)
            total_guilds = len(self.client.guilds)
            cpu_percent = psutil.cpu_percent(interval=None)
            python_version = sys.version.split()[0]
            cpu_total_cores = psutil.cpu_count(logical=True)
            latency = self.client.latency * 1000
            using_storage_gb = disk_info.used / (1024 ** 3)
            total_storage_gb = disk_info.total / (1024 ** 3)
            os_name = platform.system()
            disk_usage = psutil.disk_usage('/')
            
            
            embed = discord.Embed(colour=0x2b2d31, description=f"**<:1181899559853621419:1449446128733913331> Uptime: {uptime}**\n**<:ExoticUser:1449446145146486845> Users: {total_users}**\n**<:ExoticGuild:1449446159490748426> Guilds: {total_guilds}**\n**<:MekoApplication:1449446166269001882> Shards: {interaction.guild.shard_id+1}/{len(self.client.shards.items())}**\n**<:ExoticPing:1449446173659234415> Latency: {latency:.3f}ms**\n**<:ExoticCPU:1449446180688756787> Total Load: {cpu_percent}%**\n**<:MekoUtility:1449446187362160650> Storage: {using_storage_gb:.2f} GB / {total_storage_gb:.2f} GB ({disk_usage.percent}%)**\n<:ExoticRam:1449446194500599858> **Ram Info: {used_ram_gb:.2f} GB / {total_ram_gb:.2f} GB**\n**<:ExoticPython:1449446201362481354> Python: {python_version}**\n**<:ExoticCores:1449446209348571208> Cores: {cpu_total_cores}**\n**<:wl_dark:1449446216781009006> Music Wrapper: Lavalink.Py**\n**<:ExoticOS:1449446225001578710> OS: {os_name}**")
            embed.set_author(name="Some Informations About Me", icon_url=interaction.user.display_avatar.url)
            embed.set_footer(text="Thanks for choosing Oxelate", icon_url=interaction.user.display_avatar.url)
            await interaction.response.edit_message(embed=embed, view=self)
        except Exception as e:
            print(f"An error occurred: {e}")
            raise

    @discord.ui.button(label="Developer Info", style=discord.ButtonStyle.success)
    async def developer_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            if interaction.user.id != self.author.id:
                embed = discord.Embed()
                embed.description = f"<:MekoExclamation:1449445917500510229> I'm sorry, **{interaction.user.name}**, you cannot access this button.\n<:MekoArrowRight:1449445989436887090> Please ping the bot first then you can access this button"
                await interaction.response.send_message(embed=embed, ephemeral=True)
                return
            
            headquarters = self.client.get_guild(HEADQUARTERS_GUILD_ID)
            developer = headquarters.get_member(DEVELOPER_ID) if headquarters else None
            status_emojis = {
                discord.Status.online: "<:online:1449451100691496991>",
                discord.Status.idle: "<:idle:1449451113660284969>",
                discord.Status.dnd: "<:dnd:1449451120987734228>",
                discord.Status.offline: "<:offline:1449451107049799784>",
            }

            developer_activity = (
                developer.activities[0].name
                if developer and developer.activities
                else "No public activity"
            )
            developer_status = (
                f"{status_emojis.get(developer.status, '⚪')} {developer.status}"
                if developer
                else "<:offline:1449451107049799784> Offline"
            )
            embed = discord.Embed(
                colour=0x2b2d31,
                description=(
                    "<:MekoDeveloper:1449451029358710896> **Owner & Developer**\n"
                    f"[`{DEVELOPER_NAME}`](https://discord.com/users/{DEVELOPER_ID})\n"
                    f"**<:icon_status:1449451424709611712> Status:** {developer_status}\n"
                    f"**<:MekoActivity:1449451431751979058> Activity:** {developer_activity}"
                ),
            )
            embed.set_author(name="Oxelate Developer", icon_url=self.client.user.display_avatar.url)
            embed.set_footer(text="Thanks for choosing Oxelate", icon_url=interaction.user.display_avatar.url)
            await interaction.response.edit_message(embed=embed, view=self)
        except Exception as e:
            print(f"An error occurred: {e}")
            raise

    @discord.ui.button(label="Useful Links", style=discord.ButtonStyle.success)
    async def links_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            if interaction.user.id != self.author.id:
                embed = discord.Embed()
                embed.description = f"<:MekoExclamation:1449445917500510229> I'm sorry, **{interaction.user.name}**, you cannot access this button.\n<:MekoArrowRight:1449445989436887090> Please ping the bot first then you can access this button"
                await interaction.response.send_message(embed=embed, ephemeral=True)
                return
            
            embed = discord.Embed(colour=0x2b2d31)
            embed.description=(
                f"<:Team:1449451439100399878> [**Oxelate Headquarters**]({serverLink})\n"
                "Join our community for support and updates.\n\n"
                f"<:MekoInvite:1449451444754190380> [**Invite Oxelate**]({INVITE_URL})\n"
                "Add Oxelate to your server.\n\n"
                f"<:MekoTopgg:1449446097071116440> [**Oxelate Website**]({WEBSITE_URL})\n"
                "Open the official website for bot information."
            )
            embed.set_author(name="Some Useful Links", icon_url=interaction.user.display_avatar.url)
            embed.set_footer(text="Oxelate Information", icon_url=interaction.user.display_avatar.url)
            await interaction.response.edit_message(embed=embed, view=self)
        except Exception as e:
            print(f"An error occurred: {e}")
            raise
           
    @discord.ui.button(emoji="<:MekoHome:1449451451771523284>", style=discord.ButtonStyle.danger)
    async def home_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            
            if interaction.user.id != self.author.id:
                embed = discord.Embed()
                embed.description = f"<:MekoExclamation:1449445917500510229> I'm sorry, **{interaction.user.name}**, you cannot access this button.\n<:MekoArrowRight:1449445989436887090> Please ping the bot first then you can access this button"
                await interaction.response.send_message(embed=embed, ephemeral=True)
                return
            
            guild_id = interaction.guild.id
            data = await getConfig(guild_id) 
            prefix = data["prefix"]
            embed = discord.Embed(colour=0x2b2d31)
            embed.description=f"<a:MekoLove:1449446084131819601> Hey {interaction.user.mention},\n<:MekoPrefix:1449451039441944717> Prefix For This Server is `{prefix}`\n\nType `{prefix}help` for more information."
            embed.set_author(name=interaction.guild.name, icon_url=interaction.guild.icon.url if interaction.guild.icon else None)
            embed.set_thumbnail(url=interaction.user.display_avatar.url)
            await interaction.response.edit_message(embed=embed, view=self)
        except Exception as e:
            print(f"An error occurred: {e}")
            raise

class antipinginv(commands.Cog):
    def __init__(self, client: Oxelate):
        self.bot = client
        self.spam_control = commands.CooldownMapping.from_cooldown(10, 12.0, commands.BucketType.user)

    async def cog_unload(self):
        await close_block_db()

    async def is_blacklisted(self, message):
        try:
            await initialize_block_db()  # Ensure the database connection is initialized
            async with block_db.execute("SELECT 1 FROM guild_blacklist WHERE guild_id = ?", (message.guild.id,)) as cursor:
                if await cursor.fetchone():
                    return True
                    
            async with block_db.execute("SELECT 1 FROM user_blacklist WHERE user_id = ?", (message.author.id,)) as cursor:
                if await cursor.fetchone():
                    return True

            return False
        except aiosqlite.OperationalError as e:
            if "database is locked" in str(e):
                await asyncio.sleep(1)
                return await self.is_blacklisted(message)  # Retry after a delay
            else:
                raise

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return

        if await self.is_blacklisted(message):
            return

        ignore_data = await get_ignore_data(message.guild.id)
        if str(message.author.id) in ignore_data["user"] or str(message.channel.id) in ignore_data["channel"]:
            return

        if message.reference and message.reference.resolved:
            if isinstance(message.reference.resolved, discord.Message):
                if message.reference.resolved.author.id == self.bot.user.id:
                    return

        guild_id = message.guild.id
        data = await getConfig(guild_id) 
        prefix = data["prefix"]

        if self.bot.user in message.mentions:
            if len(message.content.strip().split()) == 1:
                view = MenuView(message.author, self.bot)
                embed = discord.Embed(
                        description=(
                            f"<a:MekoLove:1449446084131819601> Hey {message.author.mention},\n"
                            f"<:MekoPrefix:1449451039441944717> Prefix For This Server is `{prefix}`\n\n"
                            f"Type `{prefix}help` for more information."
                        )
                    )
                embed.set_author(name=message.guild.name, icon_url=message.guild.icon.url if message.guild.icon else None)
                embed.set_thumbnail(url=message.author.avatar.url)
                await message.reply(embed=embed, view=view, mention_author=False)
                
async def setup(client):
    await client.add_cog(antipinginv(client))
