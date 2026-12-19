import tempfile
import time

from pathlib import Path
from unittest.mock import patch

from database import initialize_database, get_connection

from chat_repository import get_or_create_user

from session_repository import (
    initialize_sessions,
    create_session,
    validate_session,
    hash_token,
    SESSION_DURATION_SECONDS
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

    token1 = session1["token"]

    assert len(token1) >= 43
    print("Secure session token creation: PASS")

    with get_connection(db) as connection:

        row = connection.execute("""
            SELECT token_hash FROM sessions
            WHERE session_id = ?
        """, (session1["session_id"],)).fetchone()

        assert row["token_hash"] != token1

        assert row["token_hash"] == hash_token(token1)

    print("Hashed token storage: PASS")

    identity = validate_session(token1, db_path=db)

    assert identity is not None
    assert identity["user_id"] == user1

    print("Valid session authentication: PASS")

    session2 = create_session(user2, db_path=db)

    assert session2["token"] != token1

    assert validate_session(
        session2["token"], db_path=db
    )["user_id"] == user2

    print("User session isolation: PASS")

    another_session = create_session(
        user1, db_path=db
    )

    assert another_session["token"] != token1

    print("Independent login sessions: PASS")

    assert validate_session(
        "invalid-token", db_path=db
    ) is None

    print("Invalid session rejected: PASS")

    for invalid in ("", None, 123, "x" * 257):

        assert validate_session(
            invalid, db_path=db
        ) is None

    print("Invalid token input handling: PASS")

    changed_token = token1[:-1] + (
        "A" if token1[-1] != "A" else "B"
    )

    assert validate_session(
        changed_token, db_path=db
    ) is None

    print("Modified token rejected: PASS")

    with patch(
        "session_repository.time.time",
        return_value=session1["expires_at"]
    ):

        assert validate_session(
            token1, db_path=db
        ) is None

    print("Expired session rejected: PASS")

    assert (
        abs(
            session1["expires_at"]
            - int(time.time())
            - SESSION_DURATION_SECONDS
        ) < 5
    )

    print("Seven-day session validity: PASS")

    initialize_database(db)
    initialize_sessions(db)

    assert validate_session(
        token1, db_path=db
    ) is not None

    print("Persistent login session: PASS")

    print("\nTotal passed: 11/11")
