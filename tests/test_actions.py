import asyncio
from dataclasses import replace
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import httpx
import pytest

from app.actions import ActionSettings, apply_action
from app.gateway import Decision, GatewaySettings, InferenceClient, Message, ModerationGateway


SETTINGS = GatewaySettings(frozenset({1}), frozenset({10}), api_url="http://inference")
DELETE = ActionSettings("delete", frozenset({10}))
INCOMING = Message(1, 10, 100, 1000, "private test content")
FLAGGED = Decision("flagged", "toxicity")


def target(permission=True, member=True):
    return SimpleNamespace(
        guild=SimpleNamespace(id=1, me=object() if member else None),
        channel=SimpleNamespace(id=10, permissions_for=lambda _: SimpleNamespace(manage_messages=permission)),
        author=SimpleNamespace(id=100), id=1000, content="private test content", webhook_id=None,
        delete=AsyncMock())


@pytest.mark.parametrize("settings,incoming,decision,reason", [
    (ActionSettings(), INCOMING, FLAGGED, "observe_mode"),
    (DELETE, replace(INCOMING, guild_id=9), FLAGGED, "guild_not_allowed"),
    (DELETE, replace(INCOMING, guild_id=None), FLAGGED, "guild_not_allowed"),
    (DELETE, replace(INCOMING, channel_id=99), Decision("flagged", "spam_duplicate"), "delete_channel_disabled"),
    (DELETE, replace(INCOMING, is_self=True), FLAGGED, "self_or_webhook"),
    (DELETE, replace(INCOMING, is_webhook=True), FLAGGED, "self_or_webhook"),
    (DELETE, INCOMING, Decision("unflagged", "below_threshold"), "not_flagged"),
    (DELETE, INCOMING, Decision("review", "api_timeout"), "not_flagged"),
    (DELETE, INCOMING, Decision("flagged", "toxicity", truncated=True), "truncated"),
    (DELETE, INCOMING, Decision("flagged", "unexpected"), "unsupported_reason"),
])
def test_messages_outside_delete_policy_never_touch_discord(settings, incoming, decision, reason):
    # No Discord object is needed when a policy check excludes the action.
    result = asyncio.run(apply_action(None, incoming, decision, SETTINGS.guild_ids, settings))
    assert result.outcome in {"observed", "skipped"} and result.reason == reason


@pytest.mark.parametrize("reason,source", [("toxicity", "api"), ("toxicity", "cache"),
                                         ("spam_duplicate", "policy"), ("spam_frequency", "policy")])
def test_supported_flags_delete_only_the_current_message(reason, source):
    message = target()
    result = asyncio.run(apply_action(message, INCOMING, Decision("flagged", reason, source),
                                     SETTINGS.guild_ids, DELETE))
    message.delete.assert_awaited_once_with()
    assert result.outcome == "deleted" and result.reason == reason
    event = result.event(INCOMING, DELETE.mode)
    assert event["message_id"] == 1000 and event["mode"] == "delete"
    assert "private test content" not in json.dumps(event)
    assert "author_id" not in event


@pytest.mark.parametrize("permission,member,reason", [(False, True, "manage_messages_missing"),
                                                      (True, False, "permissions_unknown")])
def test_missing_permissions_keep_message_and_record_reason(permission, member, reason):
    message = target(permission, member)
    result = asyncio.run(apply_action(message, INCOMING, FLAGGED, SETTINGS.guild_ids, DELETE))
    message.delete.assert_not_awaited()
    assert result.outcome == "skipped" and result.reason == reason


@pytest.mark.parametrize("status,exception,outcome,reason", [
    (404, discord.NotFound, "already_absent", "message_not_found"),
    (403, discord.Forbidden, "failed", "discord_forbidden"),
    (503, discord.HTTPException, "failed", "discord_http_error"),
    (None, OSError, "failed", "discord_unavailable"),
])
def test_discord_errors_do_not_claim_success_or_leak_payload(status, exception, outcome, reason):
    message = target()
    private = "private response that must never reach logs"
    message.delete.side_effect = (exception(SimpleNamespace(status=status, reason="test"),
                                          {"message": private, "code": 0})
                                  if status else exception(private))
    result = asyncio.run(apply_action(message, INCOMING, FLAGGED, SETTINGS.guild_ids, DELETE))
    assert result.outcome == outcome and result.reason == reason
    assert private not in json.dumps(result.event(INCOMING, DELETE.mode))


@pytest.mark.parametrize("mode,channels", [("delete", frozenset()), ("invalid", frozenset({10})),
                                         ("delete", frozenset({0})), ("delete", frozenset({True}))])
def test_invalid_action_settings_are_rejected(mode, channels):
    with pytest.raises(ValueError):
        ActionSettings(mode, channels)


def test_runtime_delete_config_requires_allowlist_and_supports_environment(tmp_path, monkeypatch):
    from app.discord_bot import load_config

    for key in ("DISCORD_BOT_TOKEN", "DISCORD_GUILD_IDS", "TOXICITY_CHANNEL_IDS", "INFERENCE_API_URL",
                "TOXICITY_THRESHOLD", "MODERATION_MODE", "DELETE_CHANNEL_IDS"):
        monkeypatch.delenv(key, raising=False)
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"token": "test-only-placeholder", "guild_ids": [1], "toxicity_channels": [10]}))
    assert load_config(path).actions.mode == "observe"
    monkeypatch.setenv("MODERATION_MODE", "delete")
    with pytest.raises(ValueError):
        load_config(path)
    monkeypatch.setenv("DELETE_CHANNEL_IDS", "10")
    assert load_config(path).actions == DELETE
    assert "test-only-placeholder" not in repr(load_config(path))


def test_real_onnx_decisions_drive_adapter_actions_without_discord_network(caplog):
    from app.discord_bot import ModerationBot
    from app.main import app, lifespan

    async def scenario():
        async with lifespan(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
                bot = ModerationBot(SETTINGS, DELETE)
                bot.engine = ModerationGateway(SETTINGS, InferenceClient(SETTINGS, client))
                messages = []
                try:
                    for index, text in enumerate(["Thank you for your help.", "You are a stupid idiot.",
                                                   "Thank you for your help.", "Thank you for your help."]):
                        message = target()
                        message.id = 1000 + index
                        message.content = text
                        messages.append(message)
                        await bot.on_message(message)
                finally:
                    await bot.close()
                return messages

    with caplog.at_level("INFO", logger="moderation.gateway"):
        messages = asyncio.run(scenario())
    assert [m.delete.await_count for m in messages] == [0, 1, 0, 1]
    events = [json.loads(r.message) for r in caplog.records if r.name == "moderation.gateway"]
    actions = [e for e in events if e["event"] == "moderation_action"]
    assert [(e["message_id"], e["outcome"], e["reason"]) for e in actions] == [
        (1001, "deleted", "toxicity"), (1003, "deleted", "spam_duplicate")]
    assert all(e["mode"] == "delete" for e in events)
    assert "You are a stupid idiot." not in caplog.text
