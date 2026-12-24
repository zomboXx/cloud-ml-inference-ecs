import asyncio
from dataclasses import replace
import json

import httpx
import pytest

from app.gateway import (Decision, GatewaySettings, InferenceClient, InferenceUnavailable,
                         LABELS, Message, ModerationGateway)
from app.policy import ModerationState, Policy


SETTINGS = GatewaySettings(frozenset({1, 2}), frozenset({10}), api_url="http://inference")


def message(text="Hello", **options):
    values = dict(guild_id=1, channel_id=10, author_id=100, message_id=1000, content=text)
    values.update(options)
    return Message(**values)


def payload(score=0.1, truncated=False, **options):
    value = {"revision": SETTINGS.revision, "model_sha256": SETTINGS.model_sha256,
             "predictions": [{"scores": {label: score for label in LABELS}, "truncated": truncated}]}
    value.update(options)
    return value


async def flow(messages, response=None, settings=SETTINGS, state=None):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=response if response is not None else payload())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        engine = ModerationGateway(settings, InferenceClient(settings, client), state)
        decisions = [await engine.handle(item) for item in messages]
    return decisions, calls


def test_scope_self_webhook_and_empty_messages_never_call_api():
    decisions, calls = asyncio.run(flow([message(guild_id=None), message(guild_id=9),
                                        message(is_self=True), message(is_webhook=True), message(" ")]))
    assert not calls
    assert [d.reason for d in decisions] == ["guild_not_allowed", "guild_not_allowed",
                                            "self_or_webhook", "self_or_webhook", "no_text"]


def test_spam_runs_in_all_channels_of_allowed_guilds():
    decisions, calls = asyncio.run(flow([message(channel_id=99)] * 3))
    assert not calls
    assert [d.reason for d in decisions] == ["toxicity_channel_disabled", "toxicity_channel_disabled", "spam_duplicate"]


def test_cache_reduces_inference_without_suppressing_spam_count():
    decisions, calls = asyncio.run(flow([message()] * 3))
    assert len(calls) == 1
    assert [d.source for d in decisions] == ["api", "cache", "policy"]
    assert decisions[1].cache_hit is True
    assert decisions[2].reason == "spam_duplicate"


def test_cache_isolated_by_guild_and_scores_flagged():
    decisions, calls = asyncio.run(flow([message(), message(guild_id=2)], payload(0.99)))
    assert len(calls) == 2
    assert all(d.status == "flagged" and d.reason == "toxicity" for d in decisions)


def test_expired_cache_calls_inference_again():
    now = [0.0]
    state = ModerationState(Policy(SETTINGS.toxicity_channels, cache_ttl=1), clock=lambda: now[0])
    state.save_scores(1, SETTINGS.revision, "Hello", {label: 0.1 for label in LABELS})
    now[0] = 2
    decisions, calls = asyncio.run(flow([message()], state=state))
    assert len(calls) == 1 and decisions[0].cache_hit is False


def test_truncated_output_goes_to_review_and_is_not_cached():
    decisions, calls = asyncio.run(flow([message(), message()], payload(truncated=True)))
    assert len(calls) == 2
    assert all(d.status == "review" and d.truncated for d in decisions)


def test_oversized_text_goes_to_review_without_api():
    decisions, calls = asyncio.run(flow([message("x" * 4001)]))
    assert not calls and decisions[0].reason == "input_too_long"


@pytest.mark.parametrize("response,reason", [
    ({}, "model_identity_mismatch"),
    (payload(revision="unexpected"), "model_identity_mismatch"),
    (payload(model_sha256="0" * 64), "model_identity_mismatch"),
    (payload(predictions=[]), "invalid_api_response"),
    (payload(predictions=[{"scores": {"toxic": 0.5}, "truncated": False}]), "invalid_api_response"),
    (payload(predictions=[{"scores": {label: 2 for label in LABELS}, "truncated": False}]), "invalid_api_response"),
])
def test_untrusted_api_response_requires_review(response, reason):
    decisions, _ = asyncio.run(flow([message()], response))
    assert decisions[0].status == "review" and decisions[0].reason == reason


@pytest.mark.parametrize("failure,reason", [("timeout", "api_timeout"), ("http", "api_unavailable"),
                                          ("json", "invalid_api_response")])
