from knowledge_export import build_knowledge_bundle

from response_validator import validate_generated_answer
from safety_validator import (
    validate_agricultural_answer,
    UnsafeAgriculturalAnswer
)

TEMPORARY_FAILURES = {
    "HTTP 429",
    "HTTP 500",
    "HTTP 502",
    "HTTP 503",
    "HTTP 504",
    "ReadTimeout",
    "ConnectTimeout",
    "WriteTimeout",
    "PoolTimeout",
    "ConnectError",
    "ReadError",
    "WriteError",
    "RemoteProtocolError"
}

UNAVAILABLE_NOTICE = {
    "en": "The online advisor is temporarily unavailable.",
    "ta": "இணைய ஆலோசனை தற்போது கிடைக்கவில்லை.",
    "kn": "ಆನ್‌ಲೈನ್ ಸಲಹೆ ಸದ್ಯಕ್ಕೆ ಲಭ್ಯವಿಲ್ಲ."
}


def generate_offline_guidance(prepared, failure):

    if (
        failure.get("status") != "generation_failed"
        or failure.get("error") not in TEMPORARY_FAILURES
        or prepared.get("status") != "matched"
        or prepared.get("weather_facts") is not None
        or prepared.get("intent") in (
            "weather", "unrelated", "chemical_exposure_emergency"
        )
    ):
        return None

    language = prepared.get("language")

    if language not in UNAVAILABLE_NOTICE:
        return None

    ids = prepared.get("retrieved_ids", [])

    if not isinstance(ids, list) or len(ids) != 1:
        return None

    sources = prepared.get("sources", [])

    if not isinstance(sources, list):
        return None

    try:

        bundle = build_knowledge_bundle()

        entry = next(
            (
                item for item in bundle["entries"]
                if item["id"] == ids[0]
            ),
            None
        )

        if entry is None:
            return None

        if entry["category"] != prepared.get("intent"):
            return None

        if not any(
            isinstance(source, dict)
            and source.get("entry_id") == entry["id"]
            and source.get("source_url") == entry["source_url"]
            for source in sources
        ):
            return None

        localized = entry.get("offline_guidance", {}).get(language)

        if localized is None:
            return None

        answer = {
            "advice": (
                UNAVAILABLE_NOTICE[language] + " " +
                localized["advice"]
            ),
            "follow_up_question": localized["follow_up_question"]
        }

        validate_generated_answer(answer, language)
        validate_agricultural_answer(answer)

        source = {
            "entry_id": entry["id"],
            **{
                key: entry[key]
                for key in (
                    "source_name",
                    "source_url",
                    "source_attribution",
                    "review_status",
                    "last_verified"
                )
                if key in entry
            }
        }

        return {
            "status": "success",
            **answer,
            "language": language,
            "intent": prepared["intent"],
            "guidance_mode": "offline_knowledge",
            "sources": [source],
            "http_attempts": failure.get("http_attempts", []),
            "usage": failure.get("usage", {}),
            "latency_seconds": failure.get("latency_seconds", 0)
        }

    except (
        OSError, ValueError, TypeError,
        KeyError, UnsafeAgriculturalAnswer
    ):
        return None
