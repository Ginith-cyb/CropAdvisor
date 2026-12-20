import time

from database import get_connection
from question_pipeline import prepare_chat_question
from answer_generator import generate_answer
from safe_fallback import get_safe_fallback, get_emergency_response
from chat_turn_guard import fingerprint, begin_turn, check_turn, record_turn
from weather_advisory import (load_weather, weather_speech, NOTICE,
    save_advisory_context, weather_facts)

CONVERSATIONAL_MEMORY_NOTICES = {
    "unrelated": {
        "en": "I can help with farming questions. Please ask about your crop or field.",
        "ta": "நான் விவசாயம் தொடர்பான கேள்விகளுக்கு உதவ முடியும். உங்கள் பயிர் அல்லது வயலைப் பற்றிக் கேளுங்கள்.",
        "kn": "ನಾನು ಕೃಷಿಗೆ ಸಂಬಂಧಿಸಿದ ಪ್ರಶ್ನೆಗಳಿಗೆ ಸಹಾಯ ಮಾಡಬಹುದು. ನಿಮ್ಮ ಬೆಳೆ ಅಥವಾ ಹೊಲದ ಬಗ್ಗೆ ಕೇಳಿ.",
    },
    "clarification_required": {
        "en": "Please tell me which crop is affected and what symptoms you see.",
        "ta": "எந்தப் பயிர் பாதிக்கப்பட்டுள்ளது, என்ன அறிகுறிகள் உள்ளன என்று கூறுங்கள்.",
        "kn": "ಯಾವ ಬೆಳೆ ಬಾಧಿತವಾಗಿದೆ ಮತ್ತು ಯಾವ ಲಕ್ಷಣಗಳು ಕಾಣುತ್ತಿವೆ ಎಂದು ತಿಳಿಸಿ.",
    },
}


def _conversational_memory_turn(routing_status, weather_status, safety_blocked, is_emergency, result, lang):
    if is_emergency:
        return "emergency_medical", result["speech_text"]
    if safety_blocked:
        fallback = result["answer"]["safe_response"]
        return "safety_fallback", fallback["advice"] + "\n\n" + fallback["follow_up_question"]
    if routing_status == "weather_required" and weather_status == "location_confirmation_required":
        return "location_confirmation_required", NOTICE[lang]
    if routing_status in ("clarification_required", "ambiguous"):
        return "clarification_required", CONVERSATIONAL_MEMORY_NOTICES["clarification_required"][lang]
    if routing_status == "unrelated":
        return "unrelated", CONVERSATIONAL_MEMORY_NOTICES["unrelated"][lang]
    return None, None


