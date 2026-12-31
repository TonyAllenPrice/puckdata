import pytest

from puckdata import config
from puckdata.core.cache import Cache, OfflineCacheMiss, make_key


@pytest.fixture
def cache(tmp_path):
    s = config.Settings(cache_dir=tmp_path, min_request_interval=0)
    return Cache(s)


def test_set_get_roundtrip(cache):
    cache.set("NHL", "teams", {"season": "20262027"}, [{"id": 1}], ttl=None)
    entry = cache.get("NHL", "teams", {"season": "20262027"}, ttl=None)
    assert entry is not None
    assert entry.payload == [{"id": 1}]
    assert entry.stale is False


def test_miss_returns_none(cache):
    assert cache.get("NHL", "nope", {}, ttl=None) is None


def test_expired_entry_misses_online(cache):
    cache.set("NHL", "r", {}, "x", ttl=-1)  # already expired
    assert cache.get("NHL", "r", {}, ttl=None) is None


def test_offline_serves_stale(cache):
    s = cache.settings
    s.offline = True
    cache.set("NHL", "r", {}, "stale-data", ttl=-1)
    entry = cache.get("NHL", "r", {}, ttl=None)
    assert entry is not None and entry.payload == "stale-data" and entry.stale


def test_offline_miss_raises(cache):
    cache.settings.offline = True
    with pytest.raises(OfflineCacheMiss):
        cache.require("NHL", "missing", {}, ttl=None)


def test_key_is_order_independent():
    a = make_key("NHL", "r", {"x": 1, "y": 2})
    b = make_key("NHL", "r", {"y": 2, "x": 1})
    assert a == b


def test_clear(cache):
    cache.set("NHL", "r", {}, 1, ttl=None)
    cache.set("PWHL", "r", {}, 2, ttl=None)
    assert cache.clear("NHL") == 1
    assert cache.get("PWHL", "r", {}, ttl=None) is not None


def test_use_cache_false_fetches_every_time(tmp_path):
    from puckdata.nhl.client import NHLClient

    s = config.Settings(cache_dir=tmp_path, min_request_interval=0, use_cache=False)
    client = NHLClient(settings=s)
    calls = []

    def fetcher(_iv):
        calls.append(1)
        return {"n": len(calls)}

    assert client._cached("r", {}, None, fetcher) == {"n": 1}
    assert client._cached("r", {}, None, fetcher) == {"n": 2}
    assert len(calls) == 2

    # Nothing was persisted.
    store = Cache(s)
    assert store.get("NHL", "r", {}, ttl=None) is None


def test_use_cache_false_offline_raises(tmp_path):
    from puckdata.nhl.client import NHLClient

    s = config.Settings(cache_dir=tmp_path, min_request_interval=0, use_cache=False, offline=True)
    client = NHLClient(settings=s)
    with pytest.raises(OfflineCacheMiss):
        client._cached("r", {}, None, lambda _iv: {"x": 1})


def test_min_interval_resolution(tmp_path):
    from puckdata.nhl.client import DEFAULT_MIN_INTERVAL, NHLClient

    s = config.Settings(cache_dir=tmp_path, min_request_interval=0, rate_limits={"score": 42})
    client = NHLClient(settings=s)
    assert client._min_interval("score") == 42  # user override wins
    assert client._min_interval("standings") is None  # falls back to global
    assert DEFAULT_MIN_INTERVAL["score"] == 15.0
