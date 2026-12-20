from uuid import uuid4
from database import get_connection


def get_or_create_user(
    google_sub, name=None, email=None, *, db_path=None, replace_email=False
):
    if not isinstance(google_sub, str) or not google_sub.strip():
        raise ValueError("Invalid Google subject")

    with get_connection(db_path) as connection:

        connection.execute("""
            INSERT INTO users (
                user_id, google_sub, name, email
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(google_sub) DO UPDATE SET
                name = COALESCE(excluded.name, users.name),
                email = CASE WHEN ? THEN excluded.email
                         ELSE COALESCE(excluded.email, users.email)
                    END
        """, (str(uuid4()), google_sub, name, email, int(replace_email)))

        user = connection.execute("""
            SELECT * FROM users
            WHERE google_sub = ?
        """, (google_sub,)).fetchone()

        return dict(user)


def create_conversation(
    user_id, title="New Chat", *, db_path=None
):
    conversation_id = str(uuid4())

    title = title.strip()[:100] or "New Chat"

    with get_connection(db_path) as connection:

        connection.execute("""
            INSERT INTO conversations (
                conversation_id, user_id, title
            )
            VALUES (?, ?, ?)
        """, (conversation_id, user_id, title))

        conversation = connection.execute("""
            SELECT * FROM conversations
            WHERE conversation_id = ?
            AND user_id = ?
        """, (conversation_id, user_id)).fetchone()

        return dict(conversation)


def list_conversations(user_id, *, db_path=None):

    with get_connection(db_path) as connection:

        rows = connection.execute("""
            SELECT * FROM conversations
            WHERE user_id = ?
            ORDER BY updated_at DESC, conversation_id DESC
        """, (user_id,)).fetchall()

        return [dict(row) for row in rows]


def get_conversation(
    user_id, conversation_id, *, db_path=None
):
    with get_connection(db_path) as connection:

        row = connection.execute("""
            SELECT * FROM conversations
            WHERE conversation_id = ?
            AND user_id = ?
        """, (conversation_id, user_id)).fetchone()

        return dict(row) if row else None


def add_message(
    user_id, conversation_id, role, content,
    language=None, intent=None, *, db_path=None
):
    if role not in ("user", "assistant"):
        raise ValueError("Invalid message role")

    if not isinstance(content, str) or not content.strip():
        raise ValueError("Message cannot be empty")

    with get_connection(db_path) as connection:

        cursor = connection.execute("""
            INSERT INTO messages (
                conversation_id, role,
                content, language, intent
            )
            SELECT conversation_id, ?, ?, ?, ?
            FROM conversations
            WHERE conversation_id = ?
            AND user_id = ?
        """, (
            role, content.strip(), language, intent,
            conversation_id, user_id
        ))

        if cursor.rowcount != 1:
            raise PermissionError("Conversation not accessible")

        message_id = cursor.lastrowid

        if role == "user":
            title = " ".join(content.split())

            if len(title) > 60:
                title = title[:59].rstrip() + "…"

            connection.execute("""
                UPDATE conversations
                SET title = ?
                WHERE conversation_id = ?
                AND user_id = ?
                AND title = 'New Chat'
                AND (
                    SELECT COUNT(*)
                    FROM messages
                    WHERE conversation_id = ?
                    AND role = 'user'
                ) = 1
            """, (
                title, conversation_id,
                user_id, conversation_id
            ))

        connection.execute("""
            UPDATE conversations
            SET updated_at =
                strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE conversation_id = ?
            AND user_id = ?
        """, (conversation_id, user_id))

        message = connection.execute("""
            SELECT * FROM messages
            WHERE message_id = ?
        """, (message_id,)).fetchone()

        return dict(message)


def list_messages(
    user_id, conversation_id, *, db_path=None
):
    with get_connection(db_path) as connection:

        conversation = connection.execute("""
            SELECT conversation_id
            FROM conversations
            WHERE conversation_id = ?
            AND user_id = ?
        """, (conversation_id, user_id)).fetchone()

        if conversation is None:
            raise PermissionError("Conversation not accessible")

        rows = connection.execute("""
            SELECT m.*
            FROM messages AS m
            JOIN conversations AS c
                ON m.conversation_id = c.conversation_id
            WHERE m.conversation_id = ?
            AND c.user_id = ?
            ORDER BY m.message_id ASC
        """, (conversation_id, user_id)).fetchall()

        return [dict(row) for row in rows]


def rename_conversation(
    user_id, conversation_id, title, *, db_path=None
):
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Title cannot be empty")

    title = title.strip()

    if len(title) > 100:
        raise ValueError("Title cannot exceed 100 characters")

    with get_connection(db_path) as connection:

        cursor = connection.execute("""
            UPDATE conversations
            SET title = ?,
                updated_at =
                    strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE conversation_id = ?
            AND user_id = ?
        """, (title, conversation_id, user_id))

        if cursor.rowcount != 1:
            raise PermissionError("Conversation not accessible")

        row = connection.execute("""
            SELECT * FROM conversations
            WHERE conversation_id = ?
            AND user_id = ?
        """, (conversation_id, user_id)).fetchone()

        return dict(row)


def delete_conversation(
    user_id, conversation_id, *, db_path=None
):
    with get_connection(db_path) as connection:

        cursor = connection.execute("""
            DELETE FROM conversations
            WHERE conversation_id = ?
            AND user_id = ?
        """, (conversation_id, user_id))

        if cursor.rowcount != 1:
            raise PermissionError("Conversation not accessible")

        return True

