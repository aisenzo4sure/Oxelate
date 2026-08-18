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

"""Private-to-website statistics companion for the Oxelate bot.

This server exposes aggregate values only. It never returns guild names, IDs,
member IDs, channels, messages, configuration or credentials.
"""

from __future__ import annotations

import hmac
import os
import time
from collections import defaultdict, deque
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from aiohttp import web

if TYPE_CHECKING:
    from discord.ext.commands import Bot


STARTED_AT = time.monotonic()
REQUESTS_PER_MINUTE = 30
_requests: dict[str, deque[float]] = defaultdict(deque)


def _authorized(request: web.Request) -> bool:
    expected = os.getenv("BOT_STATS_API_KEY", "").strip()
    supplied = request.headers.get("X-Oxelate-Stats-Key", "")
    return bool(expected) and hmac.compare_digest(expected, supplied)


@web.middleware
async def security_middleware(request: web.Request, handler):
    forwarded = request.headers.get("X-Forwarded-For", "")
    remote = forwarded.split(",", 1)[0].strip() or request.remote or "unknown"
    now = time.monotonic()
    window = _requests[remote]
    while window and now - window[0] > 60:
        window.popleft()
    if len(window) >= REQUESTS_PER_MINUTE:
        return web.json_response({"error": "rate_limited"}, status=429)
    window.append(now)

    response = await handler(request)
    response.headers["Cache-Control"] = "private, max-age=30"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


async def health(_request: web.Request) -> web.Response:
    return web.json_response({"service": "oxelate-public-stats", "healthy": True})


async def public_stats(request: web.Request) -> web.Response:
    if not _authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)

    bot: Bot = request.app["bot"]
    maintenance = os.getenv("MAINTENANCE_MODE", "false").lower() == "true"
    guilds = list(bot.guilds)
    members = sum((guild.member_count or 0) for guild in guilds)

    return web.json_response(
        {
            "status": "maintenance" if maintenance else "online",
            "guilds": len(guilds),
            "members": members,
            "uptimeSeconds": max(0, int(time.monotonic() - STARTED_AT)),
            "updatedAt": datetime.now(UTC).isoformat(),
        }
    )


async def start_public_stats_api(bot: "Bot") -> web.AppRunner:
    """Start the companion in the bot's existing asyncio event loop."""
    app = web.Application(middlewares=[security_middleware])
    app["bot"] = bot
    app.router.add_get("/health", health)
    app.router.add_get("/api/public/stats", public_stats)

    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    port = int(os.getenv("PUBLIC_STATS_PORT", os.getenv("PORT", "8080")))
    site = web.TCPSite(runner, host="0.0.0.0", port=port)
    await site.start()
    print(f"Oxelate public statistics companion listening on port {port}.")
    return runner
