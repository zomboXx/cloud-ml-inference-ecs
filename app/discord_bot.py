"""Observe by default; optionally delete flagged messages in allowlisted channels."""
import argparse
from dataclasses import dataclass, field
import json
import logging
import os
from pathlib import Path

import discord
import httpx

from app.actions import ActionSettings, apply_action
from app.gateway import GatewaySettings, InferenceClient, InferenceUnavailable, Message, ModerationGateway

DEFAULT_CONFIG = Path.home() / ".config" / "cloud-ml-inference-ecs" / "discord.json"
logger = logging.getLogger("moderation.gateway")


@dataclass(frozen=True)
class RuntimeConfig:
    settings: GatewaySettings
    token: str = field(repr=False)
    actions: ActionSettings = field(default_factory=ActionSettings)


def load_config(path=DEFAULT_CONFIG):
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            raise ValueError("Cannot read the local Discord configuration") from None
        if not isinstance(data, dict):
            raise ValueError("Discord configuration must be a JSON object")
    aliases = {"token": "DISCORD_BOT_TOKEN", "guild_ids": "DISCORD_GUILD_IDS",
               "toxicity_channels": "TOXICITY_CHANNEL_IDS", "api_url": "INFERENCE_API_URL",
               "threshold": "TOXICITY_THRESHOLD", "mode": "MODERATION_MODE",
               "delete_channels": "DELETE_CHANNEL_IDS"}
    for key, environment in aliases.items():
        if environment in os.environ:
            data[key] = os.environ[environment]
    token = data.get("token", "")
    if not isinstance(token, str) or not token.strip():
        raise ValueError("Configure a Discord bot token locally")
    try:
        def ids(value):
            if value == "":
                return frozenset()
            return frozenset(int(item) for item in value.split(",")) if isinstance(value, str) else frozenset(value)
        settings = GatewaySettings(guild_ids=ids(data.get("guild_ids", [])),
                                   toxicity_channels=ids(data.get("toxicity_channels", [])),
                                   api_url=data.get("api_url", "http://127.0.0.1:8000"),
                                   threshold=float(data.get("threshold", 0.9)))
        actions = ActionSettings(mode=data.get("mode", "observe"),
                                 delete_channels=ids(data.get("delete_channels", [])))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Check IDs, API URL, threshold, mode and delete channel allowlist in the local configuration") from None
    return RuntimeConfig(settings, token.strip(), actions)


class ModerationBot(discord.Client):
    def __init__(self, settings, actions=None):
        intents = discord.Intents.none()
        intents.guilds = True
        intents.guild_messages = True
        intents.message_content = True
        super().__init__(intents=intents, max_messages=None)
        self.settings = settings
        self.action_settings = actions or ActionSettings()
        self.http_client = None
        self.engine = None

    async def setup_hook(self):
        self.http_client = httpx.AsyncClient(follow_redirects=False)
        inference = InferenceClient(self.settings, self.http_client)
        try:
            await inference.ready()
        except InferenceUnavailable:
            await self.http_client.aclose()
            raise
        self.engine = ModerationGateway(self.settings, inference)

    async def on_ready(self):
        logger.info(json.dumps({"event": "gateway_ready", "mode": self.action_settings.mode,
                                "allowed_guilds": len(self.settings.guild_ids),
                                "toxicity_channels": len(self.settings.toxicity_channels),
                                "delete_channels": len(self.action_settings.delete_channels)}))

    async def on_message(self, message):
        incoming = Message(guild_id=message.guild.id if message.guild else None,
                           channel_id=message.channel.id, author_id=message.author.id,
                           message_id=message.id, content=message.content,
                           is_self=bool(self.user and message.author.id == self.user.id),
                           is_webhook=message.webhook_id is not None)
        decision = await self.engine.handle(incoming)
        logger.info(json.dumps(decision.event(incoming, self.action_settings.mode), separators=(",", ":")))
        if decision.status == "flagged":
            result = await apply_action(message, incoming, decision, self.settings.guild_ids, self.action_settings)
            logger.info(json.dumps(result.event(incoming, self.action_settings.mode), separators=(",", ":")))

    async def on_error(self, event_method, *args, **kwargs):
        # The default handler logs traceback details; avoid capturing user payloads.
        logger.error(json.dumps({"event": "gateway_handler_error", "handler": event_method}))

    async def close(self):
        try:
            await super().close()
        finally:
            if self.http_client is not None:
                await self.http_client.aclose()


def main():
    parser = argparse.ArgumentParser(description="Discord gateway; observe by default, optional scoped deletion")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG,
                        help="Private local JSON file; default is outside the repository")
    args = parser.parse_args()
    try:
        config = load_config(args.config)
    except ValueError as error:
        parser.exit(2, str(error) + "\n")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    # Log only gateway events; no HTTP debug logging or Discord message payloads.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("discord").setLevel(logging.WARNING)
    bot = ModerationBot(config.settings, config.actions)
    try:
        bot.run(config.token, log_handler=None)
    except InferenceUnavailable as error:
        logger.error("Gateway startup failed: %s", error)
        raise SystemExit(1) from None
    except discord.LoginFailure:
        logger.error("Discord login failed; check the local bot token")
        raise SystemExit(1) from None
    except discord.PrivilegedIntentsRequired:
        logger.error("Enable Message Content Intent in the Discord Developer Portal")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
