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

"""Central Oxelate identity and deployment configuration."""

from __future__ import annotations

import json
import os
from pathlib import Path


CONFIG_PATH = Path(__file__).resolve().parent.parent / "info.json"

with CONFIG_PATH.open("r", encoding="utf-8") as config_file:
    config_data = json.load(config_file)


def _integer(name: str, default: int = 0) -> int:
    value = config_data.get(name, default)
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _integer_list(name: str) -> list[int]:
    values = config_data.get(name, [])
    if not isinstance(values, list):
        return []
    result = []
    for value in values:
        try:
            result.append(int(value))
        except (TypeError, ValueError):
            continue
    return result


TOKEN = os.getenv("TOKEN", str(config_data.get("TOKEN", ""))).strip()
OWNER_IDS = _integer_list("OWNER_IDS")
No_Prefix = _integer_list("np")

BotName = str(config_data.get("BotName", "Oxelate"))
DEVELOPER_NAME = str(config_data.get("developerName", "Aisenzo"))
DEVELOPER_ID = _integer("developerID", 1511829776262893575)
APPLICATION_ID = _integer("applicationID", 1366032618788880467)
HEADQUARTERS_GUILD_ID = _integer("serverID", 1262684177786994768)
NOPREFIX_ROLE_ID = _integer("noPrefixRoleID", 1514849048069406800)
PREMIUM_ROLE_ID = _integer("premiumRoleID", 1528302185136521246)
BOT_LOG_CHANNEL_ID = _integer("logChannelID", 1514849480409612398)

serverLink = str(config_data.get("serverLink", "https://discord.gg/oxelate"))
WEBSITE_URL = str(config_data.get("websiteURL", "https://oxelate.vercel.app"))
INVITE_URL = str(
    config_data.get(
        "inviteURL",
        f"https://discord.com/oauth2/authorize?client_id={APPLICATION_ID}"
        "&permissions=8&integration_type=0&scope=bot+applications.commands",
    )
)
STATUS_TEXT = str(config_data.get("statusText", ".help | Oxelate Security"))

whCL = os.getenv(
    "COMMANDS_WEBHOOK_URL", str(config_data.get("wh_cl", ""))
).strip()
whBL = os.getenv(
    "BLACKLIST_WEBHOOK_URL", str(config_data.get("wh_bl", ""))
).strip()

# Backwards-compatible aliases used by older modules.
NAME = BotName
server = serverLink
statusText = STATUS_TEXT
ch = f"https://discord.com/channels/{HEADQUARTERS_GUILD_ID}/{BOT_LOG_CHANNEL_ID}"
