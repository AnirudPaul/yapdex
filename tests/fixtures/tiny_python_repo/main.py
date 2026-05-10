from pkg import db
from pkg.auth import authenticate


def login_view(name: str, password: str) -> str:
    """Mini login endpoint."""
    if authenticate(name, password):
        return "ok"
    return "denied"


def seed() -> None:
    db.put("pw:alice", "secret")


if __name__ == "__main__":
    seed()
    print(login_view("alice", "secret"))
