"""Single-gateway state. Cache scores, but count every message for spam."""
from collections import OrderedDict, deque
from dataclasses import dataclass
from time import monotonic


@dataclass(frozen=True)
class Policy:
    toxicity_channels: frozenset[int]
    max_messages: int = 6
    rate_window: float = 10
    max_duplicates: int = 3
    duplicate_window: float = 30
    cache_ttl: float = 60
    max_state_entries: int = 10000


class ModerationState:
    def __init__(self, policy: Policy, clock=monotonic):
        self.policy, self.clock = policy, clock
        self.events, self.duplicates, self.cache = OrderedDict(), OrderedDict(), OrderedDict()

    def _append(self, store, key, window):
        now = self.clock()
        history = store.pop(key, deque())
        while history and history[0] <= now - window:
            history.popleft()
        history.append(now)
        store[key] = history
        while len(store) > self.policy.max_state_entries:
            store.popitem(last=False)
        while len(history) > max(self.policy.max_messages, self.policy.max_duplicates) + 1:
            history.popleft()
        return len(history)

    def observe(self, guild: int, author: int, channel: int, text: str):
        rate = self._append(self.events, (guild, author), self.policy.rate_window)
        duplicates = self._append(self.duplicates, (guild, author, text.strip()), self.policy.duplicate_window)
        reason = "frequency" if rate > self.policy.max_messages else "duplicate" if duplicates >= self.policy.max_duplicates else None
        return {"spam_reason": reason, "needs_toxicity": channel in self.policy.toxicity_channels}

    def get_scores(self, guild: int, revision: str, text: str):
        key = (guild, revision, text)
        value = self.cache.pop(key, None)
        if value is None or value[0] <= self.clock():
            return None
        self.cache[key] = value
        return dict(value[1])

    def save_scores(self, guild: int, revision: str, text: str, scores: dict):
        key = (guild, revision, text)
        self.cache.pop(key, None)
        self.cache[key] = (self.clock() + self.policy.cache_ttl, dict(scores))
        while len(self.cache) > self.policy.max_state_entries:
            self.cache.popitem(last=False)
