from app.policy import ModerationState, Policy


def state(**options):
    now = [0.0]
    return ModerationState(Policy(toxicity_channels=frozenset({10}), **options), clock=lambda: now[0]), now


def test_spam_checked_outside_toxicity_channels():
    engine, _ = state(max_messages=2)
    for text in ["one", "two"]:
        assert engine.observe(1, 2, 99, text) == {"spam_reason": None, "needs_toxicity": False}
    assert engine.observe(1, 2, 99, "three")["spam_reason"] == "frequency"
    assert engine.observe(1, 3, 10, "hello")["needs_toxicity"] is True


def test_duplicate_counter_survives_cached_classification():
    engine, _ = state()
    engine.save_scores(1, "v1", "same", {"toxic": 0.1})
    for _ in range(2):
        assert engine.observe(1, 2, 10, "same")["spam_reason"] is None
        assert engine.get_scores(1, "v1", "same") == {"toxic": 0.1}
    assert engine.observe(1, 2, 10, "same")["spam_reason"] == "duplicate"


def test_state_isolated_by_guild_and_author():
    engine, _ = state(max_messages=1)
    engine.observe(1, 2, 10, "hello")
    assert engine.observe(2, 2, 10, "hello")["spam_reason"] is None
    assert engine.observe(1, 3, 10, "hello")["spam_reason"] is None


def test_rate_and_duplicate_windows_expire():
    engine, now = state(max_messages=1)
    engine.observe(1, 2, 10, "hello")
    now[0] = 31
    assert engine.observe(1, 2, 10, "hello")["spam_reason"] is None


def test_cache_is_versioned_and_expires():
    engine, now = state(cache_ttl=5)
    engine.save_scores(1, "v1", "hi", {"toxic": 0.2})
    assert engine.get_scores(1, "v2", "hi") is None
    assert engine.get_scores(2, "v1", "hi") is None
    now[0] = 5
    assert engine.get_scores(1, "v1", "hi") is None


def test_state_memory_is_bounded():
    engine, _ = state(max_state_entries=2)
    for user in range(5):
        engine.observe(1, user, 10, "hello")
        engine.save_scores(1, "v1", str(user), {"toxic": 0.1})
    assert len(engine.events) == len(engine.duplicates) == len(engine.cache) == 2
