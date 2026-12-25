"""Append-only conversation revision checks and successful-turn idempotency."""
import hashlib
import json
import re
from database import get_connection


class ChatTurnConflict(RuntimeError):
    """Map to HTTP 409 at the API boundary; never auto-resubmit a stale turn."""


def fingerprint(question, location, request_id, *, selected_language=None):
    if not isinstance(question, str) or not question.strip() or len(question.strip()) > 6000:
        raise ValueError("Question must contain 1 to 6000 characters")
    if request_id is None:
        return None
    if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", request_id):
        raise ValueError("Invalid request ID")
    parts = [question.strip(), location]
    if selected_language is not None:
        parts.append(selected_language)
    payload = json.dumps(parts, ensure_ascii=False,
                         sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def revision(conn, user_id, conversation_id):
    if conn.execute("SELECT 1 FROM conversations WHERE conversation_id=? AND user_id=?",
                    (conversation_id, user_id)).fetchone() is None:
        raise PermissionError("Conversation not accessible")
    msg_row = conn.execute("SELECT COUNT(*), COALESCE(MAX(message_id),0) FROM messages WHERE conversation_id=?",
                           (conversation_id,)).fetchone()
    mem_row = conn.execute("SELECT COUNT(*), COALESCE(MAX(memory_id),0) FROM conversation_memory WHERE conversation_id=?",
                           (conversation_id,)).fetchone()
    location = conn.execute(
        "SELECT revision_token FROM conversation_locations WHERE conversation_id=?",
        (conversation_id,)
    ).fetchone()

    return (
        msg_row[0], msg_row[1],
        mem_row[0], mem_row[1],
        location["revision_token"] if location else None
    )


def replay(conn, conversation_id, request_id, digest):
    if request_id is None:
        return None
    row = conn.execute("SELECT payload_hash, assistant_message_id FROM chat_turn_receipts WHERE conversation_id=? AND request_id=?",
                       (conversation_id, request_id)).fetchone()
    if row is None:
        return None
    if row['payload_hash'] != digest:
        raise ChatTurnConflict("Request ID already used for a different submission")
    assistant_id = row['assistant_message_id']
    ctx = conn.execute("""
        SELECT a.advice, a.follow_up_question, a.sources_json, m.language, m.intent
        FROM advisory_context a
        JOIN messages m ON m.message_id = a.assistant_message_id
        WHERE a.assistant_message_id = ?
    """, (assistant_id,)).fetchone()
    # Never replay old weather as fresh or send stale speech for autoplay.
    result = {"status": "already_completed", "response_kind": "replay", "replayed": True,
              "message_id": assistant_id, "messages_saved": 0,
              "report_eligible": True, "request_id": request_id}
    if ctx is not None:
        result["answer"] = {
            "advice": ctx["advice"],
            "follow_up_question": ctx["follow_up_question"],
            "language": ctx["language"],
            "intent": ctx["intent"],
            "sources": json.loads(ctx["sources_json"]),
        }
    return result


def begin_turn(user_id, conversation_id, request_id, digest, db_path=None):
    with get_connection(db_path) as conn:
        conn.execute("BEGIN")
        version = revision(conn, user_id, conversation_id)
        return version, replay(conn, conversation_id, request_id, digest)


def check_turn(conn, user_id, conversation_id, version, request_id, digest):
    current = revision(conn, user_id, conversation_id)
    existing = replay(conn, conversation_id, request_id, digest)
    if existing is not None:
        return existing
    if current != version:
        raise ChatTurnConflict("Conversation changed; reload before retrying")
    return None


def record_turn(conn, conversation_id, request_id, digest, assistant_id):
    if request_id is not None:
        conn.execute("""INSERT INTO chat_turn_receipts
            (conversation_id, request_id, payload_hash, assistant_message_id)
            VALUES (?, ?, ?, ?)""", (conversation_id, request_id, digest, assistant_id))
