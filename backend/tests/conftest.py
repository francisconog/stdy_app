import pytest


@pytest.fixture(autouse=True)
def _clear_cache():
    """Throttles (login attempts) count in the cache: every test starts from zero."""
    from django.core.cache import cache

    cache.clear()
    yield
