"""Tiny in-memory store used by tests."""

_STORE: dict[str, str] = {}


def get(key: str) -> str | None:
    """Return the stored value for `key` or None."""
    return _STORE.get(key)


def put(key: str, value: str) -> None:
    """Persist `value` under `key`."""
    _STORE[key] = value