def answer_chat_question(
    user_id,
    conversation_id,
    question,
    *,
    db_path=None,
    location=None,
    request_id=None,
    selected_language=None
):

    start = time.perf_counter()
    if selected_language is not None and selected_language not in ("en", "ta", "kn"):
        raise ValueError("Unsupported selected language")
    digest = fingerprint(question, location, request_id, selected_language=selected_language)
    version, existing = begin_turn(user_id, conversation_id, request_id, digest, db_path)
    if existing is not None:
        return existing

    prepare_kwargs = {"db_path": db_path}
    if selected_language is not None:
        prepare_kwargs["selected_language"] = selected_language
    prepared = prepare_chat_question(
        user_id,
        conversation_id,
        question,
        **prepare_kwargs
    )

    if selected_language is not None:
        prepared = {**prepared, "language": selected_language}
    routing_status = prepared["status"]

    location_label = None

    if location is None and routing_status == "weather_required":

        from location_repository import get_location

        saved_location = get_location(
            user_id, conversation_id, db_path=db_path
        )

        if saved_location is not None:

            location = {
                "latitude": saved_location["latitude"],
                "longitude": saved_location["longitude"],
                "confirmed": True
            }

            location_label = saved_location["label"]
    # prepare_chat_question checks ownership; recheck before any location request.
    if location is not None or routing_status == "weather_required":
        with get_connection(db_path) as connection:
            if connection.execute(
                "SELECT 1 FROM conversations WHERE conversation_id=? AND user_id=?",
                (conversation_id, user_id)
            ).fetchone() is None:
                raise PermissionError("Conversation not accessible")
    weather_status, facts, bundle = load_weather(user_id, prepared, location)
    if facts is not None:
        prepared = {**prepared, "weather_facts": facts}
        if routing_status == "weather_required":
            prepared.update(status="matched", guidance_mode="weather_grounded", knowledge_context="", sources=[])
    answer = generate_answer(prepared)

    if answer.get("status") == "generation_failed":

        from offline_guidance import generate_offline_guidance

        offline_answer = generate_offline_guidance(
            prepared, answer
        )

        if offline_answer is not None:
            answer = offline_answer
    if facts is not None and weather_facts(bundle) is None:
        facts = None
        weather_status = "weather_unavailable"
        answer = {"status": "generation_skipped", "reason": "weather_snapshot_expired"}

    safety_blocked = (
        answer.get("status") == "generation_failed"
        and answer.get("error") in (
            "unsafe_answer", "invalid_answer"
        )
    )

    if safety_blocked:

        with get_connection(db_path) as connection:

            owner = connection.execute("""
                SELECT conversation_id
                FROM conversations
                WHERE conversation_id = ?
                AND user_id = ?
            """, (
                conversation_id, user_id
            )).fetchone()

            if owner is None:
                raise PermissionError(
                    "Conversation not accessible"
                )

        answer = {
            "status": "generation_failed",
            "error": answer["error"],
            "safe_response": get_safe_fallback(
                prepared["language"]
            )
        }


    is_emergency = routing_status == "emergency"

    result = {
        "status": answer["status"],
        "response_kind": (
            "emergency_medical" if is_emergency
            else "safety_fallback" if safety_blocked
            else "offline_knowledge" if answer.get("guidance_mode") == "offline_knowledge"
            else "generated" if answer["status"] == "success"
            else "unavailable"
        ),
        "routing_status": routing_status,
        "weather_status": weather_status,
        "guidance_mode": answer.get("guidance_mode") or prepared.get("guidance_mode"),
        "resolved_question": prepared.get(
            "resolved_question"
        ),
        "previous_message_count": len(
            prepared.get("history", [])
        ),
        "retrieved_ids": prepared.get("retrieved_ids", []),
        "classification": prepared.get("classification"),
        "answer": answer
    }

    if facts is not None:
        result["weather"] = facts
        result["weather_text"] = weather_speech(facts, prepared["language"])
    elif routing_status == "weather_required":
        result["weather_text"] = (NOTICE[prepared["language"]]
            if weather_status == "location_confirmation_required"
            else weather_speech(None, prepared["language"]))
    if is_emergency:
        emergency = get_emergency_response(prepared.get("language") or selected_language or "en")
        result["emergency_response"] = emergency
        result["speech_text"] = emergency["advice"] + " " + emergency["follow_up_question"]
    elif safety_blocked:
        fallback = answer["safe_response"]
        result["speech_text"] = fallback["advice"] + " " + fallback["follow_up_question"]
    elif answer["status"] != "success" and "weather_text" in result:
        result["speech_text"] = result["weather_text"]

    if answer["status"] == "success":

        assistant_content = (
            answer["advice"]
            + "\n\n"
            + answer["follow_up_question"]
        )

        if routing_status == "weather_required" and facts is not None:
            assistant_content = result["weather_text"] + "\n\n" + assistant_content
        result["speech_text"] = assistant_content

        with get_connection(db_path) as connection:

            connection.execute("BEGIN IMMEDIATE")
            existing = check_turn(connection, user_id, conversation_id, version, request_id, digest)
            if existing is not None:
                return existing

            owner = connection.execute("""
                SELECT title FROM conversations
                WHERE conversation_id = ?
                AND user_id = ?
            """, (
                conversation_id, user_id
            )).fetchone()

            if owner is None:
                raise PermissionError(
                    "Conversation not accessible"
                )

            previous_count = connection.execute("""
                SELECT COUNT(*) FROM messages
                WHERE conversation_id = ?
                AND role = 'user'
            """, (conversation_id,)).fetchone()[0]

            sql = """INSERT INTO messages
                (conversation_id, role, content, language, intent)
                VALUES (?, ?, ?, ?, ?)"""
            user_message_id = connection.execute(sql, (
                conversation_id, "user", question.strip(), answer["language"], answer["intent"]
            )).lastrowid
            assistant_id = connection.execute(sql, (
                conversation_id, "assistant", assistant_content, answer["language"], answer["intent"]
            )).lastrowid
            save_advisory_context(
                connection, assistant_id, user_message_id, answer, facts,
                **({"location_label": location_label} if location_label else {})
            )
            record_turn(connection, conversation_id, request_id, digest, assistant_id)
            result["message_id"] = assistant_id
            result["report_eligible"] = True

            title = owner["title"]

            if previous_count == 0 and title == "New Chat":

                title = " ".join(question.split())

                if len(title) > 60:
                    title = title[:59].rstrip() + "..."

                    title = title[:60]

            connection.execute("""
                UPDATE conversations
                SET title = ?,
                    updated_at =
                    strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE conversation_id = ?
                AND user_id = ?
            """, (
                title, conversation_id, user_id
            ))

        result["messages_saved"] = 2

    else:
        mem_lang = prepared.get("language") or selected_language or "en"
        if mem_lang not in ("en", "ta", "kn"):
            mem_lang = "en"
        turn_kind, memory_reply = _conversational_memory_turn(
            routing_status, weather_status, safety_blocked, is_emergency, result, mem_lang
        )
        with get_connection(db_path) as connection:
            connection.execute("BEGIN IMMEDIATE" if turn_kind is not None else "BEGIN")
            existing = check_turn(connection, user_id, conversation_id, version, request_id, digest)
            if existing is not None:
                return existing
            if turn_kind is not None and memory_reply:
                connection.executemany(
                    """INSERT INTO conversation_memory
                       (conversation_id, role, content, turn_kind)
                       VALUES (?, ?, ?, ?)""",
                    [
                        (conversation_id, "user", question.strip(), turn_kind),
                        (conversation_id, "assistant", memory_reply, turn_kind),
                    ],
                )
                connection.execute("""
                    UPDATE conversations
                    SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    WHERE conversation_id = ? AND user_id = ?
                """, (conversation_id, user_id))
        if turn_kind is None:
            result["temporary_failure"] = True
        result["messages_saved"] = 0
        result["report_eligible"] = False

    result["total_latency_seconds"] = round(
        time.perf_counter() - start, 3
    )

    return result
