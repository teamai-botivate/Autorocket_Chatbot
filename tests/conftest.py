import pytest


@pytest.fixture(autouse=True)
def _fresh_rate_limiter():
    """The in-memory per-user rate limiter is process-wide: start every test with an empty one (many tests chat as the same user)."""
    try:
        import app.main as m

        m._hits.clear()
    except Exception:  # noqa: BLE001 - tests that never import the app
        pass
    yield
