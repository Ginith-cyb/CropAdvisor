import re
import unicodedata
from intent_classifier import classify
from relevant_retriever import retrieve_relevant
from knowledge_context import build_context
from contextual_question import build_contextual_question


EMERGENCY_CHEMICAL_RE = re.compile(
    r"\b(?:pesticide|insecticide|herbicide|fungicide|weedicide|chemical|poison|spray)\b"
    r"|\b(?:monocrotophos|paraquat|organophosphate|chlorpyrifos)\b"
    r"|பூச்சிக்கொல்லி|களைக்கொல்லி|விஷம்|ரசாயன"
    r"|ಕೀಟನಾಶಕ|ಕಳೆನಾಶಕ|ವಿಷ|ರಾಸಾಯನಿಕ"
)

EMERGENCY_EXPOSURE_RE = re.compile(
    r"\b(?:swallowed|drank|drink|ingested|poisoned|poisoning|inhaled|breathing|splashed|eyes?|burning|vomiting|unconscious|fainted|dizzy|overdose|exposed|exposure|hospital|emergency)\b"
    r"|குடித்து|விழுங்கி|விஷம்|மயக்கம்|வாந்தி|கண்ணில்|கண்களில்|மூச்சு|அவசர|மருத்துவமனை"
    r"|ಕುಡಿದ|ನುಂಗಿದ|ವಿಷಬಾಧೆ|ತಲೆಸುತ್ತು|ವಾಂತಿ|ಕಣ್ಣಿಗೆ|ಉಸಿರಾಟ|ತುರ್ತು|ಆಸ್ಪತ್ರೆ"
)


def _detect_language_hint(text, selected_language=None):
    if selected_language in ("en", "ta", "kn"):
        return selected_language
    for ch in text:
        name = unicodedata.name(ch, "")
        if "TAMIL" in name:
            return "ta"
        if "KANNADA" in name:
            return "kn"
    return "en"


def is_chemical_emergency(question):
    normalized = unicodedata.normalize("NFKC", question).casefold()
    return bool(EMERGENCY_CHEMICAL_RE.search(normalized) and EMERGENCY_EXPOSURE_RE.search(normalized))


def prepare_question(question, *, history=None, selected_language=None):

    if not isinstance(question, str) or not question.strip():
        raise ValueError("Question cannot be empty")

    question = question.strip()

    if is_chemical_emergency(question):
        return {
            "status": "emergency",
            "guidance_mode": "emergency_medical_guidance",
            "language": _detect_language_hint(question, selected_language),
            "intent": "chemical_exposure_emergency",
            "question": question,
            "resolved_question": question,
            "sources": [],
        }

    classify_kwargs = {}
    if history is not None:
        classify_kwargs["history"] = history
    if selected_language is not None:
        classify_kwargs["selected_language"] = selected_language
    classification = classify(question, **classify_kwargs)

    if classification["status"] != "success":
        return {
            "status": "fallback_required",
            "reason": classification.get("error"),
            "classification": classification
        }

    intent = classification["intent"]
    language = selected_language or classification["language"]

    resolved = classification.get(
        "resolved_question", question
    )

    result = {
        "language": language,
        "intent": intent,
        "question": question,
        "resolved_question": resolved,
        "classification": classification
    }

    if intent == "chemical_exposure_emergency":
        result["status"] = "emergency"
        result["guidance_mode"] = "emergency_medical_guidance"
        result["sources"] = []
        return result

    if intent == "unrelated":
        result["status"] = "unrelated"
        return result

    if classification.get("needs_clarification", False):
        result["status"] = "clarification_required"
        return result

    if intent == "weather":
        result["status"] = "weather_required"
        return result

    if not isinstance(resolved, str) or not resolved.strip():
        result["status"] = "clarification_required"
        return result

    if len(resolved) > 6000:
        result["status"] = "clarification_required"
        return result

    retrieval = retrieve_relevant(resolved, intent)

    knowledge = build_context(retrieval["records"])

    guidance_mode = (
        "knowledge_grounded"
        if retrieval["status"] == "matched"
        else "general_ai_guidance"
        if retrieval["status"] == "no_knowledge"
        else None
    )

    result.update({
        "status": retrieval["status"],
        "guidance_mode": guidance_mode,
        "retrieved_ids": [
            record["id"]
            for record in retrieval["records"]
        ],
        "knowledge_context": knowledge["context"],
        "sources": knowledge["sources"]
    })

    return result


def prepare_chat_question(
    user_id,
    conversation_id,
    question,
    *,
    db_path=None,
    selected_language=None
):
    context = build_contextual_question(
        user_id,
        conversation_id,
        question,
        db_path=db_path
    )

    result = prepare_question(
        context["question"],
        history=context["history"],
        selected_language=selected_language
    )

    result["conversation_id"] = conversation_id
    result["history"] = context["history"]
    result["history_truncated"] = context["history_truncated"]

    return result
