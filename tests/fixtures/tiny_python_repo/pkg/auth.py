"""Authentication helpers."""
from pkg import db


class User:
    """A minimal user record."""

    def __init__(self, name: str) -> None:
        self.name = name

    def check_password(self, password: str) -> bool:
        """Return True if the stored password matches."""
        stored = db.get(f"pw:{self.name}")
        return stored == password


def authenticate(name: str, password: str) -> bool:
    """Top-level convenience wrapper."""
    user = User(name)
    return user.check_password(password)


def _hash_unused(value: str) -> str:
    """Private helper, kept to test is_public detection."""
    return value[::-1]
