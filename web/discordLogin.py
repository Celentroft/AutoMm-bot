"""The only file of the website that talks to Discord: https://discord.com/developers/docs/topics/oauth2"""
import asyncio
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlencode

import aiohttp
import discord

from functions.settings import NEEDED

API = "https://discord.com/api/v10"
MANAGE = discord.Permissions(manage_guild=True).value | discord.Permissions(administrator=True).value


class loginError(Exception):
    """Discord refused the login or does not answer. The message is shown to the person."""


class discordLogin:
    def __init__(self, clientId: int, secret: str, back: str) -> None:
        self.auth = aiohttp.BasicAuth(str(clientId), secret)
        self.clientId = clientId
        self.back = back

    def link(self, state: str, invite: bool = False, guild: Optional[int] = None) -> str:
        """Where to send somebody to log in. With `invite`, they add the bot to a server at the same time."""
        query: Dict[str, Any] = {
            "client_id": self.clientId, "response_type": "code", "redirect_uri": self.back, "state": state, "scope": "identify guilds"
        }
        if invite:
            query["scope"] += " bot applications.commands"
            query["permissions"] = discord.Permissions(**dict.fromkeys(NEEDED, True)).value
            if guild:
                query["guild_id"] = guild
        return f"https://discord.com/oauth2/authorize?{urlencode(query)}"

    async def _ask(self, method: str, path: str, **options: Any) -> Any:
        """One request. The tests replace this method, nothing else touches the network."""
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
            async with session.request(method, API + path, **options) as answer:
                if answer.status >= 400:
                    raise loginError("Discord refused this login. Start again.")
                return await answer.json()

    async def who(self, code: str) -> Tuple[Dict[str, Any], Optional[int]]:
        """
        Who logged in, with the servers they manage, and the server where the bot was just added.
        The access of the person is used here one time, and never kept.
        """
        try:
            access = await self._ask("POST", "/oauth2/token", auth=self.auth, data={
                "grant_type": "authorization_code", "code": code, "redirect_uri": self.back
            })
            headers = {"Authorization": f"Bearer {access['access_token']}"}
            user = await self._ask("GET", "/users/@me", headers=headers)
            guilds = await self._ask("GET", "/users/@me/guilds", headers=headers)
            servers = [
                {"id": g["id"], "name": g["name"], "icon": g["icon"]} for g in guilds if g["owner"] or int(g["permissions"]) & MANAGE
            ]
            person = {"user": int(user["id"]), "name": user["global_name"] or user["username"], "avatar": user["avatar"], "servers": servers}
            return person, int(access["guild"]["id"]) if access.get("guild") else None
        except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, TypeError, ValueError):
            raise loginError("Discord does not answer. Try again in a minute.") from None
