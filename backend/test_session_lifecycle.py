import tempfile

from pathlib import Path
from unittest.mock import patch

from database import initialize_database
from chat_repository import get_or_create_user

from session_repository import (
    initialize_sessions,
    create_session,
    validate_session,
    revoke_session,
    revoke_all_sessions,
    cleanup_sessions
)

with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "test.db"

    initialize_database(db)
    initialize_sessions(db)

    user1 = get_or_create_user(
        "test_farmer_001", db_path=db
    )["user_id"]

    user2 = get_or_create_user(
        "test_farmer_002", db_path=db
    )["user_id"]

    session1 = create_session(user1, db_path=db)
    session2 = create_session(user1, db_path=db)
    session3 = create_session(user2, db_path=db)

    assert revoke_session(
        session1["token"], db_path=db
    ) is True

    print("Current device logout: PASS")

    assert validate_session(
        session1["token"], db_path=db
    ) is None

    print("Revoked token rejected: PASS")

    assert validate_session(
        session2["token"], db_path=db
    ) is not None

    print("Other device remains signed in: PASS")

    assert revoke_session(
        session1["token"], db_path=db
    ) is False

    print("Repeated logout handled safely: PASS")

    assert revoke_session(
        "invalid-token", db_path=db
    ) is False

    print("Invalid logout token rejected: PASS")

    assert revoke_all_sessions(
        user1, db_path=db
    ) == 1

    assert validate_session(
        session2["token"], db_path=db
    ) is None

    print("Logout from all devices: PASS")

    assert validate_session(
        session3["token"], db_path=db
    ) is not None

    print("Other user sessions unaffected: PASS")

    assert cleanup_sessions(db_path=db) == 2

    print("Revoked session cleanup: PASS")

    with patch(
        "session_repository.time.time",
        return_value=session3["expires_at"]
    ):

        assert validate_session(
            session3["token"], db_path=db
        ) is None

        assert cleanup_sessions(db_path=db) == 1

    print("Expired session cleanup: PASS")

    assert cleanup_sessions(db_path=db) == 0

    print("Repeated cleanup handled safely: PASS")

    new_session = create_session(
        user1, db_path=db
    )

    assert validate_session(
        new_session["token"], db_path=db
    ) is not None

    print("Login after logout: PASS")

    print("\nTotal passed: 11/11")
