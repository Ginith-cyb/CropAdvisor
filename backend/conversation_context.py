from database import get_connection


def get_conversation_context(
    user_id,
    conversation_id,
    *,
    max_messages=12,
    max_chars=6000,
    db_path=None
):
    if not 1 <= max_messages <= 100:
        raise ValueError("Invalid message limit")

    if not 1 <= max_chars <= 50000:
        raise ValueError("Invalid character limit")

    with get_connection(db_path) as connection:

        connection.execute("BEGIN")

        owner = connection.execute("""
            SELECT conversation_id
            FROM conversations
            WHERE conversation_id = ?
            AND user_id = ?
        """, (conversation_id, user_id)).fetchone()

        if owner is None:
            raise PermissionError(
                "Conversation not accessible"
            )

        rows = connection.execute("""
            SELECT role, content, created_at, source_kind, row_id
            FROM (
                SELECT
                    m.role AS role,
                    m.content AS content,
                    m.created_at AS created_at,
                    0 AS source_kind,
                    m.message_id AS row_id
                FROM messages AS m
                JOIN conversations AS c
                    ON m.conversation_id = c.conversation_id
                WHERE m.conversation_id = ?
                AND c.user_id = ?
                UNION ALL
                SELECT
                    cm.role AS role,
                    cm.content AS content,
                    cm.created_at AS created_at,
                    1 AS source_kind,
                    cm.memory_id AS row_id
                FROM conversation_memory AS cm
                JOIN conversations AS c
                    ON cm.conversation_id = c.conversation_id
                WHERE cm.conversation_id = ?
                AND c.user_id = ?
            )
            ORDER BY created_at DESC, source_kind DESC, row_id DESC
            LIMIT ?
        """, (
            conversation_id,
            user_id,
            conversation_id,
            user_id,
            max_messages + 1
        )).fetchall()

    context = []
    used_chars = 0

    for row in rows[:max_messages]:

        content = row["content"]
        size = len(content)

        if used_chars + size > max_chars:
            if not context and max_chars > 0:
                content = content[:max_chars]
                context.append({
                    "role": row["role"],
                    "content": content,
                    "created_at": row["created_at"]
                })
                used_chars += len(content)
            break

        context.append({
            "role": row["role"],
            "content": content,
            "created_at": row["created_at"]
        })

        used_chars += size

    context.reverse()

    return {
        "messages": context,
        "message_count": len(context),
        "character_count": used_chars,
        "truncated": len(context) < len(rows)
    }
