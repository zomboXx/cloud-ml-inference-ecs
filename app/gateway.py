"""Discord-independent moderation flow; never log message bodies or credentials."""
import asyncio
from dataclasses import dataclass, field
import math
from time import perf_counter
from urllib.parse import urlsplit

import httpx

from app.policy import ModerationState, Policy

MODEL_REVISION = "65cbc2607cb7fad64f98d1e8a5a3d1f8577895fd"
MODEL_SHA256 = "a092927576be0a4884f791415fd375a702c09f1f10411295c56728404a5ff3e2"
LABELS = frozenset({"toxic", "severe_toxic", "obscene", "threat", "insult", "identity_hate"})


@dataclass(frozen=True)
class GatewaySettings:
    guild_ids: frozenset[int]
    toxicity_channels: frozenset[int]
    api_url: str = "http://127.0.0.1:8000"
    threshold: float = 0.9
    timeout_seconds: float = 5.0
    max_inflight: int = 2
    queue_timeout_seconds: float = 0.25
    revision: str = MODEL_REVISION
    model_sha256: str = MODEL_SHA256

    def __post_init__(self):
        for ids in (self.guild_ids, self.toxicity_channels):
            if not ids or any(type(value) is not int or value <= 0 for value in ids):
                raise ValueError("Configure positive guild and toxicity channel IDs")
        url = urlsplit(self.api_url)
        if (url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password
                or url.query or url.fragment or url.path not in {"", "/"}):
            raise ValueError("API URL must be an HTTP(S) origin without credentials")
        if not 0 < self.threshold <= 1:
            raise ValueError("Threshold must be in (0, 1]")
        if not 0 < self.timeout_seconds <= 60 or not 0 < self.queue_timeout_seconds <= 10:
            raise ValueError("Timeout is out of range")
        if type(self.max_inflight) is not int or not 1 <= self.max_inflight <= 16:
            raise ValueError("Max inflight must be between 1 and 16")
        if not self.revision or len(self.model_sha256) != 64:
            raise ValueError("Pin the expected model revision and SHA-256")


@dataclass(frozen=True)
class Message:
    guild_id: int | None
    channel_id: int
    author_id: int
    message_id: int
    content: str = field(repr=False)
    is_self: bool = False
    is_webhook: bool = False


@dataclass(frozen=True)
class Decision:
    status: str
    reason: str
    source: str = "policy"
    cache_hit: bool = False
    truncated: bool = False
    processing_ms: float = 0.0

    def event(self, message: Message, mode="observe"):
        return {"event": "moderation_decision", "mode": mode, "message_id": message.message_id,
                "guild_id": message.guild_id, "channel_id": message.channel_id,
                "status": self.status, "reason": self.reason, "source": self.source,
                "cache_hit": self.cache_hit, "truncated": self.truncated,
                "processing_ms": round(self.processing_ms, 3)}


class InferenceUnavailable(Exception):
    """Only static error codes cross into logs; never include HTTP payloads."""


class InferenceClient:
    def __init__(self, settings: GatewaySettings, client: httpx.AsyncClient):
        self.settings, self.client = settings, client

    def _check_identity(self, payload):
        if (not isinstance(payload, dict) or payload.get("revision") != self.settings.revision
                or payload.get("model_sha256") != self.settings.model_sha256):
            raise InferenceUnavailable("model_identity_mismatch")

    async def _request(self, method, path, **kwargs):
        try:
            response = await self.client.request(method, self.settings.api_url.rstrip("/") + path,
                                                 timeout=self.settings.timeout_seconds, **kwargs)
            response.raise_for_status()
            return response.json()
        except httpx.TimeoutException:
            raise InferenceUnavailable("api_timeout") from None
        except httpx.HTTPError:
            raise InferenceUnavailable("api_unavailable") from None
        except ValueError:
            raise InferenceUnavailable("invalid_api_response") from None

    async def ready(self):
        payload = await self._request("GET", "/health")
        self._check_identity(payload)
        if payload.get("status") != "ready":
            raise InferenceUnavailable("api_not_ready")

    async def classify(self, text):
        payload = await self._request("POST", "/predict", json={"texts": [text]})
        self._check_identity(payload)
        predictions = payload.get("predictions")
        if not isinstance(predictions, list) or len(predictions) != 1 or not isinstance(predictions[0], dict):
            raise InferenceUnavailable("invalid_api_response")
        prediction = predictions[0]
        scores, truncated = prediction.get("scores"), prediction.get("truncated")
        if (not isinstance(scores, dict) or set(scores) != LABELS or type(truncated) is not bool
                or any(type(value) not in {int, float} or not math.isfinite(value) or not 0 <= value <= 1
                       for value in scores.values())):
            raise InferenceUnavailable("invalid_api_response")
        return scores, truncated


class ModerationGateway:
    def __init__(self, settings: GatewaySettings, inference: InferenceClient, state=None):
        self.settings, self.inference = settings, inference
        self.state = state or ModerationState(Policy(toxicity_channels=settings.toxicity_channels))
        self.slots = asyncio.Semaphore(settings.max_inflight)

    def _scored(self, scores, truncated=False, cached=False):
        flagged = any(score >= self.settings.threshold for score in scores.values())
        status = "flagged" if flagged else "review" if truncated else "unflagged"
        reason = "toxicity" if flagged else "truncated" if truncated else "below_threshold"
        return Decision(status, reason, "cache" if cached else "api", cached, truncated)

    async def handle(self, message: Message):
        started = perf_counter()
        decision = await self._handle(message)
        return Decision(decision.status, decision.reason, decision.source, decision.cache_hit,
                        decision.truncated, (perf_counter() - started) * 1000)

    async def _handle(self, message):
        if message.guild_id not in self.settings.guild_ids:
            return Decision("skipped", "guild_not_allowed")
        if message.is_self or message.is_webhook:
            return Decision("skipped", "self_or_webhook")
        if not message.content.strip():
            return Decision("skipped", "no_text")
        observed = self.state.observe(message.guild_id, message.author_id, message.channel_id, message.content)
        if observed["spam_reason"]:
            return Decision("flagged", "spam_" + observed["spam_reason"])
        if not observed["needs_toxicity"]:
            return Decision("skipped", "toxicity_channel_disabled")
        if len(message.content) > 4000:
            return Decision("review", "input_too_long")
        cached = self.state.get_scores(message.guild_id, self.settings.revision, message.content)
        if cached is not None:
            return self._scored(cached, cached=True)
        try:
            await asyncio.wait_for(self.slots.acquire(), timeout=self.settings.queue_timeout_seconds)
        except TimeoutError:
            return Decision("review", "gateway_busy")
        try:
            # Another message may have populated the cache while this one waited.
            cached = self.state.get_scores(message.guild_id, self.settings.revision, message.content)
            if cached is not None:
                return self._scored(cached, cached=True)
            scores, truncated = await self.inference.classify(message.content)
        except InferenceUnavailable as error:
            return Decision("review", str(error), "api")
        finally:
            self.slots.release()
        if not truncated:
            self.state.save_scores(message.guild_id, self.settings.revision, message.content, scores)
        return self._scored(scores, truncated)