def test_api_failure_is_reported_without_response_body(failure, reason):
    async def scenario():
        def handler(request):
            if failure == "timeout":
                raise httpx.ReadTimeout("private request body", request=request)
            return httpx.Response(503 if failure == "http" else 200, text="private response body")
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            engine = ModerationGateway(SETTINGS, InferenceClient(SETTINGS, client))
            return await engine.handle(message("private user text"))
    decision = asyncio.run(scenario())
    assert decision.status == "review" and decision.reason == reason
    assert "private" not in json.dumps(decision.event(message()))


def test_gateway_limits_inflight_and_rejects_a_backlog():
    async def scenario():
        entered, release = asyncio.Event(), asyncio.Event()
        settings = replace(SETTINGS, max_inflight=1, queue_timeout_seconds=0.01)

        async def handler(request):
            entered.set()
            await release.wait()
            return httpx.Response(200, json=payload())

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            engine = ModerationGateway(settings, InferenceClient(settings, client))
            first = asyncio.create_task(engine.handle(message("first")))
            await asyncio.wait_for(entered.wait(), 1)
            try:
                second = await engine.handle(message("second"))
            finally:
                release.set()
            completed = await first
            third = await engine.handle(message("third"))
            return second, completed, third
    second, completed, third = asyncio.run(scenario())
    assert second.status == "review" and second.reason == "gateway_busy"
    assert completed.status == third.status == "unflagged"


def test_decision_events_and_message_repr_do_not_expose_content():
    item = message("private user content")
    event = Decision("flagged", "toxicity").event(item)
    assert event["mode"] == "observe" and event["message_id"] == item.message_id
    assert "private user content" not in json.dumps(event) + repr(item)
    assert "content" not in event and "author_id" not in event


@pytest.mark.parametrize("options", [{"guild_ids": frozenset()}, {"toxicity_channels": frozenset()},
                                    {"threshold": 0}, {"threshold": float("nan")}, {"max_inflight": 0},
                                    {"api_url": "http://user:secret@example.test"},
                                    {"api_url": "http://example.test/?token=secret"}])
def test_invalid_settings_are_rejected(options):
    with pytest.raises(ValueError):
        replace(SETTINGS, **options)


def test_runtime_config_never_exposes_token(tmp_path, monkeypatch):
    from app.discord_bot import load_config
    for key in ("DISCORD_BOT_TOKEN", "DISCORD_GUILD_IDS", "TOXICITY_CHANNEL_IDS", "INFERENCE_API_URL",
                "TOXICITY_THRESHOLD", "MODERATION_MODE", "DELETE_CHANNEL_IDS"):
        monkeypatch.delenv(key, raising=False)
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"token": "test-only-placeholder", "guild_ids": [1], "toxicity_channels": [10]}))
    config = load_config(path)
    assert "test-only-placeholder" not in repr(config)
    monkeypatch.setenv("DISCORD_GUILD_IDS", "invalid")
    with pytest.raises(ValueError) as error:
        load_config(path)
    assert "test-only-placeholder" not in str(error.value)


def test_discord_message_adapter_logs_decisions_in_observe_mode(caplog):
    from types import SimpleNamespace
    from app.discord_bot import ModerationBot

    async def scenario():
        bot = ModerationBot(SETTINGS)
        received = []

        class Engine:
            async def handle(self, incoming):
                received.append(incoming)
                return Decision("flagged", "toxicity")

        bot.engine = Engine()
        incoming = SimpleNamespace(guild=SimpleNamespace(id=1), channel=SimpleNamespace(id=10),
                                   author=SimpleNamespace(id=100), id=1000,
                                   content="private test message", webhook_id=None)
        try:
            await bot.on_message(incoming)
        finally:
            await bot.close()
        return received

    with caplog.at_level("INFO", logger="moderation.gateway"):
        received = asyncio.run(scenario())
    assert len(received) == 1 and received[0].content == "private test message"
    events = [json.loads(record.message) for record in caplog.records if record.name == "moderation.gateway"]
    assert events[0]["mode"] == "observe" and events[0]["status"] == "flagged"
    assert "private test message" not in caplog.text


def test_gateway_against_real_local_onnx_api():
    from app.main import app, lifespan

    async def scenario():
        async with lifespan(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
                inference = InferenceClient(SETTINGS, client)
                await inference.ready()
                engine = ModerationGateway(SETTINGS, inference)
                clean = await engine.handle(message("Thank you for your help."))
                toxic = await engine.handle(message("You are a stupid idiot."))
                cached = await engine.handle(message("Thank you for your help."))
                return clean, toxic, cached
    clean, toxic, cached = asyncio.run(scenario())
    assert clean.status == "unflagged"
    assert toxic.status == "flagged" and toxic.reason == "toxicity"
    assert cached.cache_hit is True
