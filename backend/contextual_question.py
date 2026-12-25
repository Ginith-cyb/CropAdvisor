import json
from conversation_context import get_conversation_context


def build_contextual_question(
    user_id,
    conversation_id,
    question,
    *,
    db_path=None
):
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Question cannot be empty")

    history = get_conversation_context(
        user_id,
        conversation_id,
        max_messages=12,
        max_chars=6000,
        db_path=db_path
    )

    payload = {
        "previous_messages": history["messages"],
        "current_question": question.strip()
    }

    return {
        "question": question.strip(),
        "history": history["messages"],
        "has_history": bool(history["messages"]),
        "history_truncated": history["truncated"],
        # Legacy compatibility field retained for existing consumers.
        "classifier_input": json.dumps(
            payload,
            ensure_ascii=False
        )
    }
