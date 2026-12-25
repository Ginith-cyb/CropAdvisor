from unittest.mock import patch
from question_pipeline import prepare_question

tests = [
    (
        "English yield",
        "Why are my brinjal fruits small?",
        "en", "crop_yield", "matched",
        ["brinjal_yield_001"]
    ),
    (
        "Tamil yield",
        "கத்தரிக்காய் காய்கள் சிறியதாக உள்ளன",
        "ta", "crop_yield", "matched",
        ["brinjal_yield_001"]
    ),
    (
        "Kannada pest",
        "ಬದನೆಕಾಯಿ ಕಾಯಿಗಳಲ್ಲಿ ರಂಧ್ರಗಳು ಇವೆ",
        "kn", "pest_control", "matched",
        ["brinjal_pest_001"]
    ),
    (
        "Unknown pest",
        "My brinjal has white insects",
        "en", "pest_control",
        "clarification_required", []
    ),
    (
        "Weather question",
        "என் பகுதியில் நாளை மழை பெய்யுமா?",
        "ta", "weather", "weather_required", []
    ),
    (
        "Unrelated question",
        "Write a Java program about brinjal",
        "en", "unrelated", "unrelated", []
    ),
    (
        "Missing knowledge",
        "My rice leaves are yellow",
        "en", "crop_symptom", "no_knowledge", []
    )
]

passed = 0

for name, question, lang, intent, status, ids in tests:

    classification = {
        "status": "success",
        "language": lang,
        "intent": intent
    }

    with patch(
        "question_pipeline.classify",
        return_value=classification
    ):
        result = prepare_question(question)

    found = sorted(result.get("retrieved_ids", []))
    sources = result.get("sources", [])

    success = (
        result["status"] == status
        and result.get("language") == lang
        and result.get("intent") == intent
        and found == sorted(ids)
        and len(sources) == len(ids)
    )

    passed += int(success)

    print(f"\n{name}: {'PASS' if success else 'FAIL'}")
    print("Status:", result["status"])
    print("Retrieved:", found)
    print("Sources preserved:", len(sources))

with patch(
    "question_pipeline.classify",
    return_value={
        "status": "failed",
        "error": "HTTP 503"
    }
):
    result = prepare_question("My brinjal has pests")

success = result["status"] == "fallback_required"
passed += int(success)

print(f"\nAPI failure routing: {'PASS' if success else 'FAIL'}")

print(f"\nTotal passed: {passed}/{len(tests) + 1}")
assert passed == len(tests) + 1, f"Question pipeline failed: {passed}/{len(tests) + 1}"

