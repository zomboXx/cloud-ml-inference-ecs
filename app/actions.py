"""Apply moderation decisions only within an explicitly configured delete scope."""
from dataclasses import dataclass

import discord

from app.gateway import Decision, Message


@dataclass(frozen=True)
class ActionSettings:
    mode: str = "observe"
    delete_channels: frozenset[int] = frozenset()

    def __post_init__(self):
        if self.mode not in {"observe", "delete"}:
            raise ValueError("Moderation mode must be observe or delete")
        if any(type(value) is not int or value <= 0 for value in self.delete_channels):
            raise ValueError("Configure positive delete channel IDs")
        if self.mode == "delete" and not self.delete_channels:
            raise ValueError("Delete mode requires an explicit channel allowlist")


@dataclass(frozen=True)
class ActionResult:
    outcome: str
    reason: str

    def event(self, message: Message, mode: str):
        return {"event": "moderation_action", "mode": mode,
                "message_id": message.message_id, "guild_id": message.guild_id,
                "channel_id": message.channel_id,
                "outcome": self.outcome, "reason": self.reason}


def deletion_blocker(message: Message, decision: Decision, guild_ids, settings: ActionSettings):
    """Return a static reason when deletion is not permitted, else None."""
    if settings.mode != "delete":
        return "observe_mode"
    if message.guild_id not in guild_ids:
        return "guild_not_allowed"
    if message.channel_id not in settings.delete_channels:
        return "delete_channel_disabled"
    if message.is_self or message.is_webhook:
        return "self_or_webhook"
    if decision.status != "flagged":
        return "not_flagged"
    if decision.truncated:
        return "truncated"
    if decision.reason not in {"toxicity", "spam_duplicate", "spam_frequency"}:
        return "unsupported_reason"
    return None


async def apply_action(target, message: Message, decision: Decision, guild_ids, settings: ActionSettings):
    blocker = deletion_blocker(message, decision, guild_ids, settings)
    if blocker:
        return ActionResult("observed" if blocker == "observe_mode" else "skipped", blocker)
    member = target.guild.me
    if member is None:
        return ActionResult("skipped", "permissions_unknown")
    if not target.channel.permissions_for(member).manage_messages:
        return ActionResult("skipped", "manage_messages_missing")
    try:
        await target.delete()
    except discord.NotFound:
        return ActionResult("already_absent", "message_not_found")
    except discord.Forbidden:
        return ActionResult("failed", "discord_forbidden")
    except discord.HTTPException:
        return ActionResult("failed", "discord_http_error")
    except OSError:
        return ActionResult("failed", "discord_unavailable")
    return ActionResult("deleted", decision.reason)
