import os

os.environ.setdefault("AUTH_DATABASE_URL", "sqlite+pysqlite:///:memory:")

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.identity_lookup import lookup_user
from app.models import User


def test_identifier_is_exclusive_and_never_matches_null():
    engine = create_engine("sqlite://")
    User.__table__.create(engine)
    with Session(engine) as db:
        def add(email=None, phone=None, active=True):
            user = User(email=email, phone=phone, is_active=active, display_name="QA", password_hash="unused")
            db.add(user)
            db.flush()
            return user

        add("first@example.com")
        mobile = add(phone="12345678")
        international = add(phone="+26612345678")
        plain = add("customer@example.com")
        numbered = add("qa12345678@example.com")
        disabled = add("disabled@example.com", active=False)
        assert lookup_user(db, " Customer@example.COM ") is plain
        assert lookup_user(db, "qa12345678@example.com") is numbered
        assert lookup_user(db, "12 345-678") is mobile
        assert lookup_user(db, "+266 (1234) 5678") is international
        assert lookup_user(db, "disabled@example.com") is None
        assert lookup_user(db, "disabled@example.com", active_only=False) is disabled
        for raw in ("", " ", "-", "+", "missing@example.com", "no12345678@example.com", "abc12345678"):
            assert lookup_user(db, raw) is None
